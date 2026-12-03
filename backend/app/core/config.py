"""Runtime settings, read from environment variables or backend/.env. The yaml files in config/ hold the
fetch targets and classifier tuning; this file holds only what changes between machines."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=BACKEND_DIR / ".env", extra="ignore")

    # Leave unset for the local SQLite file (db_path in config/config.yaml). In production set
    # DATABASE_URL=postgresql+psycopg2://user:pass@host/db
    database_url: Optional[str] = None
    # When set, every write (edits, bulk changes, fetch) needs `Authorization: Bearer <this>`. Reads stay open.
    # A shared access code, not real accounts: fine for a handful of people, replace with proper auth to scale.
    write_token: Optional[str] = None
    # Turn off the in-app fetch button on hosts that sleep (the scheduled GitHub Action does the fetching).
    allow_fetch: bool = True
    # Where an uploaded resume's text is kept for writing drafts. True: in the database (the board owner's resume).
    # False: not on the server at all; the upload hands the text back for the person's browser to keep and send with
    # each draft. With per-person accounts this becomes "owner yes, everyone else no".
    resume_text_on_server: bool = True
    # Where fetching is off (allow_fetch false), the board's Fetch button can start the GitHub Actions fetch instead:
    # a fine-grained token for this repository with "Actions: read and write", and the repository ("owner/name").
    github_fetch_token: Optional[str] = None
    github_repo: str = ""
    # Sign-in with Neon Auth. With the JWKS URL set, people sign in and each gets their own profile and tracking;
    # without it the board is one person's (see api/auth.py). OWNER_EMAIL is the account that owns the board's data.
    neon_auth_jwks_url: str = ""
    owner_email: str = ""
    # The daily digest email goes out over SMTP (a Gmail app password works, or any mail service's SMTP login).
    # Without SMTP_HOST it is off. BOARD_URL makes the email's links open the board.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: Optional[str] = None
    digest_from: str = ""  # the sender address; defaults to SMTP_USER
    board_url: str = ""
    # Keep a free Render server from sleeping: after this many minutes without a request, the API calls its own
    # public address. Render sets RENDER_EXTERNAL_URL itself, so this is on there and off everywhere else.
    # 0 turns it off.
    keep_awake_minutes: int = 10
    render_external_url: str = ""
    # Origins allowed to call the API from a browser (the React app). Any of these forms works in the env var:
    #   https://app.vercel.app    https://a.vercel.app,https://b.com    ["https://a.vercel.app","https://b.com"]
    # Kept as text and parsed below, because a list-typed setting only accepts JSON and fails the whole start-up.
    cors_origins: str = "http://localhost:3000"

    @property
    def cors_origin_list(self) -> list[str]:
        return parse_origins(self.cors_origins)


def parse_origins(value: str) -> list[str]:
    """Origins from a JSON list, a comma-separated list or a single URL. Quotes, spaces and a trailing / are dropped
    (a browser's Origin header never ends in /)."""
    value = (value or "").strip()
    items: list = []
    if value.startswith("["):
        try:
            items = json.loads(value)
        except ValueError:
            items = value.strip("[]").split(",")
    else:
        items = value.split(",")
    origins = [str(o).strip().strip("\"'").strip().rstrip("/") for o in items]
    return [o for o in origins if o]


settings = Settings()
