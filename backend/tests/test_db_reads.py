from app.db.repository import DB
from app.domain import Job
from app.services.views import job_stats, query_jobs


def job(i, title):
    return Job(source="greenhouse", board="acme", company="Acme", ext_id=str(i), title=title,
               url=f"https://x/{i}", location="Chicago, IL", description="")


def test_reading_gives_the_same_answers_on_one_connection(tmp_path):
    db = DB(tmp_path / "t.db")
    assert db.read_engine is db.engine  # SQLite: no network, so one engine (and one database) for everything
    db.record_board("greenhouse", "acme", [job(1, "Software Engineer"), job(2, "Data Engineer")],
                    "2026-10-01T00:00:00+00:00")
    filters = dict(us_only=False, cs_related_only=False)
    with db.reading() as reader:
        stats = job_stats(reader, **filters)
        rows = query_jobs(reader, limit=10, **filters)
        count = reader.scalar("SELECT COUNT(*) FROM jobs")
    assert stats == job_stats(db, **filters) and stats["total"] == 2
    assert [r["id"] for r in rows] == [r["id"] for r in query_jobs(db, limit=10, **filters)]
    assert count == 2


def test_reads_see_writes_made_just_before(tmp_path):
    db = DB(tmp_path / "t.db")
    db.record_board("greenhouse", "acme", [job(1, "Software Engineer")], "2026-10-01T00:00:00+00:00")
    assert db.scalar("SELECT COUNT(*) FROM jobs") == 1
    db.record_board("greenhouse", "acme", [job(1, "Software Engineer"), job(2, "SRE")], "2026-10-02T00:00:00+00:00")
    assert db.scalar("SELECT COUNT(*) FROM jobs") == 2
