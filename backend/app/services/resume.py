"""Turns an uploaded resume (PDF) into a draft match profile. Rule based and free; the draft is shown to the person to
correct before it is saved, so it only has to be a good first guess. The file itself is never stored.

What it reads:
  skills            every skill in the match vocabulary the resume names, weighted by how often it comes up
  years_experience  merged date ranges ("May 2024 - Present") outside the education section
  has_phd           a PhD / doctorate anywhere in the text
  has_masters       a master's degree (MS, MBA, MEng, MTech) in the education section
  location          "City, ST" in the header, added to the preferred locations
Everything else (sponsorship, role weights, max years asked) is kept from the current profile.
"""
from __future__ import annotations

import io
import re
from datetime import date

from .match import _SKILL_RE, Profile

MAX_RESUME_BYTES = 5 * 1024 * 1024


class ResumeError(ValueError):
    """The upload can't be read as a resume (not a PDF, no text layer ...)."""


def pdf_text(data: bytes) -> str:
    """The text of a PDF. Raises ResumeError for anything that isn't a readable, text-based PDF."""
    return read_pdf(data)[0]


def read_pdf(data: bytes) -> tuple[str, int]:
    """(text, page count) of a PDF. Raises ResumeError for anything that isn't a readable, text-based PDF."""
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    if len(data) > MAX_RESUME_BYTES:
        raise ResumeError("The file is larger than 5 MB.")
    if not data.startswith(b"%PDF"):
        raise ResumeError("That file isn't a PDF.")
    try:
        reader = PdfReader(io.BytesIO(data))
        pages = len(reader.pages)
        text = "\n".join(page.extract_text() or "" for page in reader.pages[:10])
    except (PdfReadError, ValueError, KeyError) as exc:
        raise ResumeError(f"Could not read the PDF: {exc}") from None
    if len(text.strip()) < 100:
        raise ResumeError("No text found in the PDF. Is it a scanned image? Export it from Word or Docs as a PDF instead.")
    return text, pages


# ---- years of experience ----------------------------------------------------------------------------------

_MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}
_MONTH = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
_POINT = rf"(?:{_MONTH}\s+)?((?:19|20)\d\d)"
_RANGE = re.compile(rf"\b{_POINT}\s*(?:-|–|—|to)\s*(?:(present|current|now)|{_POINT})", re.I)
_SECTION = re.compile(r"^\s*(education|experience|work experience|professional experience|employment|projects|skills"
                      r"|technical skills|publications.*|summary|leadership.*|certifications?)\s*:?\s*$", re.I | re.M)


def _month_index(month: str | None, year: str, default: int) -> int:
    m = _MONTHS.get((month or "")[:3].lower(), default)
    return int(year) * 12 + m - 1


def _sections(text: str) -> dict[str, str]:
    """Section name (lowercased heading) -> its text. Text before the first heading is under 'header'."""
    out, name, start = {}, "header", 0
    for m in _SECTION.finditer(text):
        out[name] = out.get(name, "") + text[start:m.start()]
        name, start = m.group(1).lower(), m.end()
    out[name] = out.get(name, "") + text[start:]
    return out


def years_of_experience(text: str, today: date | None = None) -> int:
    """Whole years covered by the date ranges outside education and projects, overlaps counted once."""
    today = today or date.today()
    now = today.year * 12 + today.month - 1
    sections = _sections(text)
    body = "\n".join(v for k, v in sections.items() if k not in ("education", "projects"))
    spans = []
    for m in _RANGE.finditer(body):
        start = _month_index(m.group(1), m.group(2), 1)
        end = now if m.group(3) else _month_index(m.group(4), m.group(5), 12)
        if start <= end <= now + 1:
            spans.append((start, min(end, now)))
    months, cur_start, cur_end = 0, None, None
    for s, e in sorted(spans):
        if cur_end is None or s > cur_end + 1:
            if cur_end is not None:
                months += cur_end - cur_start + 1
            cur_start, cur_end = s, e
        else:
            cur_end = max(cur_end, e)
    if cur_end is not None:
        months += cur_end - cur_start + 1
    return months // 12


# ---- skills, PhD, location --------------------------------------------------------------------------------

def skill_weights(text: str) -> dict[str, int]:
    """Skill -> 1 (named once), 2 (twice), 3 (three times or more), heaviest first."""
    found = {}
    for name, pattern in _SKILL_RE.items():
        n = len(pattern.findall(text))
        if n:
            found[name] = 3 if n >= 3 else 2 if n == 2 else 1
    return dict(sorted(found.items(), key=lambda kv: (-kv[1], kv[0])))


_PHD = re.compile(r"\bph\.?\s?d\b|doctor\s+of\s+philosophy", re.I)
_MASTERS = re.compile(r"\bmaster(?:'?s)?\b|\bm\.?s\.?\s+(?:in|of)\b|\bm\.s\.|\bmba\b|\bm\.?eng\b|\bm\.?tech\b", re.I)
_CITY_STATE = re.compile(r"\b([A-Z][A-Za-z.]+(?:\s[A-Z][A-Za-z.]+){0,2}),\s*([A-Z]{2})\b")


