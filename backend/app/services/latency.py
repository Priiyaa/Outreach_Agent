"""P50/P95 latency of the board's three kinds of work, so a slowdown shows up as a number rather than a feeling.

  rules     labelling a job (experience, tech role, sponsorship, US) and scoring it: no network, no model
  api       the job list request (/api/jobs) every page load makes, against this machine's database
  llm       writing a LinkedIn note or an email: one model request, two when the first draft broke a rule

    python -m app.cli latency --fake        free dry run: a fake model answers at once, no API calls
    python -m app.cli latency --runs 20     20 real drafts (uses your GEMINI_API_KEY and its quota)

Percentiles are nearest-rank. LLM runs that fail (quota, network, a draft the model couldn't get right) are counted
and left out of the timings, because a fast failure would make the model look quicker than it is.
"""
from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable

from .classify import classify_experience, company_key, detect_sponsorship, is_us_location
from .match import load_active_profile, score_job
from .roles import classify_cs_role


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile: the smallest value with at least p% of the values at or below it."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    return ordered[max(0, math.ceil(p / 100 * len(ordered)) - 1)]


def line(label: str, values: list[float]) -> str:
    if not values:
        return f"{label:<34} n=0"
    return f"{label:<34} n={len(values):<5} P50 {percentile(values, 50):8.1f} ms   P95 {percentile(values, 95):8.1f} ms"


def timed(fn: Callable, *args, **kwargs) -> float:
    start = time.perf_counter()
    fn(*args, **kwargs)
    return (time.perf_counter() - start) * 1000


@dataclass
class Report:
    rules: list[float] = field(default_factory=list)
    scoring: list[float] = field(default_factory=list)
    api: dict[str, list[float]] = field(default_factory=dict)
    llm: dict[str, list[float]] = field(default_factory=dict)  # grouped by how many model requests a draft took
    failed: dict[str, int] = field(default_factory=dict)
    fake: bool = False
    notes: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        out = ["DRY RUN (fake model): the LLM numbers below are not real latencies", ""] if self.fake else []
        out.append(line("rules: label one job", self.rules))
        out.append(line("rules: score one job", self.scoring))
        for name, values in self.api.items():
            out.append(line(f"api: {name}", values))
        every = [v for values in self.llm.values() for v in values]
        if every or self.failed:
            out.append(line("llm: draft, all", every))
            for name, values in sorted(self.llm.items()):
                out.append(line(f"  {name}", values))
            failed = ", ".join(f"{n} {why}" for why, n in sorted(self.failed.items())) or "none"
            out.append(f"failed drafts (left out of the timings): {failed}")
        return out + self.notes


def bench_rules(db, profile, limit: int = 500, repeat: int = 5) -> tuple[list[float], list[float]]:
    """Time the labelling rules and the scorer on up to `limit` stored jobs, each `repeat` times."""
    labels, scores = [], []
    rows = db.query("SELECT id, title, department, description, notes, location, source, company FROM jobs "
                    "ORDER BY id LIMIT :n", n=limit)

    def label(r):
        key = company_key(r["company"])
        classify_experience(r["title"], r["description"], r["source"], key)
        classify_cs_role(r["title"], r["department"], r["description"])
        detect_sponsorship(r["description"], r["notes"])
        is_us_location(r["location"])

    for r in rows:
        for _ in range(repeat):
            labels.append(timed(label, r))
    if profile is not None:
        now = datetime.now(timezone.utc)
        for r in db.match_candidates()[:limit]:
            for _ in range(repeat):
                scores.append(timed(score_job, profile, r, now))
    return labels, scores


def bench_api(client, runs: int = 30) -> dict[str, list[float]]:
    """Time the job list the way the board asks for it: best match first, and the newest-first public view."""
    cases = {
        "job list, best match": "/api/jobs?sort=match&limit=100",
        "job list, newest": "/api/jobs?sort=newest&limit=100",
        "universities & government": "/api/jobs?sort=match&sector=public&limit=100",
    }
    out = {}
    for name, url in cases.items():
        client.get(url)  # first request warms caches and connections; not counted
        times = []
        for _ in range(runs):
            start = time.perf_counter()
            resp = client.get(url)
            times.append((time.perf_counter() - start) * 1000)
            resp.raise_for_status()
        out[name] = times
    return out


