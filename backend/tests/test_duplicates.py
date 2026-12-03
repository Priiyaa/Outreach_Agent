from app.db.repository import DB
from app.domain import Job
from app.services.classify import classify_all
from app.services.duplicates import group_duplicates, role_key
from app.services.views import query_jobs

BODY = ("You will build backend services in Python and SQL for our payments platform, own features end to end, and "
        "work with product and design on what ships next. This role sits in our {city} office and joins a team of "
        "eight engineers. Requirements: 1+ years of experience with APIs, testing and cloud infrastructure.")


def posting(i, city, title="Software Engineer", company="Acme", body=BODY):
    return Job(source="greenhouse", board="acme", company=company, ext_id=str(i), title=title,
               url=f"https://x/{i}", location=city, description=body.format(city=city.split(",")[0]),
               posted_at="2026-11-30")


def test_fingerprint_ignores_the_city_but_not_the_role():
    a = role_key("acme", "Software Engineer", "Austin, TX", BODY.format(city="Austin"))
    assert a == role_key("acme", "Software Engineer", "Seattle, WA", BODY.format(city="Seattle"))
    assert a != role_key("acme", "Data Engineer", "Seattle, WA", BODY.format(city="Seattle"))
    assert a != role_key("globex", "Software Engineer", "Austin, TX", BODY.format(city="Austin"))
    assert role_key("acme", "Software Engineer", "Austin, TX", "Short text.") == ""  # too short to tell


def test_one_row_per_role_with_its_other_cities(tmp_path):
    db = DB(tmp_path / "t.db")
    db.record_board("greenhouse", "acme", [posting(1, "Austin, TX"), posting(2, "Seattle, WA"), posting(3, "Chicago, IL"),
                                           posting(4, "Austin, TX", title="Data Engineer")], "2026-11-30T00:00:00")
    result = classify_all(db, {}, tmp_path)
    assert (result["duplicate_roles"], result["duplicates_hidden"]) == (1, 2)
    rows = query_jobs(db, cs_related_only=False)
    assert sorted(r["title"] for r in rows) == ["Data Engineer", "Software Engineer"]
    swe = next(r for r in rows if r["title"] == "Software Engineer")
    others = {swe["location"], *swe["also_in"].split("; ")}
    assert others == {"Austin, TX", "Seattle, WA", "Chicago, IL"} and len(swe["also_in"].split("; ")) == 2
    # the location filter finds the role through any of its cities
    assert [r["title"] for r in query_jobs(db, cs_related_only=False, location="seattle")] == ["Software Engineer"]
    assert group_duplicates(db)["changed"] == 0  # a second pass rewrites nothing


def test_jobs_you_acted_on_are_never_folded_away(tmp_path):
    db = DB(tmp_path / "t.db")
    db.record_board("greenhouse", "acme", [posting(1, "Austin, TX"), posting(2, "Seattle, WA"), posting(3, "Chicago, IL")],
                    "2026-11-30T00:00:00")
    classify_all(db, {}, tmp_path)
    seattle = db.query("SELECT id FROM jobs WHERE location = 'Seattle, WA'")[0]["id"]
    db.set_job_state("me", seattle, status="applied")
    group_duplicates(db)
    rows = {r["location"]: r["also_in"] for r in query_jobs(db, cs_related_only=False)}
    # the one you applied to leads the group, and the untouched copies fold under it
    assert list(rows) == ["Seattle, WA"] and set(rows["Seattle, WA"].split("; ")) == {"Austin, TX", "Chicago, IL"}
    db.set_job_state("u_friend", db.query("SELECT id FROM jobs WHERE location = 'Austin, TX'")[0]["id"], status="saved")
    group_duplicates(db)  # a second job you acted on comes back as its own row
    rows = {r["location"]: r["also_in"] for r in query_jobs(db, cs_related_only=False)}
    assert rows == {"Seattle, WA": "Chicago, IL", "Austin, TX": ""}
    # a copy that closes leaves the group
    db.record_board("greenhouse", "acme", [posting(1, "Austin, TX"), posting(2, "Seattle, WA")], "2026-12-01T00:00:00",
                    seen=[posting(1, "Austin, TX"), posting(2, "Seattle, WA")])
    group_duplicates(db)
    assert {r["location"]: r["also_in"] for r in query_jobs(db, cs_related_only=False)} == {"Seattle, WA": "", "Austin, TX": ""}
