"""SmartRecruiters career sites (jobs.smartrecruiters.com/<Company>/...), through the public postings API.

The listing (100 per request, filtered to the US) gives title, location, department and the date it was released.
The description takes one more request per posting, so, as with Workday, it is fetched only for postings that could be
US tech roles, are recent enough to be kept (entry["fresh_days"]) and whose description this database doesn't hold yet
(entry["known"]). Board slug: the company identifier in the URL, e.g. "WesternDigital".
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

from ..domain import Job
from .base import Source, html_to_text, to_date
from .workday import worth_a_description

API = "https://api.smartrecruiters.com/v1/companies"
PAGE = 100
MAX_PAGES = 30
DETAIL_WORKERS = 3
SECTIONS = ("jobDescription", "qualifications", "additionalInformation")  # the company blurb is left out


def location_text(loc: dict) -> str:
    loc = loc or {}
    place = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region")) if x)
    if loc.get("country") == "us" and "united states" not in place.lower() and ", us" not in place.lower():
        place = f"{place}, United States".lstrip(", ")
    return f"{place} (Remote)" if loc.get("remote") and "remote" not in place.lower() else place


def description(detail: dict) -> str:
    sections = ((detail or {}).get("jobAd") or {}).get("sections") or {}
    parts = []
    for key in SECTIONS:
        block = sections.get(key) or {}
        text = html_to_text(block.get("text"))
        if text:
            parts.append(f"{block.get('title') or ''}\n{text}".strip())
    return "\n\n".join(parts)


class SmartRecruiters(Source):
    name = "smartrecruiters"

    def _list(self, slug: str) -> list[dict]:
        postings: list[dict] = []
        for page in range(MAX_PAGES):
            data = self.get(f"{API}/{slug}/postings", params={"limit": PAGE, "offset": page * PAGE, "country": "us"})
            batch = data.get("content") or []
            postings.extend(batch)
            if len(batch) < PAGE or len(postings) >= int(data.get("totalFound") or 0):
                break
        return postings

    def fetch(self, entry: dict) -> list[Job]:
        slug, company = entry["slug"], entry["name"]
        known = entry.get("known") or {}
        fresh_days = entry.get("fresh_days")
        cutoff = (date.today() - timedelta(days=int(fresh_days))).isoformat() if fresh_days else None
        jobs: dict[str, Job] = {}
        wanted = []
        for p in self._list(slug):
            ext_id = str(p.get("id") or "")
            if not ext_id:
                continue
            title = (p.get("name") or "").strip()
            location = known.get(ext_id) or location_text(p.get("location") or {})
            posted = to_date(p.get("releasedDate"))
            jobs[ext_id] = Job(
                source=self.name, board=slug, company=company, ext_id=ext_id, title=title,
                url=f"https://jobs.smartrecruiters.com/{slug}/{ext_id}", location=location,
                department=((p.get("department") or {}).get("label") or ""),
                remote=bool((p.get("location") or {}).get("remote")), posted_at=posted,
            )
            too_old = cutoff is not None and posted is not None and posted < cutoff
            if ext_id not in known and not too_old and worth_a_description(title, location):
                wanted.append(ext_id)

        def detail(ext_id: str):
            try:
                return ext_id, self.get(f"{API}/{slug}/postings/{ext_id}")
            except Exception:  # one posting failing must not fail the board; it is retried next run
                return ext_id, {}

        with ThreadPoolExecutor(max_workers=DETAIL_WORKERS) as pool:
            for ext_id, info in pool.map(detail, wanted):
                if info:
                    jobs[ext_id].description = description(info)
                    jobs[ext_id].url = info.get("postingUrl") or jobs[ext_id].url
        return list(jobs.values())
