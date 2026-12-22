#!/usr/bin/env python3
"""P50/P95 latency of the live API, measured the way the board calls it.

    python3 latency_outreach.py https://outreach-api-vncl.onrender.com -n 100
    python3 latency_outreach.py http://localhost:8000 -n 50

Read-only: GET requests only, one at a time (one visitor's view, not a load test). Uses only the
standard library, so no venv is needed.

- The first request wakes the server if Render put it to sleep; that wait is reported on its own
  ("cold start") and never mixed into the percentiles.
- Endpoints take turns (A, B, C, A, B, C...) so a slow minute on the server hits them all equally.
- The connection is kept open between requests, as a browser does, so the numbers are server time
  plus one network round trip, not a new TLS handshake each time.
- Every run is appended to PERFORMANCE_LOG.md next to this script (date, git commit, target, table);
  --no-log skips that.
- Failed requests (timeouts, 5xx) are counted and left out of the timings. An endpoint the server
  rejects with 4xx (e.g. a filter this deploy doesn't have yet) is skipped.
"""
from __future__ import annotations

import argparse
import http.client
import math
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

ENDPOINTS = {
    "health": "/api/health",
    "meta (sign-in mode)": "/api/meta",
    "job list, best match": "/api/jobs?sort=match&limit=100",
    "job list, newest": "/api/jobs?sort=newest&limit=100",
    "job list, search 'python'": "/api/jobs?sort=match&q=python&limit=100",
    "universities & government": "/api/jobs?sort=match&sector=public&limit=100",
}
NETWORK_ERRORS = (OSError, http.client.HTTPException)  # timeouts, refused, reset, bad response
HEADERS = {"User-Agent": "latency-check/1.0", "Accept": "application/json"}


LOG = Path(__file__).resolve().parent / "PERFORMANCE_LOG.md"


