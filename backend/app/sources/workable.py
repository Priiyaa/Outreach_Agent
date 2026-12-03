"""Workable career sites (apply.workable.com/<account>), through the public widget API: one request returns every
open job with its description. Board slug: the account name in the URL, e.g. "coldquanta"."""
from __future__ import annotations

from ..domain import Job
from .base import Source, html_to_text, to_date

API = "https://apply.workable.com/api/v1/widget/accounts"


def location_text(job: dict) -> str:
    place = ", ".join(x for x in (job.get("city"), job.get("state"), job.get("country")) if x)
    others = [", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
              for loc in (job.get("locations") or [])[1:]]
    place = "; ".join([p for p in [place, *others] if p])
    return f"{place} (Remote)" if job.get("telecommuting") and "remote" not in place.lower() else place


class Workable(Source):
    name = "workable"

    def fetch(self, entry: dict) -> list[Job]:
        slug, company = entry["slug"], entry["name"]
        data = self.get(f"{API}/{slug}", params={"details": "true"})
        jobs = []
        for j in data.get("jobs") or []:
            code = str(j.get("shortcode") or "")
            if not code:
                continue
            jobs.append(Job(
                source=self.name, board=slug, company=company, ext_id=code, title=(j.get("title") or "").strip(),
                url=j.get("url") or f"https://apply.workable.com/{slug}/j/{code}/",
                location=location_text(j), department=j.get("department") or "",
                remote=bool(j.get("telecommuting")), posted_at=to_date(j.get("published_on") or j.get("created_at")),
                description=html_to_text(j.get("description")),
            ))
        return jobs