class CountingWriter:
    """Wraps the model so each draft's number of requests is known (two means the first draft broke a rule)."""

    def __init__(self, writer):
        self.writer, self.calls = writer, 0
        self.model = getattr(writer, "model", "unknown")

    def _generate(self, prompt: str, temperature: float = 0.0) -> str:
        self.calls += 1
        return self.writer._generate(prompt, temperature=temperature)


class FakeWriter:
    """Answers at once with a draft that passes the checks: for a free dry run of the LLM path."""

    model = "fake"

    def _generate(self, prompt: str, temperature: float = 0.0) -> str:
        if "LinkedIn" in prompt:
            body = "Hi, I saw the backend role and built a similar ingestion service in Python. Could we talk briefly?"
            return json.dumps({"subject": "", "body": body})
        words = " ".join(["I built a data pipeline in Python that cut report time from hours to minutes."] * 8)
        return json.dumps({"subject": "Backend role", "body": f"Hello,\n\n{words}\n\nThanks for your time."})


def bench_llm(writer, job: dict, profile, resume_text: str, runs: int,
              on_progress: Callable[[int], None] = lambda i: None) -> tuple[dict[str, list[float]], dict[str, int]]:
    """Write `runs` drafts one at a time, alternating LinkedIn note and email."""
    from .llm import LLMUnavailable
    from .outreach import DraftError, write_draft

    grouped: dict[str, list[float]] = {}
    failed: dict[str, int] = {}
    for i in range(runs):
        kind = ("linkedin", "email")[i % 2]
        counting = CountingWriter(writer)
        start = time.perf_counter()
        try:
            write_draft(counting, kind, job, profile, resume_text)
        except LLMUnavailable:
            failed["model unavailable (quota or network)"] = failed.get("model unavailable (quota or network)", 0) + 1
            if counting.calls <= 1 and i == 0:
                break  # the key or quota is the problem: more tries would fail the same way
            continue
        except (DraftError, ValueError):
            failed["unusable draft"] = failed.get("unusable draft", 0) + 1
            continue
        finally:
            on_progress(i + 1)
        ms = (time.perf_counter() - start) * 1000
        requests = "1 request" if counting.calls == 1 else f"{counting.calls} requests (rewritten)"
        grouped.setdefault(f"{kind}, {requests} · {counting.model}", []).append(ms)
    return grouped, failed


def run(db, root, client, writer, runs: int, fake: bool, on_progress=lambda i: None) -> Report:
    report = Report(fake=fake)
    profile = load_active_profile(db, root, "me")
    report.rules, report.scoring = bench_rules(db, profile)
    report.api = bench_api(client)
    if runs <= 0:
        return report
    if profile is None:
        report.notes.append("LLM path skipped: save a profile on the Profile page first.")
        return report
    job = db.query("SELECT j.id, j.title, j.company, j.location, j.description FROM job_matches m "
                   "JOIN jobs j ON j.id = m.job_id WHERE m.profile = 'me' AND j.description != '' "
                   "ORDER BY m.score DESC LIMIT 1")
    if not job:
        report.notes.append("LLM path skipped: no scored job with a description to draft for.")
        return report
    resume = db.resume_text(profile.resume_id) if profile.resume_id else ""
    if not resume.strip():
        if not fake:
            report.notes.append("LLM path skipped: no saved resume text (upload a resume on the Profile page).")
            return report
        resume = "Software engineer. Built data pipelines in Python and SQL; shipped a FastAPI service."
    report.llm, report.failed = bench_llm(FakeWriter() if fake else writer, dict(job[0]), profile, resume, runs,
                                          on_progress)
    return report
