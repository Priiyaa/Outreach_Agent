"""Find a company's own careers board from its name, for companies we only know from job lists.

jobright links go to jobright.ai, not to the employer, so `cli discover` can't read a board from them. Most careers
pages run on an applicant tracking system with a public JSON board named after the company ("acme", "acme-inc"), so
this tries those names on Greenhouse, Lever, Ashby, SmartRecruiters and Workable.

A board is accepted only when it lists one of the exact titles the job lists show for that company: a board that
merely exists under the same name could belong to a different company, and that check rules it out. Workday sites
can't be guessed (their host and site names vary), so they are left to `cli discover`, which reads them from links.
"""
from __future__ import annotations

import re
from typing import Callable, Iterable, Optional

from ..sources.base import NotFound
from .classify import company_key
from .duplicates import title_key

# Tried in this order; most early-career tech employers are on the first three.
ATS_ORDER = ("greenhouse", "ashby", "lever", "smartrecruiters", "workable")


def slug_guesses(company: str) -> list[str]:
    """'General Atomics Inc.' -> ['generalatomics', 'general-atomics', 'generalatomicsinc', 'general-atomics-inc']."""
    full = re.findall(r"[a-z0-9]+", (company or "").lower().replace("&", " and "))
    short = company_key(company).split()  # without Inc, LLC, Corp ...
    guesses = []
    for words in (short, full):
        if words:
            guesses += ["".join(words), "-".join(words)]
    return list(dict.fromkeys(g for g in guesses if len(g) >= 3))


def find_board(company: str, titles: Iterable[str], fetch: Callable[[str, dict], list]) -> Optional[tuple[str, str]]:
    """(source, slug) of the company's board, or None. `titles` are the company's titles from the job lists.
    `fetch(source, entry)` returns the board's jobs and raises NotFound for a board that doesn't exist."""
    wanted = {title_key(t) for t in titles if t}
    if not wanted:
        return None
    for source in ATS_ORDER:
        for slug in slug_guesses(company):
            try:
                jobs = fetch(source, {"name": company, "slug": slug})
            except NotFound:
                continue
            except Exception:  # a board that errors is not evidence either way
                continue
            if wanted & {title_key(j.title) for j in jobs}:
                return source, slug
    return None