def home_location(text: str) -> list[str]:
    """['chicago', ', il'] from a 'Chicago, IL' in the first lines, else []."""
    for line in text.splitlines()[:4]:
        if m := _CITY_STATE.search(line):
            return [m.group(1).lower(), f", {m.group(2).lower()}"]
    return []


def draft_profile(text: str, current: Profile | None, today: date | None = None) -> dict:
    """A profile dict built from the resume text, keeping the current profile's preferences."""
    base = current or Profile()
    sections = _sections(text)
    education = sections.get("education", "")
    if current is not None and not current.preferred_locations:
        locations: list[str] = []  # "anywhere in the US" stays that way
    else:
        locations = list(dict.fromkeys(home_location(text) + list(base.preferred_locations)))
        if "remote" not in locations:
            locations.append("remote")
    return {
        "id": base.id,
        "years_experience": years_of_experience(text, today),
        "max_years_required": base.max_years_required,
        "needs_sponsorship": base.needs_sponsorship,
        "has_phd": bool(_PHD.search(education or text)),
        "has_masters": bool(_MASTERS.search(education or text)),
        "preferred_locations": locations,
        "role_weights": dict(base.role_weights),
        "skills": skill_weights(text),
        "languages": list(base.languages),
        "resume_id": base.resume_id,
    }


# ---- the text as sections, for the person to review and edit ---------------------------------------------------

# Headings a resume commonly uses, on a line of their own ("EXPERIENCE", "Technical Skills:", "Projects")
_HEADING = re.compile(
    r"^[ \t]*((?:work |professional |relevant |research |industry )?experience|employment(?: history)?|education"
    r"|(?:technical |personal |academic |selected |key )?projects|(?:technical |core )?skills(?: (?:&|and) \w+)?"
    r"|summary|professional summary|profile|objective|about me|publications|certifications?|licenses? (?:&|and) \w+"
    r"|awards?(?: (?:&|and) \w+)?|honors?(?: (?:&|and) \w+)?|achievements|leadership(?: (?:&|and) \w+)?"
    r"|volunteer(?:ing| experience)?|activities|extracurricular activities|interests|languages|relevant coursework"
    r"|coursework|research)[ \t]*:?[ \t]*$",
    re.I | re.M)
_BULLET = re.compile(r"^[ \t]*[•●▪■◦‣∙·\-–*][ \t]+", re.M)
MAX_SECTIONS = 30


def _tidy(text: str) -> str:
    """PDF text is ragged: bullets come in many shapes and long lines are broken where the page wrapped them.
    Normalise bullets to '• ' and rejoin a line that continues the sentence above (it starts in lower case)."""
    lines = [line.rstrip() for line in _BULLET.sub("• ", text).splitlines()]
    out: list[str] = []
    for line in lines:
        stripped = line.strip()
        if out and stripped and out[-1] and stripped[0].islower() and not out[-1].endswith((".", ":", ";")):
            out[-1] = f"{out[-1]} {stripped}"
        else:
            out.append(stripped)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


_SAVED_HEADING = re.compile(r"^## (.+)$", re.M)  # how reviewed text marks its headings (join_sections)


def _saved_sections(text: str) -> list[dict]:
    parts = _SAVED_HEADING.split(text)  # [before, title1, body1, title2, body2, ...]
    sections = [{"title": "Name and contact", "text": parts[0].strip()}] if parts[0].strip() else []
    sections += [{"title": parts[i].strip(), "text": parts[i + 1].strip()} for i in range(1, len(parts) - 1, 2)]
    return sections[:MAX_SECTIONS]


def resume_sections(text: str) -> list[dict]:
    """The resume as [{"title", "text"}] in its own order: what comes before the first heading (name, contact,
    often a summary) first, then one entry per heading as the resume words it. Text saved after review keeps the
    person's own sections exactly (its headings are marked "## ")."""
    if _SAVED_HEADING.search(text or ""):
        return _saved_sections(text)
    sections, title, start = [], "Name and contact", 0
    for m in _HEADING.finditer(text or ""):
        body = _tidy(text[start:m.start()])
        if body:
            sections.append({"title": title, "text": body})
        title, start = m.group(1).strip().title(), m.end()
    body = _tidy((text or "")[start:])
    if body:
        sections.append({"title": title, "text": body})
    return sections[:MAX_SECTIONS]


def join_sections(sections: list[dict]) -> str:
    """The text drafts are written from: each heading marked "## " on its own line, then its text. The marker lets
    resume_sections give the same sections back, including ones the person added."""
    parts = [f"## {(s.get('title') or 'Section').strip() or 'Section'}\n{(s.get('text') or '').strip()}"
             for s in sections if (s.get("text") or "").strip()]
    return "\n\n".join(parts)
