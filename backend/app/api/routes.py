from __future__ import annotations

import hashlib
import logging
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from .. import cli
from ..core.config import settings
from ..db.repository import DB, SPONSORSHIP_VALUES
from ..services.classify import EXPERIENCE_VALUES
from ..services.digest import FIRST_WINDOW as DIGEST_FIRST_WINDOW
from ..services.digest import compose, new_matches
from ..services.digest import sending_ready as digest_sending_ready
from ..services.fetch_runner import fetch_runner
from ..services.llm import LLMUnavailable
from ..services.llm_providers import LLMChoice, make_writer
from ..services.match import SKILL_NAMES, load_active_profile, profile_from_dict, profile_to_dict, score_all
from ..services.outreach import DraftError, write_draft
from ..services.remote_fetch import RemoteFetchError
from ..services.resume import MAX_RESUME_BYTES, ResumeError, draft_profile, join_sections, read_pdf, resume_sections
from ..services.views import (
    STATUS_LABELS,
    apply_job_edits,
    job_ids,
    job_stats,
    jobs_to_csv,
    query_jobs,
)
from ..services.watch import unwatch, watched_summary
from . import schemas
from .auth import Identity, auth_mode, current_identity
from .deps import (
    JobFilters,
    fetch_mode,
    get_db,
    get_remote_fetch,
    get_writer,
    require_fetch_enabled,
    require_owner,
    require_write_access,
)

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/meta", response_model=schemas.Meta)
def meta():
    """The allowed values for every dropdown, so the frontend never hard-codes them."""
    return schemas.Meta(experience=EXPERIENCE_VALUES, sponsorship=list(SPONSORSHIP_VALUES),
                        status=STATUS_LABELS, writes_locked=auth_mode() == "single" and bool(settings.write_token),
                        fetch_enabled=fetch_mode() != "off", fetch_mode=fetch_mode(), auth_mode=auth_mode())


# Reports come without a sign-in token (that is the problem being reported), so anyone could send them. Keep one
# sender from moving the counts much: a few per address per window, and a ceiling per day for the whole server.
CLIENT_EVENTS_PER_ADDRESS = 5
CLIENT_EVENTS_WINDOW_S = 600
CLIENT_EVENTS_PER_DAY = 2000
_client_event_lock = threading.Lock()
_client_event_times: Dict[str, deque] = defaultdict(deque)
_client_event_day = {"day": "", "count": 0}


def client_event_path(path: str) -> str:
    """The API path's first two parts, e.g. /api/jobs/abc123/draft -> /api/jobs: which feature, never which job."""
    return "/".join(path.split("?", 1)[0].split("/")[:3])


def _client_event_allowed(address: str, day: str) -> bool:
    now = time.monotonic()
    with _client_event_lock:
        if _client_event_day["day"] != day:
            _client_event_day.update(day=day, count=0)
            _client_event_times.clear()
        if _client_event_day["count"] >= CLIENT_EVENTS_PER_DAY:
            return False
        times = _client_event_times[address]
        while times and now - times[0] > CLIENT_EVENTS_WINDOW_S:
            times.popleft()
        if len(times) >= CLIENT_EVENTS_PER_ADDRESS:
            return False
        times.append(now)
        _client_event_day["count"] += 1
        return True


@router.post("/client-events", status_code=204)
def client_event(event: schemas.ClientEvent, request: Request, db: DB = Depends(get_db)):
    """Count a problem only the browser can see, e.g. "signed in, but a request had no sign-in token, so it was
    stopped". Holds nothing about the person. Read the counts with `python -m app.cli client-events`."""
    day = datetime.now(timezone.utc).date().isoformat()
    # behind Render's proxy the sender is the last address in X-Forwarded-For (the one the proxy added)
    forwarded = request.headers.get("x-forwarded-for", "")
    address = forwarded.split(",")[-1].strip() or (request.client.host if request.client else "")
    if not _client_event_allowed(address, day):
        return Response(status_code=204)  # dropped quietly: the browser doesn't retry
    path = client_event_path(event.path)
    log.warning("client_event=%s reason=%s path=%s", event.event, event.reason, path)
    db.count_client_event(day, event.event, event.reason, path)
    return Response(status_code=204)


