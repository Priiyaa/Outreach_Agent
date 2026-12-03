from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from .. import cli
from ..core.config import settings
from ..db.repository import DB, SPONSORSHIP_VALUES
from ..services.classify import EXPERIENCE_VALUES
from ..services.fetch_runner import fetch_runner
from ..services.llm import LLMUnavailable
from ..services.llm_providers import LLMChoice, make_writer
from ..services.match import SKILL_NAMES, load_active_profile, profile_from_dict, profile_to_dict, score_all
from ..services.outreach import DraftError, write_draft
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
from .deps import JobFilters, active_profile_id, get_db, get_writer, require_fetch_enabled, require_write_access

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/meta", response_model=schemas.Meta)
def meta():
    """The allowed values for every dropdown, so the frontend never hard-codes them."""
    return schemas.Meta(experience=EXPERIENCE_VALUES, sponsorship=list(SPONSORSHIP_VALUES),
                        status=STATUS_LABELS, writes_locked=bool(settings.write_token),
                        fetch_enabled=settings.allow_fetch)


@router.get("/auth/check", dependencies=[Depends(require_write_access)])
def check_access():
    """200 if the access code in the Authorization header is right (or none is needed), 401 otherwise."""
    return {"ok": True}


# ---- jobs ------------------------------------------------------------------------------------------------

@router.get("/jobs", response_model=schemas.JobsPage)
def list_jobs(filters: JobFilters = Depends(), limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
              db: DB = Depends(get_db)):
    stats = schemas.JobStats(**job_stats(db, **filters.kwargs))
    rows = query_jobs(db, limit=limit, offset=offset, sort=filters.sort, **filters.kwargs)
    return schemas.JobsPage(stats=stats, limit=limit, offset=offset, rows=rows)


@router.get("/jobs.csv")
def export_jobs(filters: JobFilters = Depends(), db: DB = Depends(get_db)):
    return Response(jobs_to_csv(query_jobs(db, sort=filters.sort, **filters.kwargs)), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=jobs_filtered.csv"})


@router.patch("/jobs", response_model=schemas.Saved, dependencies=[Depends(require_write_access)])
def edit_jobs(edits: Dict[str, schemas.JobEdit], db: DB = Depends(get_db)):
    """Body: {job_id: {status?, sponsorship?, sponsorship_note?}}. All-or-nothing: bad values reject the lot."""
    try:
        saved = apply_job_edits(db, {k: v.model_dump(exclude_none=True) for k, v in edits.items()})
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return schemas.Saved(saved=saved)


@router.put("/jobs/{job_id}/label", response_model=schemas.LabelCounts, dependencies=[Depends(require_write_access)])
def label_match(job_id: str, body: schemas.MatchLabel, db: DB = Depends(get_db),
                profile_id: str = Depends(active_profile_id)):
    """Mark a ranked job a good or bad match for you (or clear it). Labels are used by `python -m app.cli tune`."""
    if not db.query("SELECT 1 AS x FROM jobs WHERE id = :id", id=job_id):
        raise HTTPException(status_code=404, detail="No such job")
    db.set_match_label(profile_id, job_id, body.label, datetime.now(timezone.utc).isoformat())
    return schemas.LabelCounts(**db.match_label_counts(profile_id))


@router.post("/jobs/bulk-sponsorship", response_model=schemas.Saved, dependencies=[Depends(require_write_access)])
def bulk_sponsorship(body: schemas.BulkSponsorship, filters: JobFilters = Depends(), db: DB = Depends(get_db)):
    """Set Sponsors? on every job matching the filters (not just the page on screen)."""
    if body.value not in SPONSORSHIP_VALUES:
        raise HTTPException(status_code=422, detail=f"invalid sponsorship: {body.value!r}")
    return schemas.Saved(saved=db.bulk_set_sponsorship(job_ids(db, **filters.kwargs), body.value))


# ---- outreach drafts (a LinkedIn note or an email for one job; nothing is sent from here) ------------------

@router.get("/jobs/{job_id}/draft", response_model=Optional[schemas.OutreachDraft],
            dependencies=[Depends(require_write_access)])
def latest_draft(job_id: str, kind: Literal["linkedin", "email"], db: DB = Depends(get_db),
                 profile_id: str = Depends(active_profile_id)):
    """The last draft of this kind for the job, or null. Locked like writes: a draft carries details of your resume."""
    return db.latest_draft(profile_id or "me", job_id, kind)


@router.post("/jobs/{job_id}/draft", response_model=schemas.OutreachDraft, dependencies=[Depends(require_write_access)])
def make_draft(job_id: str, body: schemas.DraftRequest, db: DB = Depends(get_db), writer=Depends(get_writer)):
    """Write a new draft from your resume and the job description (one LLM request, two if the first breaks a rule)."""
    rows = db.query("SELECT id, title, company, location, description FROM jobs WHERE id = :i", i=job_id)
    if not rows:
        raise HTTPException(status_code=404, detail="No such job.")
    profile = load_active_profile(db, cli.ROOT)
    if profile is None:
        raise HTTPException(status_code=409, detail="Set up your profile first: upload your resume on the Profile page.")
    # the resume: sent by the browser that keeps it, else the one stored on the server (the owner's)
    resume_text = body.resume_text.strip() or db.resume_text(profile.resume_id)
    if not resume_text.strip():
        raise HTTPException(status_code=409, detail="Drafts are written from your resume: upload it on the Profile "
                                                    "page and save, then try again.")
    if body.llm is not None:  # their own key, for this request only
        try:
            writer = make_writer(LLMChoice(**body.llm.model_dump()))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=f"Check your AI settings: {exc}.") from None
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
    return db.save_draft(profile.id, job_id, body.kind, draft.body, draft.subject, body.recipient_name,
                         body.recipient_role, body.context, getattr(writer, "model", ""),
                         datetime.now(timezone.utc).isoformat())


