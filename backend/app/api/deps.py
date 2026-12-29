from functools import lru_cache
from typing import List, Literal, Optional

from fastapi import Depends, Header, HTTPException, Query

from .. import cli
from ..core.config import settings
from ..db.repository import DB
from ..db.session import open_db
from .auth import Identity, current_identity, require_person

PUBLIC_DAYS = 7  # what someone who isn't signed in sees: jobs posted in the last week


@lru_cache(maxsize=1)
def get_db() -> DB:
    """One engine (and connection pool) for the whole process."""
    return open_db(cli.load_yaml("config.yaml")["db_path"], cli.ROOT)


def active_profile_id(identity: Optional[Identity] = Depends(current_identity)) -> str:
    """Whose scores and tracking the request shows: the caller's profile, or "" when signed out (the public board)."""
    return identity.key if identity else ""


class JobFilters:
    """Query-string filters for the jobs list; names match the arguments of services.views.query_jobs."""

    def __init__(
        self,
        experience: Optional[List[str]] = Query(None),
        sponsorship: Optional[List[str]] = Query(None),
        status: Optional[List[str]] = Query(None),
        cs_only: bool = True,
        us_only: bool = True,
        internships: bool = False,
        closed: bool = False,
        search: str = "",
        location: str = "",
        since_days: int = Query(0, ge=0),
        sort: Literal["newest", "match"] = "newest",
        min_score: int = Query(0, ge=0, le=100),
        watched: bool = False,
        yc: bool = False,
        # "company" (the Jobs tab), "public" (the Universities & government tab), "university" or "government"
        sector: Literal["", "company", "public", "university", "government"] = "",
        company: str = Query("", max_length=200),  # one company (its key), e.g. from the Applied companies page
        profile_id: str = Depends(active_profile_id),
    ) -> None:
        if not profile_id:  # signed out: the public board, newest US tech jobs from the last week
            sort, status, min_score, watched = "newest", None, 0, False
            since_days = since_days or PUBLIC_DAYS
        self.sort = sort
        self.kwargs = dict(
            experience=experience, sponsorship=sponsorship, status=status,
            cs_related_only=cs_only, us_only=us_only, include_internships=internships,
            include_closed=closed, search=search, location=location, since_days=since_days or None,
            profile=profile_id, matches_only=sort == "match", min_score=min_score,
            watched_only=watched, yc_only=yc, sector=sector, company_key=company,
        )


def require_write_access(authorization: Optional[str] = Header(None),
                         identity: Optional[Identity] = Depends(current_identity)) -> Identity:
    """The person making a change: signed in (with sign-in on), or holding the access code (one-person board)."""
    return require_person(authorization, identity)


def require_owner(person: Identity = Depends(require_write_access)) -> Identity:
    """Things only the board's owner can do: start a fetch, set sponsorship for everyone, draft with the board's key."""
    if not person.is_owner:
        raise HTTPException(status_code=403, detail="Only the board's owner can do this.")
    return person


def fetch_mode() -> str:
    """How the board's Fetch button fetches: on this server, by starting the GitHub Actions fetch, or not at all."""
    if settings.allow_fetch:
        return "local"
    return "github" if settings.github_fetch_token and settings.github_repo else "off"


_remote = None


def get_remote_fetch():
    """The GitHub Actions fetch starter (one per process, so its short status cache is shared), or None."""
    global _remote
    if fetch_mode() != "github":
        return None
    from ..services.remote_fetch import RemoteFetch

    if _remote is None or _remote.repo != settings.github_repo:
        _remote = RemoteFetch(settings.github_fetch_token, settings.github_repo)
    return _remote


def require_fetch_enabled() -> None:
    if fetch_mode() == "off":
        raise HTTPException(status_code=403, detail="Fetching is done by the scheduled job on this deployment.")


def get_writer():
    """The LLM that writes outreach drafts (the configured provider, with GEMINI_API_KEY from the environment or
    backend/.env), or None when none is set up. A dependency so tests can swap in a fake."""
    from ..services.llm import get_classifier, load_env_key

    load_env_key(cli.ROOT, "GEMINI_API_KEY")
    cfg = cli.load_yaml("config.yaml")
    return get_classifier({**cfg, "llm": {**cfg.get("llm", {}), "requests_per_minute": 0}})
