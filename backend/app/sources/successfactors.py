"""SAP SuccessFactors career sites (e.g. jobs.myflorida.com, the State of Florida), through the job feed these sites
publish for job search engines: https://<site>/sitemal.xml, one request with every open job and its description.

The feed is the site's own export for Google, Indeed and the like, and robots.txt allows it (unlike /services/, where
the RSS feed lives). Board slug: the site's host name, e.g. "jobs.myflorida.com".
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from ..domain import Job
from .base import Source, html_to_text, to_date

G = "{http://base.google.com/ns/1.0}"
_ROMAN = {"Ii", "Iii", "Iv", "Vi", "Vii", "Viii", "Ix", "Xi", "Xii"}
_SMALL = {"of", "and", "in", "for", "the", "at", "to", "or", "on", "with"}
_KEEP_UPPER = {"IT", "GIS", "HR", "US", "FL", "DOT", "SQL", "ERP", "UF", "AI", "QA", "CJIS", "OPS", "OIT", "DCF", "DOS", "SES", "DMS", "FDOT", "FDLE", "DEP", "AHCA", "DOR"}


def parse_feed(text: str) -> list:
    """The feed's <item> elements. A feed that declares entities is refused, so it can't expand into gigabytes."""
    if "<!DOCTYPE" in text[:2000] or "<!ENTITY" in text:
        raise ValueError("feed declares a DTD or entities; refusing to parse it")
    channel = ET.fromstring(text).find("channel")
    return [] if channel is None else channel.findall("item")


def tidy_title(title: str) -> str:
    """'SYSTEMS PROGRAMMER II - 60062363 (TAMPA, FL, US, 33602)' -> 'Systems Programmer II'. Drops the location the
    feed appends and the position numbers agencies put in titles; ALL-CAPS titles become title case."""
    title = re.sub(r"\s*\([^()]*,\s*US(?:,\s*\d{5})?\)\s*$", "", title or "").strip()
    title = re.sub(r"^\d{6,}\s*[-–]\s*", "", title)  # "68065061 - SYSTEMS PROJECT CONSULTANT"
    title = re.sub(r"\s*[-–]\s*\d{6,}(?:\s+\d+)?\s*$", "", title)  # "... - 71001664 1"
    letters = [c for c in title if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8:
        words = []
        for word in title.split():
            core = re.sub(r"[^A-Za-z]", "", word)
            if core.upper() in _KEEP_UPPER or core.capitalize() in _ROMAN:
                words.append(word)
            elif words and word.lower() in _SMALL:
                words.append(word.lower())
            else:
                words.append(word.capitalize() if word.isalpha() else word.title())
        title = " ".join(words)
    return title.strip()


def tidy_location(raw: str) -> str:
    """'TALLAHASSEE, FL, US, 32301' -> 'Tallahassee, FL'."""
    parts = [p.strip() for p in (raw or "").split(",") if p.strip()]
    parts = [p for p in parts if p.upper() not in ("US", "USA") and not re.fullmatch(r"\d{5}(?:-\d{4})?", p)]
    if not parts:
        return ""
    city = parts[0].title() if parts[0].isupper() else parts[0]
    return ", ".join([city, *parts[1:]])


class SuccessFactors(Source):
    name = "successfactors"

    def fetch(self, entry: dict) -> list[Job]:
        host, company = entry["slug"], entry["name"]
        items = parse_feed(self.get_text(f"https://{host}/sitemal.xml"))
        jobs = []
        for item in items:
            ext_id = (item.findtext(f"{G}id") or item.findtext("guid") or "").strip()
            link = (item.findtext("link") or "").strip()
            if not ext_id or not link:
                continue
            jobs.append(Job(
                source=self.name, board=host, company=company, ext_id=ext_id,
                title=tidy_title(item.findtext("title") or ""), url=link,
                location=tidy_location(item.findtext(f"{G}location") or ""),
                department=(item.findtext(f"{G}job_function") or "").strip(),
                posted_at=to_date(item.findtext(f"{G}publish_date") or item.findtext("pubDate")),
                description=html_to_text(item.findtext("description"), escaped=True),
            ))
        return jobs