@router.get("/me", response_model=schemas.Me)
def who_am_i(identity: Optional[Identity] = Depends(current_identity), writer=Depends(get_writer)):
    """Who the board thinks you are: signed in or not, whether you own the board, and whether your drafts can use the
    board's own LLM key."""
    owner = bool(identity and identity.is_owner)
    return schemas.Me(signed_in=identity is not None, email=identity.email if identity else "", is_owner=owner,
                      auth_mode=auth_mode(), board_drafts=owner and writer is not None)


def viewer(identity: Optional[Identity] = Depends(current_identity)) -> Identity:
    """Someone whose own data a page shows: signed in (with sign-in on), or the one-person board's owner."""
    if identity is None:
        raise HTTPException(status_code=401, detail="Sign in to see this.")
    return identity


@router.get("/auth/check", dependencies=[Depends(require_write_access)])
def check_access():
    """200 if the access code in the Authorization header is right (or none is needed), 401 otherwise."""
    return {"ok": True}


# ---- jobs ------------------------------------------------------------------------------------------------

@router.get("/jobs", response_model=schemas.JobsPage)
def list_jobs(filters: JobFilters = Depends(), limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
              db: DB = Depends(get_db)):
    with db.reading() as reader:  # counts and rows on one connection: one connection check, not two
        stats = schemas.JobStats(**job_stats(reader, **filters.kwargs))
        rows = query_jobs(reader, limit=limit, offset=offset, sort=filters.sort, **filters.kwargs)
    return schemas.JobsPage(stats=stats, limit=limit, offset=offset, rows=rows)