def git_commit() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], check=False, capture_output=True, text=True,
                             cwd=LOG.parent, timeout=5).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], check=False, capture_output=True, text=True,
                               cwd=LOG.parent, timeout=5).stdout.strip()
        return f"{sha}{' + local changes' if dirty else ''}" if sha else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def append_log(lines: list[str]) -> None:
    if not LOG.exists():
        LOG.write_text("# Performance log\n\nLatency runs, newest last. Appended by latency_outreach.py and "
                       "backend/scripts/db_breakdown.py.\n")
    with LOG.open("a") as f:
        f.write("\n" + "\n".join(lines) + "\n")


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank: the smallest value with at least p% of the values at or below it."""
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


class Client:
    def __init__(self, base: str, timeout: float):
        parts = urlsplit(base.rstrip("/"))
        if parts.scheme not in ("http", "https") or not parts.netloc:
            sys.exit(f"Not a URL: {base}  (expected e.g. https://outreach-api-vncl.onrender.com)")
        self.cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        self.host, self.prefix, self.timeout = parts.netloc, parts.path, timeout
        self.conn = None

    def get(self, path: str, timeout: float | None = None) -> tuple[int, float]:
        """Return (status, milliseconds). Retries once on a dropped keep-alive connection."""
        for attempt in (1, 2):
            if self.conn is None:
                self.conn = self.cls(self.host, timeout=timeout or self.timeout)
            elif timeout:
                self.conn.timeout = timeout
            start = time.perf_counter()
            try:
                self.conn.request("GET", self.prefix + path, headers=HEADERS)
                resp = self.conn.getresponse()
                resp.read()
                ms = (time.perf_counter() - start) * 1000
                if resp.getheader("Connection", "").lower() == "close":
                    self.close()
                return resp.status, ms
            except (http.client.RemoteDisconnected, ConnectionResetError, BrokenPipeError):
                self.close()  # the server closed an idle connection: reconnect once
                if attempt == 2:
                    raise
            except NETWORK_ERRORS:
                self.close()
                raise
        raise RuntimeError("unreachable")

    def close(self):
        if self.conn is not None:
            self.conn.close()
            self.conn = None


def main() -> None:
    ap = argparse.ArgumentParser(description="P50/P95 latency of the outreach-agent API (read-only).")
    ap.add_argument("base_url", help="API base URL, e.g. https://outreach-api-vncl.onrender.com")
    ap.add_argument("-n", type=int, default=50, help="requests per endpoint (default 50)")
    ap.add_argument("--timeout", type=float, default=30, help="seconds before a request counts as failed")
    ap.add_argument("--note", default="", help="a few words saved with this run in the log, e.g. 'after fix'")
    ap.add_argument("--no-log", action="store_true", help="don't append this run to PERFORMANCE_LOG.md")
    ap.add_argument("--wake-timeout", type=float, default=120, help="seconds to wait for a sleeping server")
    args = ap.parse_args()
    if args.n < 1:
        sys.exit("-n must be at least 1")

    client = Client(args.base_url, args.timeout)
    print(f"Target: {args.base_url}   {args.n} requests per endpoint, one at a time\n")

    try:
        status, cold = client.get("/api/health", timeout=args.wake_timeout)
    except NETWORK_ERRORS as exc:
        sys.exit(f"Could not reach the API: {exc}")
    if status != 200:
        sys.exit(f"/api/health answered {status}; is that the API's URL?")
    note = "the server was asleep and woke up" if cold > 5000 else "the server was already awake"
    print(f"cold start: first request took {cold / 1000:.1f} s ({note}; not in the numbers below)\n")

    # One untimed request per endpoint warms caches; drop the ones this deploy rejects.
    active = {}
    for name, path in ENDPOINTS.items():
        try:
            status, _ = client.get(path)
        except NETWORK_ERRORS as exc:
            print(f"skipped {name}: {exc}")
            continue
        if 400 <= status < 500:
            print(f"skipped {name}: the server answered {status} (not on this deploy, or needs sign-in)")
        else:
            active[name] = path
    if not active:
        sys.exit("No endpoint answered.")

    times = {name: [] for name in active}
    failed = {name: 0 for name in active}
    total, done = args.n * len(active), 0
    for _ in range(args.n):
        for name, path in active.items():
            try:
                status, ms = client.get(path)
                if status >= 400:
                    failed[name] += 1
                else:
                    times[name].append(ms)
            except NETWORK_ERRORS:
                failed[name] += 1
            done += 1
            print(f"\r{done}/{total} requests", end="", file=sys.stderr, flush=True)
    client.close()
    print("\r" + " " * 30 + "\r", end="", file=sys.stderr)

    width = max(len(n) for n in active) + 2
    print(f"{'endpoint':<{width}}{'n':>5}{'P50':>11}{'P95':>11}{'max':>11}  failed")
    table = ["| endpoint | n | P50 | P95 | max | failed |", "|---|---|---|---|---|---|"]
    for name in active:
        vals = times[name]
        if vals:
            p50, p95, top = percentile(vals, 50), percentile(vals, 95), max(vals)
            print(f"{name:<{width}}{len(vals):>5}{p50:>9.0f}ms{p95:>9.0f}ms{top:>9.0f}ms  {failed[name]}")
            table.append(f"| {name} | {len(vals)} | {p50:.0f} ms | {p95:.0f} ms | {top:.0f} ms | {failed[name]} |")
        else:
            print(f"{name:<{width}}{0:>5}{'-':>11}{'-':>11}{'-':>11}  {failed[name]}")
            table.append(f"| {name} | 0 | - | - | - | {failed[name]} |")
    if args.n < 20:
        print(f"\nNote: with n={args.n}, P95 is close to the single slowest request; use -n 100 for a steadier P95.")

    if not args.no_log:
        when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        title = f"### {when} · API latency · {args.base_url} · n={args.n}"
        append_log([title + (f" · {args.note}" if args.note else ""), "",
                    f"Code: {git_commit()}. Cold start: {cold / 1000:.1f} s ({note}), not in the table.", ""] + table)
        print(f"\nAppended to {LOG.name}")


if __name__ == "__main__":
    main()
