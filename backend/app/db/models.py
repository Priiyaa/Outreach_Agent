"""Table definitions. Alembic reads these to build migrations; edit here, then run `alembic revision --autogenerate`."""
from typing import Optional

from sqlalchemy import Index, Integer, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class JobRow(Base):
    __tablename__ = "jobs"
    __table_args__ = (
        Index("idx_jobs_board", "source", "board"),
        Index("idx_jobs_first_seen", "first_seen"),
        Index("idx_jobs_ats_ref", "ats_ref"),
        Index("idx_jobs_company_key", "company_key"),
        Index("idx_jobs_role_key", "role_key"),
        Index("idx_jobs_dup_of", "dup_of"),
    )

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text)
    board: Mapped[str] = mapped_column(Text)
    company: Mapped[str] = mapped_column(Text)
    ext_id: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    location: Mapped[str] = mapped_column(Text, default="", server_default="")
    department: Mapped[str] = mapped_column(Text, default="", server_default="")
    remote: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    posted_at: Mapped[Optional[str]] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    notes: Mapped[str] = mapped_column(Text, default="", server_default="")
    ats_ref: Mapped[Optional[str]] = mapped_column(Text)
    experience: Mapped[str] = mapped_column(Text, default="Unclear", server_default="Unclear")
    exp_reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    is_us: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    is_internship: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    company_key: Mapped[Optional[str]] = mapped_column(Text)
    sponsorship: Mapped[str] = mapped_column(Text, default="Unknown", server_default="Unknown")
    sponsorship_source: Mapped[str] = mapped_column(Text, default="auto", server_default="auto")
    sponsorship_note: Mapped[str] = mapped_column(Text, default="", server_default="")
    # NULL = not evaluated yet. Set by the classifier so queries never have to read descriptions.
    is_cs_role: Mapped[Optional[int]] = mapped_column(Integer)
    cs_evidence: Mapped[str] = mapped_column(Text, default="", server_default="")
    role_family: Mapped[str] = mapped_column(Text, default="", server_default="")
    classified_at: Mapped[Optional[str]] = mapped_column(Text)
    first_seen: Mapped[str] = mapped_column(Text)
    last_seen: Mapped[str] = mapped_column(Text)
    closed_at: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, default="new", server_default="new")
    # The same role posted once per city (services/duplicates.py): a fingerprint, the row it is folded under
    # (NULL = shown), and on a shown row the other cities it is posted in.
    role_key: Mapped[Optional[str]] = mapped_column(Text)
    dup_of: Mapped[Optional[str]] = mapped_column(Text)
    also_in: Mapped[str] = mapped_column(Text, default="", server_default="")


class FetchLogRow(Base):
    __tablename__ = "fetch_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_ts: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(Text)
    board: Mapped[str] = mapped_column(Text)
    ok: Mapped[int] = mapped_column(Integer)
    n_jobs: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error: Mapped[Optional[str]] = mapped_column(Text)


class CompanyRow(Base):
    """One row per company (keyed by normalized name). size_source says where the size came from:
    seed | text | openings | claude | unknown | default | manual"""

    __tablename__ = "companies"

    key: Mapped[str] = mapped_column(Text, primary_key=True)
    name: Mapped[str] = mapped_column(Text)
    size: Mapped[str] = mapped_column(Text)
    employees: Mapped[Optional[int]] = mapped_column(Integer)
    size_source: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text)


class LlmLabelRow(Base):
    """Cached LLM verdicts, keyed by a hash of the posting text so identical descriptions are paid for once."""

    __tablename__ = "llm_labels"

    hash: Mapped[str] = mapped_column(Text, primary_key=True)
    model: Mapped[str] = mapped_column(Text, primary_key=True)
    is_tech: Mapped[int] = mapped_column(Integer)
    role_family: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[str] = mapped_column(Text)


class JobMatchRow(Base):
    """How well each open job fits a candidate profile (services.match). Replaced whole on every scoring run."""

    __tablename__ = "job_matches"
    __table_args__ = (Index("idx_job_matches_score", "profile", "score"),)

    profile: Mapped[str] = mapped_column(Text, primary_key=True)
    job_id: Mapped[str] = mapped_column(Text, primary_key=True)
    score: Mapped[int] = mapped_column(Integer)
    reasons: Mapped[str] = mapped_column(Text, default="", server_default="")
    scored_at: Mapped[str] = mapped_column(Text)


class ProfileRow(Base):
    """The match profile saved from the board (resume upload + edits). Wins over PROFILE_YAML and config/profile.yaml."""

    __tablename__ = "profiles"

    id: Mapped[str] = mapped_column(Text, primary_key=True)
    data: Mapped[str] = mapped_column(Text)  # JSON of services.match.Profile
    updated_at: Mapped[str] = mapped_column(Text)


