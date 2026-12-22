"""Where the time goes in one job list request (GET /api/jobs), step by step, against a real database.

    cd backend && source ../.venv/bin/activate
    python scripts/db_breakdown.py --env ../.env.render      # production Neon, read-only
    python scripts/db_breakdown.py                           # whatever DATABASE_URL / config.yaml points at

Read-only: every connection is opened with default_transaction_read_only=on, so nothing can be written even by
mistake. The database URL is never printed.

It reports, each as P50/P95 over --runs:
  connect          opening a new connection (TCP + TLS + Postgres auth): paid when the pool has none idle
  round trip       SELECT 1 on an open connection: the network distance from this machine to the database
  server time      how long the database itself spends on each query (EXPLAIN ANALYZE): network excluded
  query, timed     the same query timed from here: server time + round trip + sending the rows back
  whole request    job_stats + query_jobs through the app's own pool, as the API runs them
and counts how many round trips one request makes (queries + pool pre-pings).
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))


def load_env_file(path: str) -> None:
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            if key.strip() == "DATABASE_URL":
                os.environ["DATABASE_URL"] = value.strip().strip('"').strip("'")


def pct(values: list[float], p: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def row(label: str, values: list[float]) -> dict:
    out = {"step": label, "n": len(values), "p50_ms": round(pct(values, 50), 1), "p95_ms": round(pct(values, 95), 1)}
    print(f"  {label:<44} n={out['n']:<4} P50 {out['p50_ms']:8.1f} ms   P95 {out['p95_ms']:8.1f} ms")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", help="file holding DATABASE_URL (e.g. ../.env.render); never printed")
    ap.add_argument("--runs", type=int, default=30)
    ap.add_argument("--json", help="also write the results to this JSON file")
    ap.add_argument("--note", default="", help="a few words saved with this run in the log")
    ap.add_argument("--no-log", action="store_true", help="don't append this run to PERFORMANCE_LOG.md")
    args = ap.parse_args()
    if args.env:
        load_env_file(args.env)

    from sqlalchemy import create_engine, event, text

    from app import cli
    from app.api.deps import PUBLIC_DAYS
    from app.db.session import database_url
    from app.services import views

    url = database_url(cli.load_yaml("config.yaml")["db_path"], cli.ROOT)
    postgres = url.startswith("postgres")
    host = url.split("@")[-1].split("/")[0].split(":")[0] if postgres else ""
    # name the provider and region only, never the endpoint: e.g. "Neon us-east-2" or "Postgres"
    if "neon.tech" in host:
        where = "Neon " + next((p for p in host.split(".") if p.count("-") == 2 and p[:2] in ("us", "eu", "ap", "sa", "ca")), "")
    else:
        where = "Postgres" if postgres else "local SQLite"
    print(f"Database: {where}   runs: {args.runs}\n")
    ro = {"options": "-c default_transaction_read_only=on"} if postgres else {}

    # The request a signed-out visitor makes: newest US tech jobs from the last week, 100 rows.
    filters = dict(experience=None, sponsorship=None, status=None, cs_related_only=True, us_only=True,
                   include_internships=False, include_closed=False, search="", location="", since_days=PUBLIC_DAYS,
                   profile="", matches_only=False, min_score=0, watched_only=False, yc_only=False, company_key="")
    if "sector" in views._build_where.__kwdefaults__:
        filters["sector"] = ""
    where_sql, params = views._build_where(**filters)
    stats_sql = ("SELECT COUNT(*) AS total, "
                 "SUM(CASE WHEN jobs.experience = 'New grad' THEN 1 ELSE 0 END) AS new_grad, "
                 "SUM(CASE WHEN COALESCE(s.sponsorship, jobs.sponsorship) = 'Yes' THEN 1 ELSE 0 END) AS sponsor_yes, "
                 "SUM(CASE WHEN COALESCE(s.status, 'new') IN ('new', 'saved') THEN 1 ELSE 0 END) AS not_applied "
                 f"{views._FROM}WHERE {where_sql}")
    list_sql = views._SELECT + f"WHERE {where_sql} ORDER BY {views.SORTS['newest']} LIMIT 100 OFFSET 0"

    results: dict = {"database": where, "runs": args.runs, "steps": []}
    steps = results["steps"]

    # Engine 1: no pool (a fresh connection each time), to time connecting on its own.
    from sqlalchemy.pool import NullPool
    fresh = create_engine(url, poolclass=NullPool, connect_args=ro)
    connects = []
    for _ in range(min(args.runs, 10)):
        t = time.perf_counter()
        with fresh.connect() as c:
            connects.append((time.perf_counter() - t) * 1000)
            c.execute(text("SELECT 1"))
    print("Network")
    steps.append(row("connect (new connection)", connects))

    # Engine 2: a pool like the app's, for everything else.
    engine = create_engine(url, pool_pre_ping=True, connect_args=ro)
    with engine.connect() as conn:
        rtt = []
        for _ in range(args.runs):
            t = time.perf_counter()
            conn.execute(text("SELECT 1")).scalar()
            rtt.append((time.perf_counter() - t) * 1000)
        steps.append(row("round trip (SELECT 1)", rtt))

        print("\nDatabase work (server time, network excluded)")
        for label, sql in (("counts (job_stats)", stats_sql), ("100 rows (query_jobs)", list_sql)):
            if postgres:
                server = []
                for _ in range(args.runs):
                    plan = conn.execute(text("EXPLAIN (ANALYZE, FORMAT JSON) " + sql), params).scalar()
                    plan = plan if isinstance(plan, list) else json.loads(plan)
                    server.append(plan[0]["Planning Time"] + plan[0]["Execution Time"])
                steps.append(row(f"server time: {label}", server))
        print("\nSame queries timed from this machine")
        for label, sql in (("counts (job_stats)", stats_sql), ("100 rows (query_jobs)", list_sql)):
            timed = []
            for _ in range(args.runs):
                t = time.perf_counter()
                rows = conn.execute(text(sql), params).mappings().all()
                timed.append((time.perf_counter() - t) * 1000)
            steps.append(row(f"query, timed: {label}", timed))
        results["rows_returned"] = len(rows)

    # The request as the API runs it, before and after the round-trip change.
    from app.db.repository import DB
    db = DB.__new__(DB)
    db.engine = engine
    db.read_engine = create_engine(url, pool_pre_ping=True, connect_args=ro, isolation_level="AUTOCOMMIT")
    with db.read_engine.connect():
        pass  # open the read pool's first connection before timing
    trips = {"n": 0}
    event.listen(engine, "before_cursor_execute", lambda *a, **k: trips.__setitem__("n", trips["n"] + 1))
    event.listen(db.read_engine, "before_cursor_execute", lambda *a, **k: trips.__setitem__("n", trips["n"] + 1))

    def before():  # as deployed until now: each query checks out its own connection, inside BEGIN ... ROLLBACK
        for sql in (stats_sql, list_sql):
            with engine.connect() as c:
                c.execute(text(sql), params).mappings().all()

    def after():  # this change: one connection, autocommit (no BEGIN/ROLLBACK), the app's own code path
        with db.reading() as reader:
            views.job_stats(reader, **filters)
            views.query_jobs(reader, limit=100, offset=0, sort="newest", **filters)

    print("\nWhole request, database part (job counts + 100 rows)")
    for label, fn, extra in (("before: 2 connections, BEGIN/ROLLBACK", before, "2 pre-pings + 2 BEGIN + 2 ROLLBACK"),
                             ("after: 1 connection, autocommit", after, "1 pre-ping")):
        fn()
        whole = []
        for _ in range(args.runs):
            trips["n"] = 0
            t = time.perf_counter()
            fn()
            whole.append((time.perf_counter() - t) * 1000)
        out = row(label, whole)
        out["round_trips"] = f"{trips['n']} queries + {extra}"
        steps.append(out)
        print(f"    round trips: {out['round_trips']}")
    rtt_p50 = next(s["p50_ms"] for s in steps if s["step"].startswith("round trip"))
    results["round_trip_p50_ms"] = rtt_p50

    if not args.no_log:
        sys.path.insert(0, str(BACKEND.parent))
        from datetime import datetime, timezone

        from latency_outreach import append_log, git_commit

        when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        lines = [f"### {when} · database breakdown · {where} · runs={args.runs}" + (f" · {args.note}" if args.note else ""),
                 "", f"Code: {git_commit()}. Read-only connection, timed from the machine running the script.", "",
                 "| step | n | P50 | P95 | round trips |", "|---|---|---|---|---|"]
        lines += [f"| {s['step']} | {s['n']} | {s['p50_ms']} ms | {s['p95_ms']} ms | {s.get('round_trips', '')} |"
                  for s in steps]
        append_log(lines)
        print("\nAppended to PERFORMANCE_LOG.md")

    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=2))
        print(f"\nSaved {args.json}")


if __name__ == "__main__":
    main()
