"""Derived job fields: experience level, US location, internship flag, sponsorship and the tech-role label.
Everything here is rule based and free. (Company sizing was removed on 2026-11-16; see legacy/company_size.py.)
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import yaml

from .duplicates import group_duplicates
from .roles import classify_cs_role

EXP_NEW, EXP_EXPERIENCED, EXP_UNCLEAR = "New grad", "Experienced", "Unclear"
EXPERIENCE_VALUES = [EXP_NEW, EXP_EXPERIENCED, EXP_UNCLEAR]


SPONSOR_YES, SPONSOR_NO, SPONSOR_UNKNOWN = "Yes", "No", "Unknown"

LIST_SOURCES = ("simplify", "jobright")  # curated new-grad lists

# ---- experience level ---------------------------------------------------------------------------------

_SENIOR_TITLE = re.compile(
    r"\b(senior|sr|staff(?!\s+(?:accountant|auditor|nurse|assistant|attorney|analyst))|principal"
    r"|lead(?!\s+gen)|director|head\s+of|vp|vice\s+president|architect|distinguished)\b",
    re.I,
)
# Level numbers in titles: "Software Engineer III", "Full-stack Engineer 5", "SWE IV (Platform)", "Engineer, Level 3",
# or a Roman numeral ending any title ("Systems Administrator III"). Which level is senior depends on the company
# (config/levels.yaml): level 3 and up by default, so "Engineer II" / "Engineer 2" stay early career.
_LEVEL_NUMBER = re.compile(
    r"\s(III|IV|VI|V|II|I)\s*$"
    r"|\b(?:engineer|developer|scientist|programmer|analyst|sde|swe|mts)\s*,?\s*(?:level\s*)?(VI|IV|V|III|II|I|[1-9])\b"
    r"(?![.\-/]?\d)",
    re.I)
_ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5, "VI": 6}
DEFAULT_SENIOR_FROM = 3
LEVELS_FILE = Path(__file__).resolve().parents[2] / "config" / "levels.yaml"


def title_level(title: str) -> int | None:
    """The level number a title states (Roman or Arabic), or None."""
    m = _LEVEL_NUMBER.search(title or "")
    if not m:
        return None
    value = (m.group(1) or m.group(2)).upper()
    return _ROMAN.get(value) or int(value)


@lru_cache(maxsize=1)
def _levels() -> tuple[int, dict]:
    try:
        data = yaml.safe_load(LEVELS_FILE.read_text(encoding="utf-8")) or {}
    except FileNotFoundError:
        data = {}
    companies = {str(k).strip().lower(): int(v) for k, v in (data.get("companies") or {}).items()}
    return int(data.get("default_senior_from", DEFAULT_SENIOR_FROM)), companies


def senior_from(company_key: str | None) -> int:
    """The first level that counts as senior at this company."""
    default, companies = _levels()
    return companies.get((company_key or "").strip().lower(), default)


def is_senior_level(title: str, company_key: str | None = None) -> bool:
    """True when the title's level number is senior at this company ("Engineer 5" anywhere; "Software Engineer 3"
    everywhere except where levels.yaml says otherwise, such as MongoDB)."""
    level = title_level(title)
    return level is not None and level >= senior_from(company_key)


_NEW_TITLE = re.compile(
    r"\b(new\s*grad(?:uate)?s?|entry[\s-]*level|junior|jr|graduate|early\s+career|associate"
    r"|apprentice|trainee|rotational|(?:university|campus)\s+(?:grad|hire))\b",
    re.I,
)
_NEW_DESC = re.compile(
    r"\b(new\s+grad(?:uate)?s?|recent\s+graduates?|entry[\s-]level|early[\s-]career|class\s+of\s+20\d\d"
    r"|no\s+(?:prior\s+)?experience\s+(?:is\s+)?(?:required|necessary))\b",
    re.I,
)
_YEARS = re.compile(r"(\d{1,2})\s*\+?\s*(?:(?:-|–|—|to)\s*(\d{1,2})\s*\+?\s*)?(?:years?|yrs?)\b", re.I)
_OPTIONAL = re.compile(r"prefer|nice to have|bonus|a plus|ideally|desired|optional", re.I)
_COMPANY_VOICE = re.compile(r"\b(?:our\s+(?:team|company|firm|organization|group|business|people|history)|we\s+have"
                            r"|we['’]ve|founded|for\s+over|for\s+more\s+than)\b", re.I)
_ASKS_YOU = re.compile(r"\b(?:you|your|candidates?|applicants?|minimum|required|requirements?|must|qualifications?"
                       r"|looking\s+for|seeking|hiring)\b",
                       re.I)
_OF_SCHOOL = re.compile(r"\s*(?:of\s+)?(?:education|college|school|schooling|university|degree)", re.I)
# only when a number follows: "including 2+ years with GenAI" narrows; "(including internships) or 2+ years and a
# Master's" (Abbott) does not, and cutting there lost the master's path
# a line offering another path keeps all its numbers: "7 years OR Advanced degree with 5 years" (T-Mobile)
_ALTERNATIVE = re.compile(r"\bor\s+(?:an?\s+)?(?:\w+\s+){0,2}?(?:degree|master|ms\b|phd|doctorate|bachelor|advanced|\d)", re.I)
_NARROWING = re.compile(r"\b(?:including|incl\.?|of\s+which|with)\s+(?:at\s+least\s+|a\s+minimum\s+of\s+)?\d", re.I)


# "Bachelor's degree and 7 years of related experience, master's degree and 4 years, or PhD and 1 year": one path per
# degree. Levels: 1 bachelor's, 2 master's, 3 PhD.
_DEGREE = re.compile(
    r"(?P<phd>\bph\.?\s?d\b|\bdoctora(?:te|l)\b)|(?P<master>\bmaster|\bm\.?s\.?(?=\s|,|$)|\bmba\b|\bm\.?eng\b)"
    r"|(?P<bachelor>\bbachelor|\bb\.?s\.?(?=\s|,|$)|\bb\.?a\.?(?=\s|,|$)|\bundergraduate\b|\bb\.?eng\b)",
    re.I,
)
_LEVEL = {"bachelor": 1, "master": 2, "phd": 3}


def degree_years(description: str) -> dict[int, int]:
    """{degree level: years} for requirements that set years by degree; {} when there is no such ladder.
    A degree counts when the years follow it in the same clause ("master's degree and 4 years")."""
    found: dict[int, int] = {}
    for line in (description or "").splitlines():
        if "experience" not in line.lower() or _OPTIONAL.search(line):
            continue
        degrees = list(_DEGREE.finditer(line))
        for i, m in enumerate(degrees):
            level = _LEVEL[m.lastgroup]
            end = degrees[i + 1].start() if i + 1 < len(degrees) else len(line)
            years = _YEARS.search(line, m.end(), min(end, m.end() + 80))
            if years and int(years.group(1)) <= 20:
                found[level] = min(found.get(level, 99), int(years.group(1)))
    return found if len(found) >= 2 else {}


def years_required(description: str, degree_level: int = 1) -> int | None:
    """Years of experience the posting asks of someone with this degree (1 bachelor's, 2 master's, 3 PhD).
    A posting with a path per degree asks the lowest years of the paths the degree qualifies for (a master's holder
    can take the bachelor's or master's path, not the PhD one). Otherwise: the lowest 'N years of experience' in the
    description, required lines before preferred ones."""
    ladder = degree_years(description)
    if ladder:
        open_paths = [years for level, years in ladder.items() if level <= degree_level]
        return min(open_paths) if open_paths else ladder[min(ladder)]
    required: list[int] = []
    preferred: list[int] = []
    for sentence in re.split(r"[\n.;•]+", description or ""):
        if "experience" not in sentence.lower():
            continue  # so benefits ("401(k) match after 1 year of service") never count
        voice, first = _COMPANY_VOICE.search(sentence), _YEARS.search(sentence)
        if voice and first and voice.start() < first.start() and not _ASKS_YOU.search(sentence):
            continue  # "Our team, with more than 15 years of experience, ..." describes the company, not the ask
        # "5+ years of software engineering, including 2+ years with GenAI": the part after "including" narrows the
        # main ask, it doesn't lower it. Alternatives ("5 years with a bachelor's or 3 with a master's") are kept.
        head = _NARROWING.split(sentence, 1)[0]
        if _YEARS.search(head) and not _ALTERNATIVE.search(sentence):
            sentence = head
        for match in _YEARS.finditer(sentence):
            low = int(match.group(1))
            if _OF_SCHOOL.match(sentence, match.end()):
                continue  # "experience may substitute for 1 year of education" is not an ask
            if low <= 20:
                (preferred if _OPTIONAL.search(sentence) else required).append(low)
    pool = required or preferred
    return min(pool) if pool else None


def classify_experience(title: str, description: str, source: str, company_key: str | None = None) -> tuple[str, str]:
    """New grad = 0-3 years, Experienced = 3+ years. Returns (label, short reason)."""
    title = title or ""
    if match := _SENIOR_TITLE.search(title):
        return EXP_EXPERIENCED, f"title: {match.group(0)}"
    level = title_level(title)
    if level is not None and level >= senior_from(company_key):
        return EXP_EXPERIENCED, f"title level {level}, senior at this company"
    if match := _NEW_TITLE.search(title):
        return EXP_NEW, f"title: {match.group(0)}"
    if level is not None and level <= 2:
        return EXP_NEW, f"title level {level}"
    if source in LIST_SOURCES:
        return EXP_NEW, "from a new-grad job list"
    years = years_required(description)
    if years is not None:
        label = EXP_EXPERIENCED if years >= 3 else EXP_NEW
        return label, f"description: {years}+ years"
    if _NEW_DESC.search(description or ""):
        return EXP_NEW, "description mentions new grad / entry level"
    return EXP_UNCLEAR, ""


_INTERNSHIP = re.compile(r"\b(?:intern(?:ship)?s?|co-?op|apprentice(?:ship)?)\b", re.I)


def is_internship(title: str) -> bool:
    return bool(_INTERNSHIP.search(title or ""))


# ---- US location --------------------------------------------------------------------------------------

_STATE_ABBR = re.compile(
    r"(?<![A-Za-z])(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH"
    r"|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)(?![A-Za-z])"
)
_STATE_NAMES = re.compile(
    r"\b(?:alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|hawaii"
    r"|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota"
    r"|mississippi|missouri|montana|nebraska|nevada|new\s+hampshire|new\s+jersey|new\s+mexico|new\s+york"
    r"|north\s+carolina|north\s+dakota|ohio|oklahoma|oregon|pennsylvania|rhode\s+island|south\s+carolina"
    r"|south\s+dakota|tennessee|texas|utah|vermont|virginia|washington|west\s+virginia|wisconsin|wyoming"
    r"|district\s+of\s+columbia)\b",
    re.I,
)
_US_WORDS = re.compile(
    r"(?<![A-Za-z])(?:united\s+states|usa|u\.s\.a?|us|america|bay\s+area|nyc|sf|silicon\s+valley)(?![A-Za-z])", re.I
)
_FOREIGN_COUNTRY = re.compile(
    r"\b(?:canada|united\s+kingdom|uk|england|scotland|wales|ireland|germany|france|india|singapore|australia"
    r"|japan|israel|brazil|mexico|netherlands|poland|spain|italy|sweden|china|hong\s+kong|taiwan|korea"
    r"|ukraine|portugal|switzerland|denmark|norway|finland|uae|united\s+arab\s+emirates|argentina|colombia"
    r"|philippines|vietnam|romania|czech(?:ia)?|belgium|austria|turkey|south\s+africa|nigeria|kenya|egypt"
    r"|new\s+zealand|indonesia|malaysia|thailand|chile|serbia|bulgaria|hungary|lithuania|estonia|latvia"
    r"|greece|pakistan|bangladesh|ontario|british\s+columbia|quebec|alberta|emea|apac|latam|europe|asia"
    r"|international|costa\s+rica|iceland|croatia|kuwait|saudi\s+arabia|ksa|qatar|middle\s+east|armenia|uruguay|peru"
    r"|slovakia|slovak\s+republic|slovenia|luxembourg|cyprus|malta|bosnia|albania|north\s+macedonia|moldova"
    r"|belarus|kazakhstan|morocco|tunisia|ghana|sri\s+lanka|nepal|lebanon|bahrain|oman|ecuador|venezuela"
    r"|guatemala|panama|dominican\s+republic|united\s+kingdon)\b",
    re.I,
)
_FOREIGN_CITY = re.compile(
    r"\b(?:london|toronto|vancouver|montreal|ottawa|calgary|dublin|berlin|munich|paris|amsterdam|bangalore"
    r"|bengaluru|hyderabad|mumbai|pune|delhi|gurgaon|gurugram|chennai|noida|tokyo|sydney|melbourne|tel\s+aviv"
    r"|sao\s+paulo|mexico\s+city|warsaw|madrid|barcelona|zurich|stockholm|copenhagen|seoul|shanghai|beijing"
    r"|dubai|lisbon|krakow|bucharest|prague|vienna|brussels|milan|rome|oslo|helsinki|manila|jakarta|stuttgart"
    r"|cape\s+town|manchester|budapest|pisa|trento|yerevan|montevideo|ho\s+chi\s+minh|reykjav\w*|taipei|athens|porto"
    r"|s[aã]o\s+paulo|zagreb|mississauga|riyadh|edinburgh|cambridge,\s*uk|tallinn|vilnius|belgrade|sofia|cairo|lagos"
    r"|nairobi|bogot[aá]|buenos\s+aires|santiago|lima|medell[ií]n|guadalajara|monterrey)\b",
    re.I,
)


# ISO 3166 three-letter codes as some ATSs print them: "Maidenhead (GBR)", "Toronto, CAN". Upper case only, so "can" and
# "ind" in ordinary words never match.
_FOREIGN_ISO3 = re.compile(
    r"(?:\(|,\s*|\b)(?:GBR|CAN|IND|DEU|FRA|NLD|IRL|ISR|AUS|NZL|JPN|CHN|SGP|MEX|BRA|ARG|COL|CHL|POL|ESP|PRT|ITA|CHE|AUT"
    r"|SWE|NOR|DNK|FIN|BEL|CZE|ROU|HUN|GRC|TUR|ARE|SAU|KOR|TWN|HKG|PHL|IDN|MYS|THA|VNM|ZAF|NGA|KEN|EGY|UKR|SRB|BGR"
    r"|HRV|EST|LTU|LVA|CRI|URY|PER)(?:\)|\b)"
)


def is_us_location(location: str) -> bool:
    """True unless the location clearly looks non-US. Blank and plain 'Remote' count as US (kept)."""
    loc = (location or "").strip()
    if not loc:
        return True
    if _FOREIGN_ISO3.search(loc) and not (_STATE_NAMES.search(loc) or _US_WORDS.search(loc)):
        return False
    if _STATE_NAMES.search(loc) or _US_WORDS.search(loc):
        return True
    if _FOREIGN_COUNTRY.search(loc):
        return False
    abbreviations = set(_STATE_ABBR.findall(loc))
    if abbreviations:
        # 'Bangalore, IN' is India's code, not Indiana
        return not (abbreviations == {"IN"} and _FOREIGN_CITY.search(loc))
    return not _FOREIGN_CITY.search(loc)


# ---- sponsorship --------------------------------------------------------------------------------------

_SPONSOR_NO = re.compile(
    r"(?:will|would|can|could|do|does|is|are)\s*(?:not|n't)\s+(?:be\s+able\s+to\s+)?(?:provide\s+|offer\s+|support\s+)?"
    r"(?:visa\s+|immigration\s+|employment\s+)?sponsor"
    r"|(?:unable|not\s+able|not\s+in\s+a\s+position|not\s+eligible)\s+to\s+(?:provide\s+|offer\s+)?"
    r"(?:visa\s+|immigration\s+)?sponsor"
    r"|\bno\s+(?:visa\s+|immigration\s+|h-?1b\s+)?sponsorship"
    # up to two words before "sponsorship": "without the need for employer visa sponsorship" (Invenergy), "without
    # employment-based immigration sponsorship" (Duke Energy), "without Amentum visa sponsorship"
    r"|without\s+(?:the\s+)?(?:need\s+for\s+)?(?:current\s+or\s+future\s+)?(?:[\w-]+,?\s+){0,2}sponsorship"
    r"(?!\s+for\s+an?\s+export)"  # Cloudflare: "... without sponsorship for an export license" is not about visas
    r"|(?:not\s+(?:offer|provide|available)|unavailable)[^.]{0,30}sponsorship"
    r"|sponsorship\s+(?:is\s+)?(?:not\s+(?:available|offered|provided)|unavailable)"
    r"|u\.?s\.?\s+citizen(?:s|ship)?\s+(?:only|required)|must\s+be\s+a\s+u\.?s\.?\s+citizen"
    r"|citizenship\s+is\s+required|\bu\.?s\.?\s+persons?\b|security\s+clearance"
    # export-control (ITAR) and citizens-only wording, e.g. SpaceX: "must be a (i) U.S. citizen or national, (ii) ..."
    r"|\bitar\b|restricted\s+to\s+(?:u\.?s\.?\s+)?citizens|citizens?\s+or\s+(?:lawful\s+)?permanent\s+residents?"
    r"|currently\s+a\s+u\.?s\.?\s+citizen|\b(?:q|ts/sci|top\s+secret|secret)\s+clearance"
    # Accenture and many others: "work authorization that does not now or in the future require sponsorship of a visa".
    # Needs the "not": the plain question "Will you now or in the future require sponsorship?" says nothing either way.
    # Campbell's: "who do not, now or in the future, require employer sponsorship"; TD: "must not require current or
    # future TD sponsorship" (one free word is allowed before "sponsorship" for the company's name)
    r"|(?:not|n't),?\s+(?:now\s+or\s+in\s+the\s+future|currently\s+or\s+in\s+the\s+future|now\s+or\s+later)?,?\s*"
    r"require\s+(?:the\s+|any\s+)?(?:current\s+or\s+future\s+)?"
    r"(?:employer\s+|company\s+|visa\s+|immigration\s+|employment\s+|\w+\s+)?sponsorship"
    # Fiserv: "You must currently possess valid and unrestricted U.S. work authorization ... any candidate requiring
    # sponsorship, now or in the future, will not be considered."
    r"|unrestricted\s+(?:u\.?s\.?\s+)?work\s+authori[sz]ation"
    r"|(?:requir|need)\w*\s+(?:visa\s+|immigration\s+|employer\s+)?sponsorship[^.]{0,60}"
    r"(?:will\s+not|won't|cannot)\s+be\s+considered"
    # Intel / MFS / CareBridge / Dimensional: "not eligible for (Intel immigration | (visa) | current or future VISA) sponsorship"
    r"|(?:not|n't)\s+eligible\s+for\s+[^.]{0,40}?sponsorship"
    # CarMax / Netsmart / Walmart: "Sponsorship (support) will not be considered | offered | available"
    r"|sponsorship\s+(?:support\s+)?(?:will\s+not|won't|cannot)\s+be\s+(?:considered|offered|provided|available|supported)"
    r"|not\s+a\s+position\s+for\s+which\s+[^.]{0,30}sponsorship"  # AspenTech
    r"|(?:not|n't)\s+offer\s+employment\s+to\s+holders\s+of"  # Sentry: "... holders of F-1, J-1, and H-1 Visas"
    r"|(?:not|n't)\s+participate\s+in\s+[^.]{0,30}sponsorship"  # State of Florida
    # Morgan Stanley: "must not require, now or in the future, sponsorship for employment visa status"
    r"|(?:not|n't)\s+require,\s+now\s+or\s+in\s+the\s+future,\s+sponsorship"
    r"|not\s+open\s+(?:to|for)\s+[^.]{0,20}sponsorship"  # Daimler Truck: "not open for Visa sponsorship"
    r"|not\s+a\s+visa[\s-]sponsored"  # Duke Energy: "This is not a Visa Sponsored Position"
    r"|without\s+(?:the\s+)?need\s+for\s+[^.]{0,30}sponsored\s+visa"  # GAF: "without need for employer sponsored visa"
    r"|(?:not|n't)\s+anticipate\s+providing\s+[^.]{0,20}sponsorship"  # MUFG
    r"|(?:not|n't)\s+qualify\s+for\s+[^.]{0,20}sponsor"  # Nationwide: "does not qualify for employer sponsored work authorization"
    r"|(?:not|n't)\s+currently\s+(?:support|offer|provide)\s+[^.]{0,20}sponsorship"  # "does not currently support H-1B Visa Sponsorship"
    r"|without\s+(?:now\s+or\s+in\s+the\s+future\s+)?requiring\s+(?:current\s+or\s+future\s+)?(?:visa\s+|immigration\s+|employer\s+)?"
    r"sponsorship",
    re.I,
)
_SPONSOR_YES = re.compile(
    r"\bwe\s+(?:will\s+|can\s+|do\s+)?sponsor\b"
    r"|(?:will|can|may)\s+(?:be\s+able\s+to\s+)?(?:provide\s+|offer\s+)?(?:visa\s+|immigration\s+|h-?1b\s+)?sponsor"
    r"|visa\s+sponsorship\s+(?:is\s+|may\s+be\s+)?(?:available|offered|provided|supported)"
    r"|(?:offer|provide|support)s?\s+(?:visa\s+|immigration\s+)?sponsorship"
    r"|(?:open|willing)\s+to\s+sponsor"
    r"|sponsorship\s+(?:is\s+)?(?:available|offered|provided)"
    r"|h-?1b\s+(?:visa\s+)?(?:sponsorship\s+)?(?:is\s+)?(?:available|supported|offered)"
    r"|consider\s+sponsoring"  # Capital One: "will consider sponsoring a new qualified applicant"
    r"|visa\s+sponsorship\s+and\s+[^.]{0,30}?\s(?:is|are)\s+available"  # Clera: "... and relocation support are available"
    r"|support\s+for\s+(?:relocation\s+and\s+)?visas?\b",  # HUD: "We provide support for relocation and visas"
    re.I,
)
_NOTE_SPONSORSHIP = re.compile(r"Sponsorship:\s*([^;]+)")


def detect_sponsorship(description: str, notes: str = "") -> str | None:
    """'Yes' / 'No' when the job says so, else None (left as Unknown for you to fill in)."""
    if match := _NOTE_SPONSORSHIP.search(notes or ""):  # Simplify's own field
        value = match.group(1).lower()
        if "not" in value or "citizen" in value:
            return SPONSOR_NO
        if "offers" in value or value.strip() == "yes":
            return SPONSOR_YES
    text = description or ""
    if _SPONSOR_NO.search(text):  # 'no' wins over 'yes' when a posting says both
        return SPONSOR_NO
    if _SPONSOR_YES.search(text):
        return SPONSOR_YES
    return None


# ---- company key --------------------------------------------------------------------------------------

_NAME_SUFFIXES = {"inc", "llc", "ltd", "corp", "corporation", "co", "company", "plc", "lp", "llp", "gmbh", "ag", "sa", "and"}


def company_key(name: str) -> str:
    """Normalized company name used to match the same company across sources."""
    text = re.sub(r"[^a-z0-9 ]+", " ", (name or "").lower().replace("&", " and "))
    tokens = text.split()
    while len(tokens) > 1 and tokens[-1] in _NAME_SUFFIXES:
        tokens.pop()
    return " ".join(tokens)


def classify_all(db, cfg: dict, root: str | Path, force: bool = False) -> dict:
    """Fill the derived columns for jobs not classified yet (all of them with force=True)."""
    updates = []
    for row in db.rows_to_classify(force):
        key = company_key(row["company"])
        experience, reason = classify_experience(row["title"], row["description"], row["source"], key)
        is_cs, cs_evidence = classify_cs_role(row["title"], row["department"], row["description"])
        updates.append(
            {
                "id": row["id"],
                "experience": experience,
                "exp_reason": reason,
                "is_us": int(is_us_location(row["location"])),
                "is_internship": int(is_internship(row["title"])),
                "company_key": key,
                "is_cs_role": int(is_cs),
                "cs_evidence": cs_evidence,
                "sponsorship": detect_sponsorship(row["description"], row["notes"]) or SPONSOR_UNKNOWN,
            }
        )
    db.save_classification(updates, datetime.now(timezone.utc).isoformat())
    groups = group_duplicates(db)  # after company keys are set: they are part of each fingerprint
    return {"jobs": len(updates), "duplicate_roles": groups["roles"], "duplicates_hidden": groups["hidden"]}
