"""The same role posted once per city. Large employers (Workday sites especially) post one requisition per location,
so the board showed the same job five times. Each job gets a fingerprint of its company, title and description with
its own city names taken out; jobs sharing a fingerprint are one role. The board shows one row per role, with the
other cities listed on it ("also in Austin, TX; Seattle, WA"), and the rest are hidden, not deleted.

Curated lists (jobright, simplify) carry no description, so their copy of a role never shares a fingerprint with the
company's own posting. When the company's own board has a posting with the same company and title, the list's copy is
folded under it: the direct posting is the source of truth for experience and sponsorship, and the board no longer
shows two rows that disagree about the same job.

Jobs you have acted on (saved, applied, skipped, labelled) are never folded away: each stays its own row.
"""
from __future__ import annotations

import hashlib
import re

from ..domain import DIRECT_SOURCES, clean_title

MIN_DESCRIPTION = 200  # shorter descriptions are too generic to say two postings are the same role
_LEAD_ORDER = {"applied": 0, "saved": 1, "skipped": 2}  # which posting a role's row shows; then labelled, then new


def _touched(r) -> bool:
    return r["status"] != "new" or bool(r["labelled"])

_DIRECT = ", ".join(f"'{s}'" for s in DIRECT_SOURCES)
# a job anyone acted on: the strongest action decides how it ranks as the role's shown row
_STATUS_SQL = (
    "COALESCE((SELECT CASE MIN(CASE s.status WHEN 'applied' THEN 0 WHEN 'saved' THEN 1 WHEN 'skipped' THEN 2 "
    "ELSE 9 END) WHEN 0 THEN 'applied' WHEN 1 THEN 'saved' WHEN 2 THEN 'skipped' ELSE 'new' END "
    "FROM user_job_state s WHERE s.job_id = j.id), 'new') AS status, "
    "CASE WHEN EXISTS (SELECT 1 FROM match_labels l WHERE l.job_id = j.id) THEN 1 ELSE 0 END AS labelled "
)
_SPLIT = re.compile(r"[,;/|()\n]+|\s+-\s+")
_NON_WORD = re.compile(r"[^a-z0-9]+")


def _place_names(location: str) -> list[str]:
    """'US, CA, Santa Clara; Remote - Austin' -> ['santa clara', 'remote', 'austin'] (parts of 4+ letters, so state
    codes and 'US' don't eat into ordinary words)."""
    parts = {p.strip().lower() for p in _SPLIT.split(location or "")}
    return sorted((p for p in parts if len(p) >= 4), key=len, reverse=True)


def _normalise(text: str, places: list[str]) -> str:
    text = (text or "").lower()
    for place in places:
        text = re.sub(rf"\b{re.escape(place)}\b", " ", text)
    return _NON_WORD.sub(" ", text).strip()


def title_key(title: str) -> str:
    """'Aerospace Tools &amp; Software Engineer' and 'Aerospace Tools & Software Engineer' -> the same key."""
    return _NON_WORD.sub(" ", clean_title(title).lower()).strip()


def role_key(company_key: str | None, title: str, location: str, description: str) -> str:
    """A fingerprint shared by postings of the same role in different cities; '' when the description is too short
    to tell."""
    if len((description or "").strip()) < MIN_DESCRIPTION:
        return ""
    places = _place_names(location)
    text = "\n".join([company_key or "", _normalise(title, places), _normalise(description, places)])
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:20]


def fill_role_keys(db, batch: int = 500) -> int:
    """Work out the fingerprint for open jobs that don't have one yet (new, or changed since)."""
    rows = db.query("SELECT id, company_key, title, location, description FROM jobs "
                    "WHERE role_key IS NULL AND closed_at IS NULL")
    updates = [{"id": r["id"], "key": role_key(r["company_key"], r["title"], r["location"], r["description"])}
               for r in rows]
    for i in range(0, len(updates), batch):
        db.execute("UPDATE jobs SET role_key = :key WHERE id = :id", updates[i:i + batch])
    return len(updates)


def group_duplicates(db) -> dict:
    """Fold each role's extra postings under one shown row. Only rows whose grouping changed are written.
    Returns {"roles": roles posted in more than one place, "hidden": postings folded away}."""
    fill_role_keys(db)
    # rows that no longer belong to any group (closed, or no fingerprint) go back to normal
    # (open curated-list rows are handled by _fold_list_copies below)
    db.execute("UPDATE jobs SET dup_of = NULL, also_in = '' WHERE (dup_of IS NOT NULL OR also_in != '') "
               f"AND (closed_at IS NOT NULL OR (COALESCE(role_key, '') = '' AND source IN ({_DIRECT})))")
    rows = db.query(
        "SELECT j.id, j.role_key, j.location, j.first_seen, j.dup_of, j.also_in, " + _STATUS_SQL +
        "FROM jobs j WHERE j.closed_at IS NULL AND j.role_key != ''")
    groups: dict[str, list] = {}
    for r in rows:
        groups.setdefault(r["role_key"], []).append(r)

    want: dict[str, tuple] = {}  # id -> (dup_of, also_in)
    roles = hidden = 0
    for members in groups.values():
        members.sort(key=lambda r: (_LEAD_ORDER.get(r["status"], 3 if r["labelled"] else 4), r["first_seen"] or "", r["id"]))
        shown, folded = members[0], [r for r in members[1:] if not _touched(r)]
        for r in members:
            want[r["id"]] = (None, "")
        if folded:
            roles += 1
            hidden += len(folded)
            places = list(dict.fromkeys(r["location"] for r in folded if r["location"] and r["location"] != shown["location"]))
            want[shown["id"]] = (None, "; ".join(places))
            for r in folded:
                want[r["id"]] = (shown["id"], "")

    changes = [{"id": r["id"], "dup_of": want[r["id"]][0], "also_in": want[r["id"]][1]}
               for r in rows if (r["dup_of"], r["also_in"] or "") != want[r["id"]]]
    list_copies = _fold_list_copies(db)
    changes += list_copies["changes"]
    for i in range(0, len(changes), 500):
        db.execute("UPDATE jobs SET dup_of = :dup_of, also_in = :also_in WHERE id = :id", changes[i:i + 500])
    return {"roles": roles, "hidden": hidden + list_copies["hidden"], "changed": len(changes)}


def _fold_list_copies(db) -> dict:
    """Fold each open curated-list row under the company's own posting of the same title, when there is one.
    Returns {"hidden": rows folded, "changes": rows whose dup_of must change}."""
    rows = db.query(
        "SELECT j.id, j.source, j.company_key, j.title, j.dup_of, j.also_in, " + _STATUS_SQL +
        "FROM jobs j WHERE j.closed_at IS NULL AND COALESCE(j.company_key, '') != ''")
    direct: dict[tuple, str] = {}
    for r in sorted(rows, key=lambda r: r["id"]):
        if r["source"] in DIRECT_SOURCES:
            direct.setdefault((r["company_key"], title_key(r["title"])), r["id"])
    hidden, changes = 0, []
    for r in rows:
        if r["source"] in DIRECT_SOURCES:
            continue
        target = None if _touched(r) else direct.get((r["company_key"], title_key(r["title"])))
        hidden += target is not None
        if (r["dup_of"], r["also_in"] or "") != (target, ""):
            changes.append({"id": r["id"], "dup_of": target, "also_in": ""})
    return {"hidden": hidden, "changes": changes}