class WatchedCompanyRow(Base):
    """Companies a person applied to, whose boards the fetch keeps checking (services.watch). Per person: `profile`.
    board is "" when the company's career site isn't one the app can read (only its name is kept)."""

    __tablename__ = "watched_companies"

    profile: Mapped[str] = mapped_column(Text, primary_key=True)
    company_key: Mapped[str] = mapped_column(Text, primary_key=True)
    source: Mapped[str] = mapped_column(Text, primary_key=True, default="", server_default="")
    board: Mapped[str] = mapped_column(Text, primary_key=True, default="", server_default="")
    name: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text, default="applied", server_default="applied")
    added_at: Mapped[str] = mapped_column(Text)


class UserJobStateRow(Base):
    """One person's tracking of one job: status (new/saved/applied/skipped), their own answer to "Sponsors?"
    (NULL = the job's label), and their note. No row = untouched ("new")."""

    __tablename__ = "user_job_state"
    __table_args__ = (Index("idx_user_job_state_job", "job_id"), Index("idx_user_job_state_status", "profile", "status"))

    profile: Mapped[str] = mapped_column(Text, primary_key=True)
    job_id: Mapped[str] = mapped_column(Text, primary_key=True)
    status: Mapped[str] = mapped_column(Text, default="new", server_default="new")
    sponsorship: Mapped[Optional[str]] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    updated_at: Mapped[str] = mapped_column(Text)


class CompanyTagRow(Base):
    """Labels on a company, e.g. tag "yc" with detail "W24" (filled from config/companies.yc.yaml on every fetch)."""

    __tablename__ = "company_tags"

    company_key: Mapped[str] = mapped_column(Text, primary_key=True)
    tag: Mapped[str] = mapped_column(Text, primary_key=True)
    detail: Mapped[str] = mapped_column(Text, default="", server_default="")


class MatchLabelRow(Base):
    """Your verdict on a ranked job ("good" or "bad"), used to check and tune the match weights (services.tune)."""

    __tablename__ = "match_labels"

    profile: Mapped[str] = mapped_column(Text, primary_key=True)
    job_id: Mapped[str] = mapped_column(Text, primary_key=True)
    label: Mapped[str] = mapped_column(Text)
    created_at: Mapped[str] = mapped_column(Text)


class ResumeUploadRow(Base):
    """A resume uploaded on the Profile page: what file it was and what was read from it. The file itself is never
    stored; sha256 tells two uploads of the same file apart from a new version. `text` is the extracted text, read
    only on the server to write outreach drafts (services/outreach.py); no API response includes it."""

    __tablename__ = "resume_uploads"
    __table_args__ = (Index("idx_resume_uploads_profile", "profile", "uploaded_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile: Mapped[str] = mapped_column(Text)
    filename: Mapped[str] = mapped_column(Text, default="", server_default="")
    size_bytes: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    pages: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    sha256: Mapped[str] = mapped_column(Text, default="", server_default="")
    skills: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    years_experience: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    uploaded_at: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, default="", server_default="")  # for drafting only; never sent to a browser


class OutreachDraftRow(Base):
    """A LinkedIn note or email drafted for a job from the resume and the job description (services/outreach.py).
    Nothing is sent from the app: you copy it or open it in Gmail and send it yourself."""

    __tablename__ = "outreach_drafts"
    __table_args__ = (Index("idx_outreach_drafts_job", "profile", "job_id", "kind", "created_at"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile: Mapped[str] = mapped_column(Text)
    job_id: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    recipient_name: Mapped[str] = mapped_column(Text, default="", server_default="")
    recipient_role: Mapped[str] = mapped_column(Text, default="", server_default="")
    context: Mapped[str] = mapped_column(Text, default="", server_default="")
    subject: Mapped[str] = mapped_column(Text, default="", server_default="")
    body: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[str] = mapped_column(Text)


class DigestSubscriptionRow(Base):
    """A person who asked for the daily email of new strong matches (services/digest.py). Off = enabled 0."""

    __tablename__ = "digest_subscriptions"

    profile: Mapped[str] = mapped_column(Text, primary_key=True)
    email: Mapped[str] = mapped_column(Text)
    enabled: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    min_score: Mapped[int] = mapped_column(Integer, default=70, server_default="70")
    last_sent_at: Mapped[Optional[str]] = mapped_column(Text)
    updated_at: Mapped[str] = mapped_column(Text)


class ClientEventRow(Base):
    """How often the board hit a problem it can only see in the browser, counted per day. Holds no person: no
    token, email, user id or query string, only the event, a fixed reason and the API path's first two parts."""

    __tablename__ = "client_events"

    day: Mapped[str] = mapped_column(Text, primary_key=True)  # YYYY-MM-DD, UTC
    event: Mapped[str] = mapped_column(Text, primary_key=True)
    reason: Mapped[str] = mapped_column(Text, primary_key=True)
    path: Mapped[str] = mapped_column(Text, primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