# ---- profile (what "Best match" ranks against) -----------------------------------------------------------

def _profile_state(db: DB) -> schemas.ProfileState:
    saved = db.saved_profile()
    profile = profile_from_dict(saved) if saved else load_active_profile(db, cli.ROOT)
    uploads = db.resume_uploads(profile.id if profile else "me")
    in_use = next((u for u in uploads if profile and u["id"] == profile.resume_id), None)
    return schemas.ProfileState(
        profile=schemas.Profile(**profile_to_dict(profile)) if profile else None,
        source="board" if saved else "file" if profile else "none",
        known_skills=SKILL_NAMES, role_families=schemas.ROLE_FAMILIES,
        resume=in_use, resumes=uploads,
    )


@router.get("/profile", response_model=schemas.ProfileState)
def get_profile(db: DB = Depends(get_db)):
    return _profile_state(db)


def _clean_filename(name: str) -> str:
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1]
    return "".join(ch for ch in name if ch.isprintable()).strip()[:200] or "resume.pdf"


@router.post("/profile/resume", response_model=schemas.ResumeDraft, dependencies=[Depends(require_write_access)])
async def read_resume(request: Request, filename: str = Query("", max_length=500), db: DB = Depends(get_db)):
    """Body: the resume PDF (raw bytes); `filename`: its name. Returns a draft profile to review. The upload is
    recorded (name, size, pages, a fingerprint and what was read from it) but the file itself is dropped."""
    data = await request.body()
    if len(data) > MAX_RESUME_BYTES:
        raise HTTPException(status_code=413, detail="The file is larger than 5 MB.")
    try:
        text, pages = read_pdf(data)
    except ResumeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    current = load_active_profile(db, cli.ROOT)
    draft = draft_profile(text, current)
    owner = current.id if current else "me"
    digest = hashlib.sha256(data).hexdigest()
    earlier = next((u for u in db.resume_uploads(owner, limit=200) if u["sha256"] == digest), None)
    upload = db.add_resume_upload(owner, _clean_filename(filename), len(data), pages, digest, len(draft["skills"]),
                                  int(draft["years_experience"]), datetime.now(timezone.utc).isoformat(),
                                  resume_text=text if settings.resume_text_on_server else "")
    draft["resume_id"] = upload["id"]
    in_browser = not settings.resume_text_on_server
    return schemas.ResumeDraft(profile=schemas.Profile(**draft), resume=upload, same_file_as=earlier,
                               resume_text=text if in_browser else None,
                               resume_sections=resume_sections(text) if in_browser else None)


@router.get("/resumes/{upload_id}/sections", response_model=schemas.ResumeSections,
            dependencies=[Depends(require_write_access)])
def get_resume_sections(upload_id: int, db: DB = Depends(get_db)):
    """The stored resume text as sections, to review and edit. Locked: it is the person's resume."""
    if db.resume_upload(upload_id) is None:
        raise HTTPException(status_code=404, detail="No such resume upload.")
    text = db.resume_text(upload_id)
    if not text.strip():
        raise HTTPException(status_code=404, detail="This resume's text isn't kept on the server (it stays in your browser).")
    return schemas.ResumeSections(sections=resume_sections(text))


@router.put("/resumes/{upload_id}/sections", response_model=schemas.ResumeSections,
            dependencies=[Depends(require_write_access)])
def save_resume_sections(upload_id: int, body: schemas.ResumeSections, db: DB = Depends(get_db)):
    """Save the reviewed text; drafts are written from it from now on."""
    if db.resume_upload(upload_id) is None:
        raise HTTPException(status_code=404, detail="No such resume upload.")
    if not settings.resume_text_on_server:
        raise HTTPException(status_code=409, detail="Resume text isn't kept on this server; it is saved in your browser.")
    text = join_sections([s.model_dump() for s in body.sections])
    if not text.strip():
        raise HTTPException(status_code=422, detail="The resume text is empty.")
    if len(text) > 40000:
        raise HTTPException(status_code=422, detail="The resume text is too long (40,000 characters at most).")
    db.set_resume_text(upload_id, text)
    return schemas.ResumeSections(sections=resume_sections(text))


@router.put("/profile", response_model=schemas.ProfileSaved, dependencies=[Depends(require_write_access)])
def save_profile(body: schemas.Profile, db: DB = Depends(get_db)):
    """Save the profile and re-rank every job against it."""
    current = load_active_profile(db, cli.ROOT)
    data = {"id": current.id if current else "me", **body.model_dump()}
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
def list_watched(db: DB = Depends(get_db), profile_id: str = Depends(active_profile_id)):
    """Companies you applied to, with their open matching jobs and how many are new this week."""
    return watched_summary(db, profile_id)


@router.delete("/watched/{company_key}", response_model=schemas.Saved, dependencies=[Depends(require_write_access)])
def stop_watching(company_key: str, db: DB = Depends(get_db)):
    return schemas.Saved(saved=unwatch(db, company_key))


# ---- fetching --------------------------------------------------------------------------------------------

@router.post("/fetch", response_model=schemas.FetchStatus, status_code=202,
             dependencies=[Depends(require_write_access), Depends(require_fetch_enabled)])
def start_fetch():
    if not fetch_runner.start():
        raise HTTPException(status_code=409, detail="A fetch is already running")
    return fetch_status()


@router.get("/fetch", response_model=schemas.FetchStatus)
def fetch_status():
    return schemas.FetchStatus(running=fetch_runner.running, output=fetch_runner.output, error=fetch_runner.error,
                               stage=fetch_runner.stage, results_ready=fetch_runner.results_ready)
