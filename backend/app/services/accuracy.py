"""How accurate is the job board? Measured on a random sample of the jobs the Jobs tab shows.

Three kinds of check:

1. Still open (automatic). Each sampled posting is looked up on the employer's own site, through the same public
   APIs the fetch uses (Greenhouse, Lever, Ashby, Workday, SmartRecruiters), so "closed" means the employer took it
   down, not that a page failed to load. Other sites get a plain page request (404/410 = closed).
2. Duplicates and freshness (automatic, over everything shown): rows sharing company, title and location; how long
   ago a fetch last saw each job.
3. The labels (tech role, US location, experience, sponsorship, years asked), checked by an independent judge: an
   LLM reads the full description and answers the same questions with a quote. Where board and judge agree, that is
   taken as the truth; where they disagree, a person (or Claude, saying so) reads the quote and fills the truth
   column. Accuracy = the share of sampled jobs where the board's answer matches the truth, with a 95% interval.

The board and the judge agreeing on a wrong answer is possible and is not caught here; reading a few agreeing rows by
hand puts a bound on it.
"""
from __future__ import annotations

import csv
import json
import math
import random
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import requests

from .classify import years_required
from .duplicates import title_key
from .views import query_jobs

FIELDS = ["tech", "us", "experience", "sponsorship", "years"]
JUDGE_CHARS = 8000  # enough for the requirements and the legal small print at the end of most postings

JUDGE_PROMPT = """You check a job board's labels. Read the job posting and answer for it alone. Reply with JSON only:
{{"tech": true/false, "us": true/false, "experience": "New grad" | "Experienced" | "Unclear",
  "sponsorship": "Yes" | "No" | "Unknown", "sponsorship_quote": "...", "years": number or null, "years_quote": "..."}}

- tech: the main work is software, data, ML/AI, IT infrastructure, security, or computing research.
- us: the job can be done in the United States (a US city or state, or remote in the US).
- experience: "New grad" if open to someone with 0-2 years (entry level, new grad, junior, I/II levels, or asks at
  most 2 years); "Experienced" if it asks 3+ years or the title is senior, staff, lead, principal or manager;
  "Unclear" only if neither can be told.
- sponsorship: "No" if the posting says it won't sponsor visas now or later, needs US citizenship, permanent
  residency or a security clearance, or needs work authorization without sponsorship; "Yes" if it says it sponsors
  or will consider sponsoring; "Unknown" if it doesn't say. Quote the sentence ("" if Unknown).
- years: the fewest years of experience asked of someone with a bachelor's degree (the required qualifications,
  not preferred ones); null if no number is given. Quote the sentence ("" if null).

Title: {title}
Company: {company}
Location: {location}

Posting:
{description}"""


# ---- the sample -------------------------------------------------------------------------------------------------

def shown_jobs(db) -> list[dict]:
    """Every job the Jobs tab shows with its default filters (open, US, tech roles, companies, no internships)."""
    return query_jobs(db, sort="newest", us_only=True, cs_related_only=True, include_internships=False,
                      include_closed=False, sector="company")


def sample(rows: list[dict], n: int, seed: int) -> list[dict]:
    return random.Random(seed).sample(rows, min(n, len(rows)))


def board_answers(row: dict, description: str) -> dict:
    """What the board says about a job, in the judge's terms."""
    return {"tech": True, "us": True,  # everything on the Jobs tab passed both filters
            "experience": row["experience"], "sponsorship": row["sponsorship"],
            "years": years_required(description or "")}


# ---- still open? ------------------------------------------------------------------------------------------------

def _get(session: requests.Session, url: str) -> Optional[requests.Response]:
    try:
        return session.get(url, timeout=20)
    except requests.RequestException:
        return None


def _status(resp: Optional[requests.Response], open_if: Callable[[requests.Response], bool] = lambda r: True) -> str:
    if resp is None:
        return "unknown"
    if resp.status_code in (404, 410):
        return "closed"
    if resp.ok:
        return "open" if open_if(resp) else "closed"
    return "unknown"


