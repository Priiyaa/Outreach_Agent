from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, RowMapping

from ..domain import DIRECT_SOURCES, Job
from .models import Base

# `status`, sponsorship and the derived columns are deliberately absent from the UPDATE list: a re-fetch
# must never overwrite what you set by hand. A job that reappears is re-opened. classified_at is cleared
# only when the title, location, description or notes changed, so the job gets re-classified.
UPSERT = """
INSERT INTO jobs (id, source, board, company, ext_id, title, url, location, department,
                  remote, posted_at, description, notes, ats_ref, first_seen, last_seen)
VALUES (:id, :source, :board, :company, :ext_id, :title, :url, :location, :department,
        :remote, :posted_at, :description, :notes, :ats_ref, :ts, :ts)
ON CONFLICT(id) DO UPDATE SET
    classified_at = CASE
        WHEN jobs.title != excluded.title OR jobs.location != excluded.location
          OR (excluded.description != '' AND jobs.description != excluded.description) OR jobs.notes != excluded.notes
        THEN NULL ELSE jobs.classified_at END,
    role_key = CASE
        WHEN jobs.title != excluded.title OR jobs.location != excluded.location
          OR (excluded.description != '' AND jobs.description != excluded.description)
        THEN NULL ELSE jobs.role_key END,
    company     = excluded.company,
    title       = excluded.title,
    url         = excluded.url,
    location    = excluded.location,
    department  = excluded.department,
    remote      = excluded.remote,
    posted_at   = COALESCE(excluded.posted_at, jobs.posted_at),
    description = CASE WHEN excluded.description = '' THEN jobs.description ELSE excluded.description END,
    notes       = excluded.notes,
    ats_ref     = COALESCE(excluded.ats_ref, jobs.ats_ref),
    last_seen   = excluded.last_seen,
    closed_at   = NULL
"""

_DIRECT = ", ".join(f"'{s}'" for s in DIRECT_SOURCES)

# The board shows only jobs from employers' own careers pages (DIRECT_SOURCES): they carry the full description, so
# experience and sponsorship can be read, and a job leaves the board when the employer takes it down. Curated lists
# (simplify, jobright) are fetched only to discover which companies are hiring and where their boards are (see
# `cli discover` and `cli find-boards`); their rows are stored but not shown. One exception: a list job someone has
# saved or applied to stays, so no one loses a job they are tracking.
# A posting folded under another posting of the same role (dup_of, see services/duplicates.py) is hidden too.
HIDDEN_DUPLICATE = (
    f"((source NOT IN ({_DIRECT}) AND id NOT IN "
    "(SELECT job_id FROM user_job_state WHERE status IN ('saved', 'applied')))"
    " OR dup_of IS NOT NULL)"
)

EXPORT_COLUMNS = [
    "first_seen", "posted_at", "company", "title", "location", "remote", "department",
    "experience", "sponsorship", "source", "notes", "url", "status", "description_chars",
]

SPONSORSHIP_VALUES = ("Yes", "No", "Unknown")
STATUS_VALUES = ("new", "saved", "applied", "skipped")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class _Reader:
    """Reads on one open connection (see DB.reading)."""

    def __init__(self, conn) -> None:
        self._conn = conn

    def query(self, sql: str, **params) -> list[RowMapping]:
        return list(self._conn.execute(text(sql), params).mappings())

    def scalar(self, sql: str, **params):
        return self._conn.execute(text(sql), params).scalar()


