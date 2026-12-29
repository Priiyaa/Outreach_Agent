"""Request and response shapes. These are the API contract the React app is typed against."""
from __future__ import annotations

from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field


class Job(BaseModel):
    id: str
    company: str
    title: str
    location: str
    cs_role_evidence: str
    role_family: str
    experience: str
    sponsorship: str
    sponsorship_note: str
    status: str
    url: str
    first_seen: str  # when this tracker first saw the posting
    posted_at: Optional[str] = None  # when the company posted it, as the source reports it
    match_score: Optional[int] = None  # 0-100 fit with the profile; None = not a fit (or no profile yet)
    match_reasons: str = ""
    watched: bool = False  # a company you applied to (its board keeps being checked)
    applied_elsewhere: int = 0  # how many OTHER roles at this company you marked Applied
    yc_batch: str = ""  # e.g. "W24" for a Y Combinator company
    sector: str = ""  # "university" or "government"; "" for a company
    match_label: Optional[str] = None  # your verdict on the match: "good", "bad" or none
    also_in: str = ""  # the same role's other cities, "; "-separated (their own rows are folded into this one)


class JobStats(BaseModel):
    total: int
    new_grad: int
    sponsor_yes: int
    not_applied: int


class JobsPage(BaseModel):
    stats: JobStats
    limit: int
    offset: int
    rows: List[Job]


class JobEdit(BaseModel):
    status: Optional[str] = None
    sponsorship: Optional[str] = None
    sponsorship_note: Optional[str] = None


class BulkSponsorship(BaseModel):
    value: str


class Saved(BaseModel):
    saved: int


class Meta(BaseModel):
    experience: List[str]
    sponsorship: List[str]
    status: Dict[str, str]
    writes_locked: bool
    fetch_enabled: bool
    fetch_mode: str = "local"  # "local" (this server fetches), "github" (starts the GitHub Actions fetch) or "off"
    auth_mode: str = "single"  # "single" (one person's board) or "neon" (people sign in with Neon Auth)


class Me(BaseModel):
    signed_in: bool
    email: str = ""
    is_owner: bool = False
    auth_mode: str = "single"
    board_drafts: bool = False  # drafts can use the board's own LLM key (the owner's, when GEMINI_API_KEY is set)


class Deleted(BaseModel):
    deleted: int  # rows removed in all
    tables: Dict[str, int]  # rows removed per table


class FetchStatus(BaseModel):
    running: bool
    output: str
    error: Optional[str]
    stage: str = ""  # what the running fetch is doing now
    results_ready: bool = False  # new jobs are classified and ranked; the board can refresh before the run ends
    link: str = ""  # the run on GitHub, when the fetch runs there


ROLE_FAMILIES = ["ai", "software", "ml", "research", "data", "other"]


class Profile(BaseModel):
    """The match profile. Skills are weighted 1 (nice to have) to 3 (core); role weights are 0 to 1."""

    years_experience: int = Field(0, ge=0, le=40)
    max_years_required: int = Field(2, ge=0, le=40)
    needs_sponsorship: bool = True
    has_phd: bool = False
    has_masters: bool = False
    preferred_locations: List[str] = Field(default_factory=list, max_length=20)
    role_weights: Dict[str, float] = Field(default_factory=dict)
    skills: Dict[str, int] = Field(default_factory=dict)
    weights: Dict[str, float] = Field(default_factory=dict)  # tuned weight per score part; empty = defaults
    languages: List[str] = Field(default_factory=list, max_length=20)  # spoken languages besides English
    resume_id: Optional[int] = None  # the uploaded resume this profile was built from


class ResumeUpload(BaseModel):
    """A resume uploaded on the Profile page. Only these details are kept, never the file."""

    id: int
    filename: str
    size_bytes: int
    pages: int
    sha256: str  # tells a re-upload of the same file from a new version
    skills: int  # skills read from it
    years_experience: int
    uploaded_at: str


class ResumeSection(BaseModel):
    title: str = Field("", max_length=80)
    text: str = Field("", max_length=20000)


class ResumeSections(BaseModel):
    """The resume's text, split into its sections, as reviewed and edited by the person. Drafts use only this."""

    sections: List[ResumeSection] = Field(default_factory=list, max_length=30)