def check_open(row: dict, session: requests.Session, ashby_boards: dict[str, set]) -> str:
    """'open', 'closed' or 'unknown' for one posting, asked of the employer's own site."""
    source, board, ext = row["source"], row["board"], row["ext_id"]
    if source == "greenhouse":
        return _status(_get(session, f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{ext}"))
    if source == "lever":
        resp = _get(session, f"https://api.lever.co/v0/postings/{board}/{ext}")
        if resp is not None and resp.status_code == 404:  # EU-hosted boards
            resp = _get(session, f"https://api.eu.lever.co/v0/postings/{board}/{ext}")
        return _status(resp)
    if source == "smartrecruiters":
        return _status(_get(session, f"https://api.smartrecruiters.com/v1/companies/{board}/postings/{ext}"),
                       lambda r: r.json().get("active", True) is not False)
    if source == "ashby":
        if board not in ashby_boards:
            resp = _get(session, f"https://api.ashbyhq.com/posting-api/job-board/{board}")
            ashby_boards[board] = {j.get("id") for j in (resp.json().get("jobs") or [])} if resp is not None and resp.ok \
                else None
        ids = ashby_boards[board]
        return "unknown" if ids is None else "open" if ext in ids else "closed"
    if source == "workday":
        from ..sources.workday import api_base, page_base
        base = page_base(board)
        if not row["url"].startswith(base):
            return "unknown"
        return _status(_get(session, api_base(board) + row["url"][len(base):]),
                       lambda r: bool((r.json() or {}).get("jobPostingInfo")))
    return _status(_get(session, row["url"]))  # workable, successfactors, sitemap: the page itself


# ---- duplicates and freshness over everything shown ---------------------------------------------------------------

def duplicate_rate(rows: list[dict]) -> dict:
    """Rows beyond the first in each group of the same company, title and location."""
    exact = Counter((r["company_key"], title_key(r["title"]), (r["location"] or "").lower()) for r in rows)
    loose = Counter((r["company_key"], title_key(r["title"])) for r in rows)
    extra = sum(c - 1 for c in exact.values())
    return {"shown": len(rows), "duplicate_rows": extra, "rate": extra / len(rows) if rows else 0.0,
            "same_title_other_city": sum(c - 1 for c in loose.values()) - extra,
            "examples": [k for k, c in exact.most_common(5) if c > 1]}


def freshness(rows: list[dict], last_seen: dict[str, str], now: Optional[datetime] = None) -> dict:
    """How long ago a fetch last saw each shown job (a job not seen for days may be gone)."""
    now = now or datetime.now(timezone.utc)
    ages = sorted((now - datetime.fromisoformat(last_seen[r["id"]])).total_seconds() / 3600
                  for r in rows if last_seen.get(r["id"]))
    if not ages:
        return {"n": 0}
    pct = lambda h: sum(a <= h for a in ages) / len(ages)  # noqa: E731
    return {"n": len(ages), "within_24h": pct(24), "within_48h": pct(48), "within_7d": pct(24 * 7),
            "median_hours": ages[len(ages) // 2], "max_hours": ages[-1]}


# ---- the judge --------------------------------------------------------------------------------------------------

def judge(generate: Callable[[str], str], row: dict, description: str) -> dict:
    """The judge's answers for one job; {} when its reply can't be read."""
    prompt = JUDGE_PROMPT.format(title=row["title"], company=row["company"], location=row["location"],
                                 description=(description or "")[:JUDGE_CHARS])
    try:
        data = json.loads(re.sub(r"^```(?:json)?|```$", "", generate(prompt).strip()).strip())
    except (ValueError, TypeError):
        return {}
    if isinstance(data, list):  # some replies wrap the object in a list
        data = data[0] if data else {}
    if not isinstance(data, dict):
        return {}
    years = data.get("years")
    return {"tech": bool(data.get("tech")), "us": bool(data.get("us")),
            "experience": str(data.get("experience") or "Unclear"), "sponsorship": str(data.get("sponsorship") or
                                                                                         "Unknown"),
            "years": int(years) if isinstance(years, (int, float)) else None,
            "sponsorship_quote": str(data.get("sponsorship_quote") or "")[:300],
            "years_quote": str(data.get("years_quote") or "")[:300]}


# ---- the worksheet: one row per sampled job ---------------------------------------------------------------------

def _cell(value) -> str:
    return "none" if value is None else str(value)  # "none" = no number stated; "" = not answered


def worksheet_rows(sampled: list[dict], descriptions: dict[str, str], open_status: dict[str, str],
                   verdicts: dict[str, dict]) -> list[dict]:
    """Board answer, judge answer and a truth column per field. Truth is filled where the two agree and left blank
    where they don't, for someone to settle by reading the quote and the posting."""
    out = []
    for row in sampled:
        board = board_answers(row, descriptions.get(row["id"], ""))
        verdict = verdicts.get(row["id"], {})
        line = {"id": row["id"], "company": row["company"], "title": row["title"], "location": row["location"],
                "url": row["url"], "source": row["source"], "open_now": open_status.get(row["id"], "unknown"),
                "judged": "yes" if verdict else ""}
        for f in FIELDS:
            b, j = _cell(board[f]), _cell(verdict.get(f)) if verdict else ""
            line[f"board_{f}"], line[f"judge_{f}"] = b, j
            line[f"truth_{f}"] = b if verdict and b == j else ""
        line["sponsorship_quote"] = verdict.get("sponsorship_quote", "")
        line["years_quote"] = verdict.get("years_quote", "")
        line["settled_by"] = ""  # who filled the blank truth cells (a name, or "claude")
        out.append(line)
    return out


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


# ---- scoring ----------------------------------------------------------------------------------------------------

def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% interval for a proportion k/n (Wilson score), sound for small samples and for 0% or 100%."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def score(rows: list[dict]) -> dict:
    """Per field: how often the board matches the truth (rows with the truth filled), plus what is still unsettled.
    Also: share of sampled jobs still open, and, for sponsorship, how often a stated "No" was caught."""
    result = {}
    for f in FIELDS:
        judged = [r for r in rows if r.get("judged") == "yes"]
        settled = [r for r in judged if r.get(f"truth_{f}", "") != ""]
        right = sum(r[f"board_{f}"] == r[f"truth_{f}"] for r in settled)
        lo, hi = wilson(right, len(settled))
        result[f] = {"n": len(settled), "right": right, "accuracy": right / len(settled) if settled else None,
                     "ci95": (lo, hi), "unsettled": len(judged) - len(settled),
                     "wrong": [(r["company"], r["title"], r[f"board_{f}"], r[f"truth_{f}"])
                               for r in settled if r[f"board_{f}"] != r[f"truth_{f}"]]}
    said_no = [r for r in rows if r.get("truth_sponsorship") == "No"]
    caught = sum(r["board_sponsorship"] == "No" for r in said_no)
    result["sponsorship_no_recall"] = {"n": len(said_no), "caught": caught, "ci95": wilson(caught, len(said_no))}
    checked = [r for r in rows if r.get("open_now") in ("open", "closed")]
    still = sum(r["open_now"] == "open" for r in checked)
    result["open_now"] = {"n": len(checked), "open": still, "rate": still / len(checked) if checked else None,
                          "ci95": wilson(still, len(checked)),
                          "unknown": sum(r.get("open_now") == "unknown" for r in rows)}
    return result
