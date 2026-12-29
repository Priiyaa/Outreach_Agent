"""Career sites that can only be read through their sitemap (e.g. explore.jobs.ufl.edu, the University of Florida).

Some sites put their job pages and search API behind bot protection, or forbid them in robots.txt, but publish a
sitemap for crawlers. Each sitemap entry is one job: its link, which spells out the title and place, and the date it
last changed. That is all this source reads: one request per fetch, nothing the site asks crawlers to stay out of.
There is no description, so labels rest on the title, and the board links to the real posting.

Config entry (all but name and slug optional):
  name, slug            employer name; the site's host name
  path_prefix           only links under this path are jobs (default "/jobs/")
  strip_suffix          text every job link ends with, removed first (e.g. "-florida-united-states")
  places                link endings mapped to a location, e.g. {main-campus-gainesville-fl: "Gainesville, FL"}
  default_location      the location when no place matches (e.g. "Florida")
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from urllib.parse import unquote, urlparse

from ..domain import Job
from .base import Source, to_date
from .successfactors import tidy_title

SM = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
_UUID = re.compile(r"-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def parse_sitemap(text: str) -> list[tuple[str, str]]:
    """(link, lastmod) for every <url>. A sitemap that declares entities is refused."""
    if "<!DOCTYPE" in text[:2000] or "<!ENTITY" in text:
        raise ValueError("sitemap declares a DTD or entities; refusing to parse it")
    root = ET.fromstring(text)
    out = []
    for url in root.iter(f"{SM}url"):
        link = (url.findtext(f"{SM}loc") or "").strip()
        if link:
            out.append((link, (url.findtext(f"{SM}lastmod") or "").strip()))
    return out


def job_from_link(link: str, entry: dict) -> tuple[str, str, str] | None:
    """(ext_id, title, location) spelled out by a job link, or None if the link isn't a job."""
    path = unquote(urlparse(link).path)
    prefix = entry.get("path_prefix", "/jobs/")
    if not path.startswith(prefix) or len(path) <= len(prefix):
        return None
    slug = path[len(prefix):].strip("/").lower()
    if "/" in slug:
        return None
    ext_id = slug
    slug = _UUID.sub("", slug)
    suffix = entry.get("strip_suffix", "")
    if suffix and slug.endswith(suffix):
        slug = slug[: -len(suffix)]
    location = entry.get("default_location", "")
    for ending in sorted(entry.get("places") or {}, key=len, reverse=True):
        if slug.endswith("-" + ending):
            slug, location = slug[: -len(ending) - 1], entry["places"][ending]
            break
    title = tidy_title(slug.replace("-", " ").upper())
    return (ext_id, title, location) if title else None


class Sitemap(Source):
    name = "sitemap"

    def fetch(self, entry: dict) -> list[Job]:
        host, company = entry["slug"], entry["name"]
        jobs = []
        for link, lastmod in parse_sitemap(self.get_text(f"https://{host}/sitemap.xml")):
            found = job_from_link(link, entry)
            if not found:
                continue
            ext_id, title, location = found
            jobs.append(Job(source=self.name, board=host, company=company, ext_id=ext_id, title=title, url=link,
                            location=location, posted_at=to_date(lastmod)))
        return jobs