class ResumeDraft(BaseModel):
    profile: Profile  # the draft to review; profile.resume_id points at the upload
    resume: ResumeUpload
    same_file_as: Optional[ResumeUpload] = None  # an earlier upload of exactly this file, if any
    resume_text: Optional[str] = None  # only when the server doesn't keep it: the browser stores it for drafting
    resume_sections: Optional[List[ResumeSection]] = None  # the same text split into sections, to review and edit


class ProfileState(BaseModel):
    profile: Optional[Profile]
    source: str  # "board" (saved here), "file" (PROFILE_YAML or config/profile.yaml) or "none"
    known_skills: List[str]
    role_families: List[str]
    resume: Optional[ResumeUpload] = None  # the upload the saved profile was built from
    resumes: List[ResumeUpload] = []  # every upload, newest first


class ProfileSaved(BaseModel):
    scored: int
    strong: int
    ineligible: int


class FreshJob(BaseModel):
    """A new posting at a company you applied to that fits your profile and you haven't acted on yet."""

    id: str
    title: str
    url: str
    location: str
    also_in: str = ""
    posted: str  # YYYY-MM-DD, posting date (first seen when the source gives none)
    score: int


class WatchedCompany(BaseModel):
    company_key: str
    company: str
    boards: List[str]  # "source:board" the fetch checks; empty when the career site can't be read
    added_at: str
    open_matches: int  # open jobs there that fit your profile
    fresh_matches: int  # of those, posted this week and not acted on yet
    recent_matches: int = 0  # of those, posted this week in any status (new, saved, applied, skipped)
    fresh_jobs: List[FreshJob] = []  # those postings, best match first (up to 10)


class MatchLabel(BaseModel):
    label: Optional[Literal["good", "bad"]] = None  # None clears the label


class LabelCounts(BaseModel):
    good: int
    bad: int


class LLMChoice(BaseModel):
    """Someone's own LLM, for one draft. The key is used for this request only: never stored or logged."""

    provider: Literal["gemini", "openai", "anthropic", "openai_compatible"]
    api_key: str = Field(..., min_length=8, max_length=400)
    model: str = Field("", max_length=100)  # "" = the provider's default (Gemini and Anthropic)
    base_url: str = Field("", max_length=300)  # OpenAI-compatible services only; must be public https


class DraftRequest(BaseModel):
    kind: Literal["linkedin", "email"]
    llm: Optional[LLMChoice] = None  # someone's own key; None = this board's own (the owner's)
    resume_text: str = Field("", max_length=40000)  # a resume kept in the person's browser; "" = the stored one
    recipient_name: str = Field("", max_length=80)
    recipient_role: Literal["", "recruiter", "hiring_manager", "engineer", "alum"] = ""
    context: str = Field("", max_length=300)  # something to mention, e.g. "we met at the career fair"


class OutreachDraft(BaseModel):
    """A drafted LinkedIn note or email. Nothing is sent by the app."""

    id: int
    job_id: str
    kind: str
    subject: str  # "" for a LinkedIn note
    body: str
    recipient_name: str
    recipient_role: str
    context: str
    created_at: str


class DigestSettings(BaseModel):
    """Your daily email of new strong matches."""

    enabled: bool = False
    email: str = ""  # where it goes: your sign-in email (or the address you gave, on a one-person board)
    min_score: int = Field(70, ge=50, le=95)
    last_sent_at: Optional[str] = None
    sending_ready: bool = False  # this board has email sending set up


class DigestUpdate(BaseModel):
    enabled: bool
    email: str = Field("", max_length=254)  # only used where there is no sign-in to take it from
    min_score: int = Field(70, ge=50, le=95)


class DigestPreview(BaseModel):
    subject: str
    text: str
    jobs: int


class ClientEvent(BaseModel):
    """A problem the browser saw, reported so it can be counted. Fixed labels only: nothing about the person."""

    event: Literal["signin_no_token"]
    # lookup_failed: the session lookup threw (network); lookup_error: it answered with an error;
    # no_token: a session, but no sign-in token from it or from /api/auth/token
    reason: Literal["lookup_failed", "lookup_error", "no_token"]
    path: str = Field(max_length=200, pattern=r"^/api/[A-Za-z0-9_./{}-]*$")  # no query string: see client_event_path
