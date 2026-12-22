"""The same behaviour on real Postgres. Skipped unless TEST_DATABASE_URL is set; CI runs it against a service container.

    TEST_DATABASE_URL=postgresql+psycopg2://user:pass@localhost/test pytest tests/test_postgres.py
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.db.repository import DB
from app.db.transfer import copy_database
from app.domain import Job
from app.services.classify import classify_all
from app.services.llm import Verdict, run_llm_stage
from app.services.views import apply_job_edits, jobs_to_csv, query_jobs

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")

BACKEND = Path(__file__).resolve().parents[1]


def job(i, title, description="", **kw):
    return Job(source="greenhouse", board="acme", company="Acme", ext_id=str(i), title=title,
               url=f"https://x/{i}", location="Chicago, IL", description=description, **kw)


@pytest.fixture
def db(tmp_path):
    engine = create_engine(URL)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
    # build the schema the way production does: through the migrations
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], cwd=BACKEND, check=True,
                   env={**os.environ, "DATABASE_URL": URL})
    (tmp_path / "config").mkdir()
    return DB(URL), tmp_path


def seed(db, tmp_path):
    db.record_board("greenhouse", "acme", [
        job(1, "Software Engineer, New Grad"),
        job(2, "Business Operations Analyst", "Build internal APIs in Python and SQL and automate data pipelines."),
        job(3, "Operations Analyst", "Coordinate vendor schedules and budgets."),
    ], "2026-10-01T00:00:00+00:00")
    classify_all(db, {"size": {}, "claude": {}}, tmp_path)


def test_ingest_is_idempotent_and_closes_missing_postings(db):
    db, _ = db
    assert db.record_board("greenhouse", "acme", [job(1, "A"), job(2, "B")], "2026-10-01T00:00:00+00:00") == (2, 0)
    assert db.record_board("greenhouse", "acme", [job(1, "A")], "2026-10-02T00:00:00+00:00") == (0, 1)
    assert db.scalar("SELECT COUNT(*) FROM jobs WHERE closed_at IS NULL") == 1


def test_filters_edits_stats_and_export_work_on_postgres(db):
    db, tmp_path = db
    seed(db, tmp_path)
    rows = query_jobs(db, cs_related_only=True, experience=["New grad"], search="software", location="chicago")
    assert [r["title"] for r in rows] == ["Software Engineer, New Grad"]
    assert len(query_jobs(db, cs_related_only=False)) == 3
    assert apply_job_edits(db, {rows[0]["id"]: {"status": "applied", "sponsorship": "Yes"}}) == 1
    (edited,) = query_jobs(db, status=["applied"], profile="me")  # your own tracking
    assert edited["sponsorship"] == "Yes"
    assert db.stats()["open"] == 3 and db.export_rows()
    assert jobs_to_csv(query_jobs(db, cs_related_only=False)).count("\n") == 4


def test_llm_stage_and_cache_on_postgres(db):
    db, tmp_path = db
    seed(db, tmp_path)

    class Fake:
        model = "fake"
        calls = 0

        def classify(self, title, department, description):
            Fake.calls += 1
            return Verdict(False, "Not tech", "reporting")

    assert run_llm_stage(db, Fake())["asked"] == 1
    assert run_llm_stage(db, Fake())["candidates"] == 0
    assert db.scalar("SELECT COUNT(*) FROM llm_labels") == 1


def test_copy_from_sqlite_into_postgres_and_new_log_rows_still_insert(db, tmp_path):
    pg, _ = db
    local = DB(tmp_path / "local.db")
    local.record_board("greenhouse", "acme", [job(1, "A"), job(2, "B")], "2026-10-01T00:00:00+00:00")
    local.log("2026-10-01T00:00:00+00:00", "greenhouse", "acme", True, 2, None)
    assert copy_database(f"sqlite:///{tmp_path / 'local.db'}", URL)["jobs"] == 2
    pg.log("2026-10-02T00:00:00+00:00", "greenhouse", "acme", True, 2, None)  # would collide if the id counter were not reset
    assert pg.scalar("SELECT COUNT(*) FROM fetch_log") == 2


def test_each_persons_tracking_and_the_daily_email_on_postgres(db):
    from datetime import datetime, timedelta, timezone

    from app.services.digest import new_matches
    from app.services.duplicates import group_duplicates
    from app.services.storage import prune_database

    db, tmp_path = db
    seed(db, tmp_path)
    job = query_jobs(db, cs_related_only=False)[0]["id"]
    db.set_job_state("u_alex", job, status="saved")
    db.set_job_state("u_alex", job, note="ask about sponsorship")  # an update keeps the status
    db.set_job_state("me", job, status="applied")
    mine = {r["id"]: r for r in query_jobs(db, cs_related_only=False, profile="u_alex")}[job]
    assert (mine["status"], mine["sponsorship_note"]) == ("saved", "ask about sponsorship")
    assert {r["id"]: r for r in query_jobs(db, cs_related_only=False, profile="me")}[job]["status"] == "applied"
    group_duplicates(db)  # the per-person ranking subquery runs on Postgres
    prune_database(db, 7)
    assert db.query("SELECT 1 AS x FROM jobs WHERE id = :i", i=job)  # tracked by someone: kept
    db.set_digest_subscription("u_alex", "alex@example.com", True, 0, datetime.now(timezone.utc).isoformat())
    assert db.digest_subscriptions()[0]["email"] == "alex@example.com"
    new_matches(db, "u_alex", datetime.now(timezone.utc) - timedelta(days=1), 0)
    assert db.delete_person("u_alex")["user_job_state"] == 1


def test_reads_use_an_autocommit_pool_and_see_committed_writes(db):
    """Reads skip BEGIN/ROLLBACK (a network round trip each) by using their own autocommit pool."""
    db, tmp_path = db
    assert db.read_engine is not db.engine
    with db.read_engine.connect() as conn:
        assert conn.connection.dbapi_connection.autocommit is True
    with db.engine.connect() as conn:  # writes keep real transactions
        assert conn.connection.dbapi_connection.autocommit is False
    seed(db, tmp_path)
    with db.reading() as reader:  # one connection for several reads
        assert reader.scalar("SELECT COUNT(*) FROM jobs") == 3
        rows = query_jobs(reader, limit=10, us_only=False, cs_related_only=False)
    assert {r["id"] for r in rows} == {r["id"] for r in query_jobs(db, limit=10, us_only=False, cs_related_only=False)}
