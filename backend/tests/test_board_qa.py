"""Fixes from a QA pass on the public board: titles, the US filter, newest-first order, aggregator copies."""
from app.db.repository import DB
from app.domain import Job, clean_title
from app.services.classify import classify_all, is_us_location
from app.services.duplicates import group_duplicates
from app.services.views import apply_job_edits, query_jobs

JD = ("You will build backend services in Python and SQL on AWS, own features end to end and ship with a small team. "
      "We do not sponsor visas for this role. Requirements: 0-2 years of experience with APIs, testing and Kubernetes.")


def test_titles_are_cleaned_on_the_way_in():
    assert clean_title("Aerospace Tools &amp; Software Engineer") == "Aerospace Tools & Software Engineer"
    assert clean_title("R&amp;amp;D Engineer") == "R&D Engineer"
    assert clean_title("Check out this job at Deloitte, Palantir AI and Data Science Engineer") == \
        "Palantir AI and Data Science Engineer"
    assert clean_title("  Software   Engineer ") == "Software Engineer"
    job = Job(source="jobright", board="l", company="AT&amp;T", ext_id="1", title="QA &amp; Test Engineer", url="u")
    assert (job.company, job.title) == ("AT&T", "QA & Test Engineer")


def test_three_letter_country_codes_are_not_us():
    assert not is_us_location("Maidenhead (GBR)")
    assert not is_us_location("Toronto, CAN")
    assert is_us_location("Indianapolis, IN") and is_us_location("Cancun Way, Austin, TX")
    assert is_us_location("London (GBR); New York, NY")  # also posted in the US


def _job(i, title, posted, source="greenhouse", company="Acme", description=JD):
    return Job(source=source, board="acme" if source == "greenhouse" else "list", company=company, ext_id=str(i),
               title=title, url=f"https://x/{source}/{i}", location="Austin, TX", posted_at=posted,
               description=description if source == "greenhouse" else "")


def test_only_jobs_from_employers_own_pages_are_shown(tmp_path):
    db = DB(tmp_path / "t.db")
    db.record_board("greenhouse", "acme", [_job(1, "Backend Engineer", "2026-12-28")], "2026-12-28T00:00:00")
    db.record_board("jobright", "list", [_job(2, "Frontend Engineer", "2026-12-27", source="jobright"),
                                         _job(3, "Data Engineer", "2026-12-27", source="jobright")], "2026-12-28T00:00:00")
    classify_all(db, {}, tmp_path)
    assert [r["source"] for r in query_jobs(db, cs_related_only=False)] == ["greenhouse"]
    # a list job someone already applied to stays, so no one loses a job they are tracking
    listed = next(r for r in db.query("SELECT id FROM jobs WHERE title = 'Data Engineer'"))
    apply_job_edits(db, {listed["id"]: {"status": "applied"}})
    assert sorted(r["source"] for r in query_jobs(db, cs_related_only=False)) == ["greenhouse", "jobright"]


def test_newest_first_means_the_day_it_was_posted_not_the_fetch(tmp_path):
    db = DB(tmp_path / "t.db")
    # one fetch finds all three: same first_seen, so only posted_at can order them
    db.record_board("greenhouse", "acme", [_job(1, "Software Engineer", "2026-12-20", company="Aardvark"),
                                           _job(2, "Data Engineer", "2026-12-28", company="Zebra"),
                                           _job(3, "ML Engineer", "2026-12-24", company="Middle")], "2026-12-28T00:00:00")
    classify_all(db, {}, tmp_path)
    rows = query_jobs(db, sort="newest", cs_related_only=False)
    assert [r["posted_at"] for r in rows] == ["2026-12-28", "2026-12-24", "2026-12-20"]
    assert all(r["role_family"] for r in rows)  # a category, never blank


def test_an_aggregator_copy_folds_under_the_companys_own_posting(tmp_path):
    db = DB(tmp_path / "t.db")
    db.record_board("greenhouse", "acme", [_job(1, "Backend Engineer (Payments)", "2026-12-28")], "2026-12-28T00:00:00")
    db.record_board("jobright", "list", [_job(2, "Backend Engineer (Payments)", "2026-12-27", source="jobright"),
                                         _job(3, "Frontend Engineer", "2026-12-27", source="jobright")],
                    "2026-12-28T00:00:00")
    classify_all(db, {}, tmp_path)
    rows = query_jobs(db, cs_related_only=False)
    assert sorted((r["title"], r["source"]) for r in rows) == [("Backend Engineer (Payments)", "greenhouse")]
    backend = next(r for r in rows if r["title"].startswith("Backend"))
    assert backend["sponsorship"] == "No"  # the company's own posting decides, not the list's "Unknown"
    assert group_duplicates(db)["changed"] == 0  # a second pass rewrites nothing


def test_postings_that_cannot_be_told_apart_show_as_one_row(tmp_path):
    """A board lists several requisitions with the same title and no description: one row, the cities listed on it."""
    db = DB(tmp_path / "t.db")
    reqs = [_job(i, "Software Developer 1", "2026-12-28", company="General Atomics", description="")
            for i in range(1, 5)]
    reqs[1].location = reqs[3].location = "United States"
    reqs.append(_job(9, "Software Developer 2", "2026-12-28", company="General Atomics", description=""))
    db.record_board("greenhouse", "acme", reqs, "2026-12-28T00:00:00")
    classify_all(db, {}, tmp_path)
    rows = query_jobs(db, cs_related_only=False)
    assert sorted(r["title"] for r in rows) == ["Software Developer 1", "Software Developer 2"]
    dev1 = next(r for r in rows if r["title"] == "Software Developer 1")
    assert dev1["location"] == "Austin, TX" and dev1["also_in"] == "United States"
    assert group_duplicates(db)["changed"] == 0  # a second pass rewrites nothing