class DB:
    """All database access. Takes a SQLite file path or a SQLAlchemy URL, so the same code runs locally on
    SQLite and in production on Postgres. Raw SQL goes through `query`/`scalar` with named :params."""

    def __init__(self, path_or_url: str | Path) -> None:
        url = str(path_or_url)
        if "://" not in url:
            url = f"sqlite:///{url}"
        if url.startswith("sqlite:///") and url != "sqlite:///:memory:":
            Path(url[len("sqlite:///"):]).parent.mkdir(parents=True, exist_ok=True)
        self.engine: Engine = create_engine(
            url, connect_args={"check_same_thread": False} if url.startswith("sqlite") else {}, pool_pre_ping=True
        )
        # Reads get their own pool whose connections are in autocommit from the start: no BEGIN before a read and
        # no ROLLBACK after it, which on Postgres are a network round trip each. (Switching a pooled connection
        # into autocommit per checkout costs round trips of its own, hence a separate pool.) SQLite has no
        # network cost, and a second engine on an in-memory database would be a different database.
        self.read_engine: Engine = self.engine
        if self.engine.dialect.name == "postgresql":
            self.read_engine = create_engine(url, pool_pre_ping=True, isolation_level="AUTOCOMMIT")
        if self.engine.dialect.name == "sqlite":
            Base.metadata.create_all(self.engine)  # local convenience; Postgres schema comes from Alembic

    # ---- plumbing -------------------------------------------------------------------------------

    # A read is one statement, so it needs no transaction around it (see read_engine). Writes go through `execute`.
    def _read_conn(self):
        return self.read_engine.connect()

    def query(self, sql: str, **params) -> list[RowMapping]:
        with self._read_conn() as conn:
            return list(conn.execute(text(sql), params).mappings())

    def scalar(self, sql: str, **params):
        with self._read_conn() as conn:
            return conn.execute(text(sql), params).scalar()

    @contextmanager
    def reading(self):
        """Several reads on one pooled connection, e.g. a page's counts and its rows: the connection check
        (pool_pre_ping) is paid once instead of once per query. Yields an object with `query` and `scalar`."""
        with self._read_conn() as conn:
            yield _Reader(conn)

    def execute(self, sql: str, params: dict | list[dict] | None = None) -> int:
        """Run one write (or the same write for a list of param dicts) in its own transaction."""
        with self.engine.begin() as conn:
            return conn.execute(text(sql), params or {}).rowcount

    # ---- fetching -------------------------------------------------------------------------------

    def record_board(self, source: str, board: str, jobs: list[Job], run_ts: str,
                     seen: list[Job] | None = None) -> tuple[int, int]:
        """Upsert one board's (or list's) jobs. Returns (new, closed). Safe to call repeatedly.
        `seen`: everything the board listed, when `jobs` is only the part worth storing (services.storage). Stored
        jobs it still lists stay open, even when they are no longer updated (a tracked job past the age limit);
        stored jobs it no longer lists are closed. Defaults to `jobs`."""
        seen = jobs if seen is None else seen
        unique = {j.id: j for j in jobs}
        with self.engine.begin() as conn:
            existing = {
                r["id"]
                for r in conn.execute(
                    text("SELECT id FROM jobs WHERE source = :source AND board = :board"),
                    {"source": source, "board": board},
                ).mappings()
            }
            new = sum(1 for job_id in unique if job_id not in existing)
            if unique:
                conn.execute(
                    text(UPSERT),
                    [
                        {
                            "id": j.id, "source": j.source, "board": j.board, "company": j.company,
                            "ext_id": j.ext_id, "title": j.title, "url": j.url, "location": j.location,
                            "department": j.department, "remote": int(j.remote),
                            "posted_at": j.posted_at, "description": j.description,
                            "notes": j.notes, "ats_ref": j.ats_ref, "ts": run_ts,
                        }
                        for j in unique.values()
                    ],
                )
            still_listed = [{"id": j.id, "ts": run_ts} for j in seen if j.id in existing and j.id not in unique]
            if still_listed:
                conn.execute(text("UPDATE jobs SET last_seen = :ts WHERE id = :id"), still_listed)
            closed = 0
            # Anything we didn't see this run has been taken down. An empty response is treated
            # as suspicious (could be a transient glitch) and never closes the whole board.
            if seen:
                closed = conn.execute(
                    text(
                        "UPDATE jobs SET closed_at = :ts WHERE source = :source AND board = :board "
                        "AND closed_at IS NULL AND last_seen < :ts"
                    ),
                    {"ts": run_ts, "source": source, "board": board},
                ).rowcount
        return new, closed

    def set_match_label(self, profile: str, job_id: str, label: str | None, ts: str) -> None:
        """Record "good" / "bad" for a ranked job, or clear it with None."""
        self.execute("DELETE FROM match_labels WHERE profile = :p AND job_id = :j", {"p": profile, "j": job_id})
        if label:
            self.execute("INSERT INTO match_labels (profile, job_id, label, created_at) VALUES (:p, :j, :l, :ts)",
                         {"p": profile, "j": job_id, "l": label, "ts": ts})

    def match_label_counts(self, profile: str) -> dict[str, int]:
        rows = self.query("SELECT label, COUNT(*) AS n FROM match_labels WHERE profile = :p GROUP BY label", p=profile)
        counts = {"good": 0, "bad": 0}
        counts.update({r["label"]: int(r["n"]) for r in rows})
        return counts

    def delete_where(self, condition: str, **params) -> int:
        """Delete the jobs matching a WHERE condition on `jobs`, with their match scores. Returns jobs deleted."""
        with self.engine.begin() as conn:
            conn.execute(text(f"DELETE FROM job_matches WHERE job_id IN (SELECT id FROM jobs WHERE {condition})"),
                         params)
            return conn.execute(text(f"DELETE FROM jobs WHERE {condition}"), params).rowcount

    def delete_jobs(self, ids: list[str], batch: int = 2000) -> int:
        """Delete jobs and their match scores. Returns how many jobs were deleted."""
        for i in range(0, len(ids), batch):
            chunk = ids[i:i + batch]
            names = ", ".join(f":id{n}" for n in range(len(chunk)))  # one statement per batch, not one per row
            params = {f"id{n}": x for n, x in enumerate(chunk)}
            self.execute(f"DELETE FROM job_matches WHERE job_id IN ({names})", params)
            self.execute(f"DELETE FROM jobs WHERE id IN ({names})", params)
        return len(ids)

    def log(self, run_ts: str, source: str, board: str, ok: bool, n_jobs: int, error: str | None) -> None:
        self.execute(
            "INSERT INTO fetch_log (run_ts, source, board, ok, n_jobs, error) "
            "VALUES (:run_ts, :source, :board, :ok, :n_jobs, :error)",
            {"run_ts": run_ts, "source": source, "board": board, "ok": int(ok), "n_jobs": n_jobs, "error": error},
        )

    # ---- classification -------------------------------------------------------------------------

    def rows_to_classify(self, force: bool = False) -> list[RowMapping]:
        where = "" if force else "WHERE classified_at IS NULL OR is_cs_role IS NULL"
        return self.query(
            f"SELECT id, source, company, title, department, location, description, notes FROM jobs {where}"
        )

    def save_classification(self, updates: list[dict], ts: str | None = None) -> None:
        """Write derived fields. Sponsorship is only replaced when it wasn't set by hand."""
        if not updates:
            return
        ts = ts or _now()
        self.execute(
            "UPDATE jobs SET experience = :experience, exp_reason = :exp_reason, is_us = :is_us, "
            "is_internship = :is_internship, company_key = :company_key, "
            "is_cs_role = :is_cs_role, cs_evidence = :cs_evidence, "
            "sponsorship = CASE WHEN sponsorship_source = 'manual' THEN sponsorship ELSE :sponsorship END, "
            "classified_at = :ts WHERE id = :id",
            [{**u, "ts": ts} for u in updates],
        )

    def llm_candidates(self) -> list[RowMapping]:
        """Jobs the rules were unsure about (see services.llm.needs_llm, which makes the final cut)."""
        return self.query(
            "SELECT id, title, department, description, is_cs_role, cs_evidence FROM jobs "
            "WHERE closed_at IS NULL AND description != '' AND is_cs_role IS NOT NULL "
            "AND is_us = 1 AND is_internship = 0 AND experience != 'Experienced' "  # only jobs a new grad would see
            "AND (is_cs_role = 0 OR cs_evidence LIKE 'description:%')"
        )

    def llm_labels(self, model: str) -> dict[str, dict]:
        return {r["hash"]: dict(r) for r in self.query("SELECT * FROM llm_labels WHERE model = :m", m=model)}

    def save_llm_labels(self, labels: list[dict]) -> None:
        if labels:
            self.execute(
                "INSERT INTO llm_labels (hash, model, is_tech, role_family, reason, created_at) "
                "VALUES (:hash, :model, :is_tech, :role_family, :reason, :created_at) "
                "ON CONFLICT(hash, model) DO NOTHING",
                labels,
            )

    def apply_llm_labels(self, updates: list[dict]) -> None:
        if updates:
            self.execute(
                "UPDATE jobs SET is_cs_role = :is_cs_role, role_family = :role_family, cs_evidence = :cs_evidence "
                "WHERE id = :id",
                updates,
            )

    def match_candidates(self) -> list[RowMapping]:
        """Open US tech jobs (not internships) with what services.match needs to score them."""
        return self.query(
            "SELECT id, company_key, title, description, experience, exp_reason, sponsorship, location, posted_at, first_seen "
            f"FROM jobs WHERE closed_at IS NULL AND is_us = 1 AND is_cs_role = 1 AND is_internship = 0 AND NOT {HIDDEN_DUPLICATE}"
        )

    def no_sponsorship_companies(self, min_jobs: int = 10, share: float = 0.8) -> set[str]:
        """Companies whose open postings that have a description mostly say they won't sponsor (e.g. ITAR-bound
        employers). Used to judge their postings that came without a description."""
        rows = self.query(
            "SELECT company_key, COUNT(*) AS n, SUM(CASE WHEN sponsorship = 'No' THEN 1 ELSE 0 END) AS no "
            "FROM jobs WHERE closed_at IS NULL AND description != '' AND company_key IS NOT NULL "
            "GROUP BY company_key HAVING COUNT(*) >= :min_jobs", min_jobs=min_jobs,
        )
        return {r["company_key"] for r in rows if r["no"] / r["n"] >= share}

    def save_matches(self, profile: str, rows: list[dict], ts: str) -> None:
        """Replace every stored score for `profile` with `rows` ({job_id, score, reasons})."""
        self.execute("DELETE FROM job_matches WHERE profile = :p", {"p": profile})
        if rows:
            self.execute(
                "INSERT INTO job_matches (profile, job_id, score, reasons, scored_at) "
                "VALUES (:profile, :job_id, :score, :reasons, :ts)",
                [{**r, "profile": profile, "ts": ts} for r in rows],
            )

    def saved_profile(self, profile_id: str = "me") -> dict | None:
        """A person's profile saved from the board, as a dict, or None."""
        rows = self.query("SELECT data FROM profiles WHERE id = :p", p=profile_id)
        return json.loads(rows[0]["data"]) if rows else None

    def saved_profiles(self) -> list[dict]:
        """Every saved profile (one per person), for re-ranking jobs after a fetch."""
        return [json.loads(r["data"]) for r in self.query("SELECT data FROM profiles ORDER BY id")]

    def save_profile(self, profile_id: str, data: dict, ts: str) -> None:
        """Store (or replace) this person's profile."""
        self.execute("DELETE FROM profiles WHERE id = :id", {"id": profile_id})
        self.execute("INSERT INTO profiles (id, data, updated_at) VALUES (:id, :data, :ts)",
                     {"id": profile_id, "data": json.dumps(data), "ts": ts})

    # Every column but `text`: the resume's words are read only for drafting (resume_text), never listed.
    _UPLOAD_COLUMNS = "id, profile, filename, size_bytes, pages, sha256, skills, years_experience, uploaded_at"

    def add_resume_upload(self, profile: str, filename: str, size_bytes: int, pages: int, sha256: str, skills: int,
                          years_experience: int, ts: str, resume_text: str = "") -> dict:
        """Record an uploaded resume (its text, not the file). Returns the stored row, without the text."""
        with self.engine.begin() as conn:
            row = conn.execute(text(
                "INSERT INTO resume_uploads (profile, filename, size_bytes, pages, sha256, skills, years_experience, "
                "uploaded_at, text) VALUES (:p, :f, :s, :pg, :h, :sk, :y, :ts, :t) RETURNING id"),
                {"p": profile, "f": filename, "s": size_bytes, "pg": pages, "h": sha256, "sk": skills,
                 "y": years_experience, "ts": ts, "t": resume_text}).scalar_one()
        return self.resume_upload(int(row))

    def resume_upload(self, upload_id: int) -> dict | None:
        rows = self.query(f"SELECT {self._UPLOAD_COLUMNS} FROM resume_uploads WHERE id = :i", i=upload_id)
        return dict(rows[0]) if rows else None

    def resume_uploads(self, profile: str, limit: int = 20) -> list[dict]:
        """Uploaded resumes, newest first (without their text)."""
        return [dict(r) for r in self.query(
            f"SELECT {self._UPLOAD_COLUMNS} FROM resume_uploads WHERE profile = :p "
            "ORDER BY uploaded_at DESC, id DESC LIMIT :n", p=profile, n=int(limit))]

    def resume_text(self, upload_id: int | None) -> str:
        """The text of an uploaded resume, for writing drafts on the server. '' when unknown or not kept."""
        if upload_id is None:
            return ""
        return self.scalar("SELECT text FROM resume_uploads WHERE id = :i", i=int(upload_id)) or ""

    def set_resume_text(self, upload_id: int, resume_text: str) -> int:
        """Replace an upload's text with the version the person reviewed and edited."""
        return self.execute("UPDATE resume_uploads SET text = :t WHERE id = :i", {"t": resume_text, "i": int(upload_id)})

    def save_draft(self, profile: str, job_id: str, kind: str, body: str, subject: str, recipient_name: str,
                   recipient_role: str, context: str, model: str, ts: str) -> dict:
        with self.engine.begin() as conn:
            row = conn.execute(text(
                "INSERT INTO outreach_drafts (profile, job_id, kind, recipient_name, recipient_role, context, subject, "
                "body, model, created_at) VALUES (:p, :j, :k, :rn, :rr, :c, :s, :b, :m, :ts) RETURNING id"),
                {"p": profile, "j": job_id, "k": kind, "rn": recipient_name, "rr": recipient_role, "c": context,
                 "s": subject, "b": body, "m": model, "ts": ts}).scalar_one()
        return dict(self.query("SELECT * FROM outreach_drafts WHERE id = :i", i=int(row))[0])

    def latest_draft(self, profile: str, job_id: str, kind: str) -> dict | None:
        rows = self.query("SELECT * FROM outreach_drafts WHERE profile = :p AND job_id = :j AND kind = :k "
                          "ORDER BY created_at DESC, id DESC LIMIT 1", p=profile, j=job_id, k=kind)
        return dict(rows[0]) if rows else None

    def set_job_state(self, profile: str, job_id: str, status: str | None = None, sponsorship: str | None = None,
                      note: str | None = None, ts: str | None = None) -> None:
        """One person's tracking of a job: only the fields given change. Others' tracking is untouched."""
        values = {"status": status, "sponsorship": sponsorship, "note": note}
        given = {k: v for k, v in values.items() if v is not None}
        if not given:
            return
        updates = ", ".join(f"{k} = excluded.{k}" for k in given) + ", updated_at = excluded.updated_at"
        self.execute(
            "INSERT INTO user_job_state (profile, job_id, status, sponsorship, note, updated_at) "
            "VALUES (:profile, :job_id, :status, :sponsorship, :note, :ts) "
            f"ON CONFLICT (profile, job_id) DO UPDATE SET {updates}",
            {"profile": profile, "job_id": job_id, "status": status or "new", "sponsorship": sponsorship,
             "note": note or "", "ts": ts or _now()})

    def digest_subscription(self, profile: str) -> dict | None:
        rows = self.query("SELECT * FROM digest_subscriptions WHERE profile = :p", p=profile)
        return dict(rows[0]) if rows else None

    def set_digest_subscription(self, profile: str, email: str, enabled: bool, min_score: int, ts: str) -> None:
        self.execute(
            "INSERT INTO digest_subscriptions (profile, email, enabled, min_score, last_sent_at, updated_at) "
            "VALUES (:p, :e, :on, :s, NULL, :ts) ON CONFLICT (profile) DO UPDATE SET email = excluded.email, "
            "enabled = excluded.enabled, min_score = excluded.min_score, updated_at = excluded.updated_at",
            {"p": profile, "e": email, "on": int(enabled), "s": int(min_score), "ts": ts})

    def digest_subscriptions(self) -> list[dict]:
        return [dict(r) for r in self.query("SELECT * FROM digest_subscriptions WHERE enabled = 1 ORDER BY profile")]

    def mark_digest_sent(self, profile: str, ts: str) -> None:
        self.execute("UPDATE digest_subscriptions SET last_sent_at = :ts WHERE profile = :p", {"p": profile, "ts": ts})

    def count_client_event(self, day: str, event: str, reason: str, path: str) -> None:
        self.execute(
            "INSERT INTO client_events (day, event, reason, path, count) VALUES (:d, :e, :r, :p, 1) "
            "ON CONFLICT (day, event, reason, path) DO UPDATE SET count = client_events.count + 1",
            {"d": day, "e": event, "r": reason, "p": path})

    def client_event_counts(self, since_day: str) -> list[dict]:
        return [dict(r) for r in self.query(
            "SELECT day, event, reason, path, count FROM client_events WHERE day >= :d "
            "ORDER BY day DESC, count DESC, event, reason, path", d=since_day)]

    # Tables holding one person's data, and the column naming them. Jobs and company tags are shared.
    PERSONAL_TABLES = (("user_job_state", "profile"), ("job_matches", "profile"), ("match_labels", "profile"),
                       ("watched_companies", "profile"), ("outreach_drafts", "profile"), ("resume_uploads", "profile"),
                       ("digest_subscriptions", "profile"), ("profiles", "id"))

    def delete_person(self, profile: str) -> dict[str, int]:
        """Delete everything stored for one person: profile, resume records, drafts, tracking, labels, scores and
        companies they applied to. Returns rows deleted per table."""
        with self.engine.begin() as conn:
            return {table: conn.execute(text(f"DELETE FROM {table} WHERE {column} = :p"), {"p": profile}).rowcount
                    for table, column in self.PERSONAL_TABLES}

    def bulk_set_sponsorship(self, job_ids: list[str], value: str) -> int:
        if job_ids:
            self.execute(
                "UPDATE jobs SET sponsorship = :value, sponsorship_source = 'manual' WHERE id = :id",
                [{"value": value, "id": job_id} for job_id in job_ids],
            )
        return len(job_ids)

    # ---- reading --------------------------------------------------------------------------------

    def export_rows(
        self,
        since_days: int | None = None,
        locations: list[str] | None = None,
        include_closed: bool = False,
        now: datetime | None = None,
    ) -> list[dict]:
        sql = (
            "SELECT first_seen, posted_at, company, title, location, remote, department, experience, "
            "sponsorship, source, notes, url, LENGTH(description) AS description_chars, "
            "COALESCE((SELECT s.status FROM user_job_state s WHERE s.job_id = jobs.id AND s.profile = 'me'), 'new') "
            "AS status "
            "FROM jobs "
            f"WHERE NOT {HIDDEN_DUPLICATE}"
        )
        params: dict = {}
        if not include_closed:
            sql += " AND closed_at IS NULL"
        if since_days is not None:
            sql += " AND first_seen >= :cutoff"
            params["cutoff"] = ((now or datetime.now(timezone.utc)) - timedelta(days=since_days)).isoformat()
        if locations:
            sql += " AND (" + " OR ".join(f"LOWER(location) LIKE :loc{i}" for i, _ in enumerate(locations)) + ")"
            params.update({f"loc{i}": f"%{loc.lower()}%" for i, loc in enumerate(locations)})
        sql += " ORDER BY first_seen DESC, company, title"
        return [dict(r) for r in self.query(sql, **params)]

    def stats(self, now: datetime | None = None) -> dict:
        now = now or datetime.now(timezone.utc)
        shown = f"closed_at IS NULL AND NOT {HIDDEN_DUPLICATE}"
        last_run = self.scalar("SELECT MAX(run_ts) FROM fetch_log")
        return {
            "open": self.scalar(f"SELECT COUNT(*) FROM jobs WHERE {shown}"),
            "closed": self.scalar("SELECT COUNT(*) FROM jobs WHERE closed_at IS NOT NULL"),
            "new_24h": self.scalar(
                f"SELECT COUNT(*) FROM jobs WHERE {shown} AND first_seen >= :cutoff",
                cutoff=(now - timedelta(hours=24)).isoformat(),
            ),
            "by_source": {
                r["source"]: r["n"]
                for r in self.query(f"SELECT source, COUNT(*) AS n FROM jobs WHERE {shown} GROUP BY source")
            },
            "top_companies": [
                (r["company"], r["n"])
                for r in self.query(
                    f"SELECT company, COUNT(*) AS n FROM jobs WHERE {shown} "
                    "GROUP BY company ORDER BY n DESC LIMIT 10"
                )
            ],
            "last_run": last_run,
            "last_run_failures": [
                (r["source"], r["board"], r["error"])
                for r in self.query(
                    "SELECT source, board, error FROM fetch_log WHERE run_ts = :ts AND ok = 0", ts=last_run
                )
            ]
            if last_run
            else [],
        }
