"""Which employers are universities or government, for the board's "Universities & government" tab.

Universities matter to international students for one reason above all: they (and their non-profit research
affiliates) are exempt from the H-1B cap, so they can sponsor at any time of year with no lottery. Government
employers are listed separately because most state and local agencies don't sponsor visas.

An employer's sector comes from its config entry (`sector: university` or `sector: government`) when one is given,
otherwise from its name. Stored as company_tags rows with tag "sector", refreshed on every fetch.
"""
from __future__ import annotations

import re

from .classify import company_key

UNIVERSITY, GOVERNMENT = "university", "government"
SECTORS = (UNIVERSITY, GOVERNMENT)

_UNIVERSITY = re.compile(
    r"\b(?:university|universities|college|institute\s+of\s+technology|polytechnic|school\s+of\s+mines"
    r"|community\s+college|state\s+university\s+system|board\s+of\s+regents)\b|\b(?:mit|caltech|ucla|cuny|suny)\b",
    re.I,
)
_GOVERNMENT = re.compile(
    r"^(?:state\s+of|commonwealth\s+of|city\s+(?:and\s+county\s+)?of|county\s+of|town\s+of|village\s+of"
    r"|department\s+of|office\s+of)\b|\b(?:county|parish|municipality)$|\bcounty\s+government\b"
    r"|\b(?:public\s+schools|school\s+district|transit\s+authority|port\s+authority|housing\s+authority)\b",
    re.I,
)
# Names the patterns would misread: companies with "University" or "College" in a recruiting-page name are entered
# by their company name, so these cover the rest.
_NOT_PUBLIC = re.compile(r"\b(?:college\s+board|collegevine|university\s+recruiting|american\s+college\s+of)\b", re.I)


def sector_of(name: str, configured: str | None = None) -> str | None:
    """"university", "government" or None (a company)."""
    if configured:
        value = configured.strip().lower()
        return value if value in SECTORS else None
    name = name or ""
    if _NOT_PUBLIC.search(name):
        return None
    if _UNIVERSITY.search(name):
        return UNIVERSITY
    if _GOVERNMENT.search(name):
        return GOVERNMENT
    return None


def sync_sector_tags(db, targets: list[tuple[str, dict]]) -> dict[str, int]:
    """Make company_tags' "sector" rows match the fetch targets. Returns how many employers of each sector."""
    rows: dict[str, dict] = {}
    for _, entry in targets:
        sector = sector_of(entry.get("name", ""), entry.get("sector"))
        if sector:
            key = company_key(entry["name"])
            rows[key] = {"k": key, "d": sector}
    db.execute("DELETE FROM company_tags WHERE tag = 'sector'")
    if rows:
        db.execute("INSERT INTO company_tags (company_key, tag, detail) VALUES (:k, 'sector', :d)", list(rows.values()))
    counts = {s: 0 for s in SECTORS}
    for r in rows.values():
        counts[r["d"]] += 1
    return counts


SECTOR_FILTERS = ("company", "public", *SECTORS)


def sector_clause(sector: str) -> str:
    """SQL for the job list's sector filter: "company" (the main Jobs tab: not a university or government),
    "public" (both), or one of SECTORS (that one; its value goes in the :sector parameter)."""
    tagged = "SELECT company_key FROM company_tags WHERE tag = 'sector'"
    if sector == "company":
        return f"jobs.company_key NOT IN ({tagged})"
    if sector == "public":
        return f"jobs.company_key IN ({tagged})"
    if sector in SECTORS:
        return f"jobs.company_key IN ({tagged} AND detail = :sector)"
    raise ValueError(f"unknown sector filter: {sector!r}")