@router.get("/jobs.csv")
def export_jobs(filters: JobFilters = Depends(), db: DB = Depends(get_db)):
    return Response(jobs_to_csv(query_jobs(db, sort=filters.sort, **filters.kwargs)), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=jobs_filtered.csv"})


@router.patch("/jobs", response_model=schemas.Saved)
def edit_jobs(edits: Dict[str, schemas.JobEdit], db: DB = Depends(get_db), person: Identity = Depends(require_write_access)):
    """Body: {job_id: {status?, sponsorship?, sponsorship_note?}}: your own tracking. All-or-nothing: bad values
    reject the lot."""
    try:
        saved = apply_job_edits(db, {k: v.model_dump(exclude_none=True) for k, v in edits.items()}, person.key)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return schemas.Saved(saved=saved)


@router.put("/jobs/{job_id}/label", response_model=schemas.LabelCounts)
def label_match(job_id: str, body: schemas.MatchLabel, db: DB = Depends(get_db),
                person: Identity = Depends(require_write_access)):
    """Mark a ranked job a good or bad match for you (or clear it). Labels are used by `python -m app.cli tune`."""
    if not db.query("SELECT 1 AS x FROM jobs WHERE id = :id", id=job_id):
        raise HTTPException(status_code=404, detail="No such job")
    db.set_match_label(person.key, job_id, body.label, datetime.now(timezone.utc).isoformat())
    return schemas.LabelCounts(**db.match_label_counts(person.key))


@router.post("/jobs/bulk-sponsorship", response_model=schemas.Saved, dependencies=[Depends(require_owner)])
def bulk_sponsorship(body: schemas.BulkSponsorship, filters: JobFilters = Depends(), db: DB = Depends(get_db)):
    """Set Sponsors? for everyone on every job matching the filters (not just the page on screen). Owner only."""
    if body.value not in SPONSORSHIP_VALUES:
        raise HTTPException(status_code=422, detail=f"invalid sponsorship: {body.value!r}")
    return schemas.Saved(saved=db.bulk_set_sponsorship(job_ids(db, **filters.kwargs), body.value))


# ---- outreach drafts (a LinkedIn note or an email for one job; nothing is sent from here) ------------------

@router.get("/jobs/{job_id}/draft", response_model=Optional[schemas.OutreachDraft])
def latest_draft(job_id: str, kind: Literal["linkedin", "email"], db: DB = Depends(get_db),
                 person: Identity = Depends(require_write_access)):
    """Your last draft of this kind for the job, or null. Locked like writes: a draft carries details of your resume."""
    return db.latest_draft(person.key, job_id, kind)


@router.post("/jobs/{job_id}/draft", response_model=schemas.OutreachDraft)
def make_draft(job_id: str, body: schemas.DraftRequest, db: DB = Depends(get_db), writer=Depends(get_writer),
               person: Identity = Depends(require_write_access)):
    """Write a new draft from your resume and the job description (one LLM request, two if the first breaks a rule)."""
    rows = db.query("SELECT id, title, company, location, description FROM jobs WHERE id = :i", i=job_id)
    if not rows:
        raise HTTPException(status_code=404, detail="No such job.")
    profile = load_active_profile(db, cli.ROOT, person.key)
    if profile is None:
        raise HTTPException(status_code=409, detail="Set up your profile first: upload your resume on the Profile page.")
    # the resume: sent by the browser that keeps it, else the one stored on the server (the owner's only)
    resume_text = body.resume_text.strip() or (db.resume_text(profile.resume_id) if person.is_owner else "")
    if not resume_text.strip():
        raise HTTPException(status_code=409, detail="Drafts are written from your resume: upload it on the Profile "
                                                    "page and save, then try again.")
    board_key = writer is not None
    if not person.is_owner:
        writer = None  # the board's own key is the owner's; everyone else brings theirs
    if body.llm is not None:  # their own key, for this request only
        try:
            writer = make_writer(LLMChoice(**body.llm.model_dump()))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Check your AI settings: {exc}.") from None
    if writer is None and person.is_owner and not board_key:
        raise HTTPException(status_code=503, detail="The board's Gemini key isn't set on the server: add GEMINI_API_KEY "
                                                    "to the API's settings (Render, Environment), or use your own key "
                                                    "under AI for drafts on the Profile page.")
    if writer is None:
        raise HTTPException(status_code=503, detail="Drafting needs an LLM: add your own API key under AI for drafts "
                                                    "on the Profile page.")
    try:
        draft = write_draft(writer, body.kind, dict(rows[0]), profile, resume_text, body.recipient_name,
                            body.recipient_role, body.context)
    except LLMUnavailable as exc:
        raise HTTPException(status_code=503, detail=f"The model isn't answering right now ({exc}). Try again later.") from None
    except (DraftError, ValueError) as exc:
        raise HTTPException(status_code=502, detail=f"Couldn't write a usable draft: {exc}") from None
    return db.save_draft(person.key, job_id, body.kind, draft.body, draft.subject, body.recipient_name,
                         body.recipient_role, body.context, getattr(writer, "model", ""),
                         datetime.now(timezone.utc).isoformat())


# ---- profile (what "Best match" ranks against) -----------------------------------------------------------

def _profile_state(db: DB, person: Identity) -> schemas.ProfileState:
    saved = db.saved_profile(person.key)
    profile = load_active_profile(db, cli.ROOT, person.key)
    uploads = db.resume_uploads(person.key)
    in_use = next((u for u in uploads if profile and u["id"] == profile.resume_id), None)
    return schemas.ProfileState(
        profile=schemas.Profile(**profile_to_dict(profile)) if profile else None,
        source="board" if saved else "file" if profile else "none",
        known_skills=SKILL_NAMES, role_families=schemas.ROLE_FAMILIES,
        resume=in_use, resumes=uploads,
    )


@router.get("/profile", response_model=schemas.ProfileState)
def get_profile(db: DB = Depends(get_db), person: Identity = Depends(viewer)):
    return _profile_state(db, person)


def _clean_filename(name: str) -> str:
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(ch for ch in name if ch.isprintable()).strip()[:200] or "resume.pdf"


@router.post("/profile/resume", response_model=schemas.ResumeDraft)
async def read_resume(request: Request, filename: str = Query("", max_length=500), db: DB = Depends(get_db),
                      person: Identity = Depends(require_write_access)):
    """Body: the resume PDF (raw bytes); `filename`: its name. Returns a draft profile to review. The upload is
    recorded (name, size, pages, a fingerprint and what was read from it) but the file itself is dropped."""
    data = await request.body()
    if len(data) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 5 MB.")
    try:
        text, pages = read_pdf(data)
    except ResumeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    current = load_active_profile(db, cli.ROOT, person.key)
    draft = draft_profile(text, current)
    draft["id"] = person.key
    digest = hashlib.sha256(data).hexdigest()
    earlier = next((u for u in db.resume_uploads(person.key, limit=200) if u["sha256"] == digest), None)
    on_server = _keeps_resume_text(person)
    upload = db.add_resume_upload(person.key, _clean_filename(filename), len(data), pages, digest, len(draft["skills"]),
                                  int(draft["years_experience"]), datetime.now(timezone.utc).isoformat(),
                                  resume_text=text if on_server else "")
    draft["resume_id"] = upload["id"]
    in_browser = not on_server
    return schemas.ResumeDraft(profile=schemas.Profile(**draft), resume=upload, same_file_as=earlier,
                               resume_text=text if in_browser else None,
                               resume_sections=resume_sections(text) if in_browser else None)


def _own_upload(db: DB, upload_id: int, person: Identity) -> dict:
    upload = db.resume_upload(upload_id)
    if upload is None or upload["profile"] != person.key:  # someone else's resume looks the same as no resume
        raise HTTPException(status_code=404, detail="No such resume upload.")
    return upload


def _keeps_resume_text(person: Identity) -> bool:
    """The owner's resume text is kept on the server (RESUME_TEXT_ON_SERVER); anyone else's stays in their browser."""
    return person.is_owner and settings.resume_text_on_server


@router.get("/resumes/{upload_id}/sections", response_model=schemas.ResumeSections)
def get_resume_sections(upload_id: int, db: DB = Depends(get_db), person: Identity = Depends(require_write_access)):
    """Your stored resume text as sections, to review and edit. Locked: it is your resume."""
    _own_upload(db, upload_id, person)
    text = db.resume_text(upload_id)
    if not text.strip():
        raise HTTPException(status_code=404, detail="This resume's text isn't kept on the server (it stays in your browser).")
    return schemas.ResumeSections(sections=resume_sections(text))


@router.put("/resumes/{upload_id}/sections", response_model=schemas.ResumeSections)
def save_resume_sections(upload_id: int, body: schemas.ResumeSections, db: DB = Depends(get_db),
                         person: Identity = Depends(require_write_access)):
    """Save the reviewed text; drafts are written from it from now on."""
    _own_upload(db, upload_id, person)
    if not _keeps_resume_text(person):
        raise HTTPException(status_code=409, detail="Resume text isn't kept on this server; it is saved in your browser.")
    text = join_sections([s.model_dump() for s in body.sections])
    if not text.strip():
        raise HTTPException(status_code=422, detail="The resume text is empty.")
    if len(text) > 40000:
        raise HTTPException(status_code=422, detail="The resume text is too long (40,000 characters at most).")
    db.set_resume_text(upload_id, text)
    return schemas.ResumeSections(sections=resume_sections(text))


@router.put("/profile", response_model=schemas.ProfileSaved)
def save_profile(body: schemas.Profile, db: DB = Depends(get_db), person: Identity = Depends(require_write_access)):
    """Save your profile and re-rank every job against it."""
    data = {**body.model_dump(), "id": person.key}
    try:
        profile = profile_from_dict(data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    bad = {k for k, v in body.role_weights.items() if k not in schemas.ROLE_FAMILIES or not 0 <= v <= 1}
    bad |= {k for k, v in body.skills.items() if not 1 <= v <= 3}
    if bad:
        raise HTTPException(status_code=422, detail=f"invalid weight for: {', '.join(sorted(bad))}")
    now = datetime.now(timezone.utc)
    db.save_profile(profile.id, profile_to_dict(profile), now.isoformat())
    return schemas.ProfileSaved(**score_all(db, profile, now))


# ---- companies you applied to ----------------------------------------------------------------------------

@router.get("/watched", response_model=List[schemas.WatchedCompany])
def list_watched(db: DB = Depends(get_db), person: Identity = Depends(viewer)):
    """Companies you applied to, with their open matching jobs and how many are new this week."""
    return watched_summary(db, person.key)


@router.delete("/watched/{company_key}", response_model=schemas.Saved)
def stop_watching(company_key: str, db: DB = Depends(get_db), person: Identity = Depends(require_write_access)):
    return schemas.Saved(saved=unwatch(db, person.key, company_key))


# ---- the daily email --------------------------------------------------------------------------------------

def _digest_state(db: DB, person: Identity) -> schemas.DigestSettings:
    sub = db.digest_subscription(person.key) or {}
    return schemas.DigestSettings(enabled=bool(sub.get("enabled")), email=sub.get("email") or person.email,
                                  min_score=sub.get("min_score") or 70, last_sent_at=sub.get("last_sent_at"),
                                  sending_ready=digest_sending_ready(settings))


@router.get("/digest", response_model=schemas.DigestSettings)
def get_digest(db: DB = Depends(get_db), person: Identity = Depends(viewer)):
    return _digest_state(db, person)


@router.put("/digest", response_model=schemas.DigestSettings)
def set_digest(body: schemas.DigestUpdate, db: DB = Depends(get_db), person: Identity = Depends(require_write_access)):
    """Turn your daily email on or off. It goes to your own sign-in address; a one-person board gives one."""
    email = person.email or body.email.strip()
    if body.enabled and ("@" not in email or len(email) < 6):
        raise HTTPException(status_code=422, detail="Give the email address the daily email should go to.")
    db.set_digest_subscription(person.key, email, body.enabled, body.min_score, datetime.now(timezone.utc).isoformat())
    return _digest_state(db, person)


@router.get("/digest/preview", response_model=schemas.DigestPreview)
def preview_digest(db: DB = Depends(get_db), person: Identity = Depends(viewer)):
    """What your next email would hold right now (nothing is sent)."""
    sub = db.digest_subscription(person.key) or {}
    last = sub.get("last_sent_at")
    since = datetime.fromisoformat(last) if last else datetime.now(timezone.utc) - DIGEST_FIRST_WINDOW
    jobs = new_matches(db, person.key, since, sub.get("min_score") or 70)
    subject, text, _page = compose(jobs, settings.board_url.rstrip("/"))
    return schemas.DigestPreview(subject=subject, text=text, jobs=len(jobs))


# ---- your data -------------------------------------------------------------------------------------------

@router.delete("/me", response_model=schemas.Deleted)
def delete_my_data(db: DB = Depends(get_db), person: Identity = Depends(require_write_access)):
    """Delete everything stored for you: profile, resume records and text, drafts, tracking, labels, match scores and
    companies you applied to. Jobs themselves are shared and stay."""
    removed = db.delete_person(person.key)
    return schemas.Deleted(deleted=sum(removed.values()), tables=removed)


# ---- fetching --------------------------------------------------------------------------------------------

@router.post("/fetch", response_model=schemas.FetchStatus, status_code=202,
             dependencies=[Depends(require_owner), Depends(require_fetch_enabled)])
def start_fetch(remote=Depends(get_remote_fetch)):
    """Start a fetch: on this server, or (where this server can't) the GitHub Actions fetch."""
    if remote is not None:
        try:
            remote.start()
        except RemoteFetchError as exc:
            code = 409 if "already running" in str(exc) else 502
            raise HTTPException(status_code=code, detail=f"Couldn't start the fetch: {exc}.") from None
        return fetch_status(remote)
    if not fetch_runner.start():
        raise HTTPException(status_code=409, detail="A fetch is already running")
    return fetch_status(None)


@router.get("/fetch", response_model=schemas.FetchStatus)
def fetch_status(remote=Depends(get_remote_fetch)):
    if remote is not None:
        try:
            return schemas.FetchStatus(**remote.status())
        except RemoteFetchError as exc:
            return schemas.FetchStatus(running=False, output="", error=f"Fetch status unavailable: {exc}.")
    return schemas.FetchStatus(running=fetch_runner.running, output=fetch_runner.output, error=fetch_runner.error,
                               stage=fetch_runner.stage, results_ready=fetch_runner.results_ready)
