"""Universities and government: the two new readers (SuccessFactors job feed, career-site sitemap), the employer-type
tags, the job list's sector filter, and the tech-role rules for public-sector titles."""
import pytest

from app.db.repository import DB
from app.domain import Job
from app.services.classify import classify_all
from app.services.roles import classify_cs_role
from app.services.sectors import sector_of, sync_sector_tags
from app.services.views import query_jobs
from app.sources.sitemap import Sitemap, job_from_link, parse_sitemap
from app.sources.successfactors import SuccessFactors, parse_feed, tidy_location, tidy_title

FEED = """<?xml version="1.0" encoding="UTF-8" ?><rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel>
<title>State of Florida Careers</title>
<item><title>SYSTEMS PROGRAMMER II - 60062363 (TAMPA, FL, US, 33602)</title>
<description><![CDATA[&lt;p&gt;Maintain applications in &lt;b&gt;Java&lt;/b&gt; and SQL.&lt;/p&gt;]]></description>
<link>https://jobs.myflorida.com/job/TAMPA-SYSTEMS-PROGRAMMER-II/1448/</link><guid>1448</guid>
<g:id>1448</g:id><g:job_function>Information Technology</g:job_function><g:location>TAMPA, FL, US, 33602</g:location></item>
<item><title>HUMAN RESOURCE ANALYST - 36000832 (TALLAHASSEE, FL, US, 32301)</title><description></description>
<link>https://jobs.myflorida.com/job/x/1449/</link><g:id>1449</g:id><g:location>TALLAHASSEE, FL, US, 32301</g:location></item>
</channel></rss>"""

SITEMAP = """<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://explore.jobs.ufl.edu/jobs/applic-developer-analyst-ii-main-campus-gainesville-fl-florida-united-states</loc>
<lastmod>2026-12-11</lastmod></url>
<url><loc>https://explore.jobs.ufl.edu/jobs/data-scientist-jacksonville-campus-florida-united-states-33c57972-9231-4a55-af11-5dc140661faf</loc>
<lastmod>2026-12-10</lastmod></url>
<url><loc>https://explore.jobs.ufl.edu/pages/benefits</loc></url>
</urlset>"""

UF = {"name": "University of Florida", "slug": "explore.jobs.ufl.edu", "strip_suffix": "-florida-united-states",
      "default_location": "Florida", "places": {"main-campus-gainesville-fl": "Gainesville, FL",
                                                "jacksonville-campus": "Jacksonville, FL"}}


class FakeSession:
    def __init__(self, text):
        self.text, self.urls = text, []

    def get(self, url, params=None, timeout=None):
        self.urls.append(url)

        class Resp:
            status_code, encoding = 200, "utf-8"

            def raise_for_status(self):
                pass
        resp = Resp()
        resp.text = self.text
        return resp


def test_successfactors_reads_the_job_feed():
    session = FakeSession(FEED)
    jobs = SuccessFactors(session).fetch({"name": "State of Florida", "slug": "jobs.myflorida.com"})
    assert session.urls == ["https://jobs.myflorida.com/sitemal.xml"]  # the feed robots.txt allows, not /services/
    first = jobs[0]
    assert (first.title, first.location, first.department) == ("Systems Programmer II", "Tampa, FL", "Information Technology")
    assert "Java and SQL" in first.description and first.ext_id == "1448"
    assert tidy_title("68065061 - SYSTEMS PROJECT CONSULTANT (TALLAHASSEE, FL, US, 32308)") == "Systems Project Consultant"
    assert tidy_title("DIRECTOR OF IT AND GIS") == "Director of IT and GIS"
    assert tidy_location("TALLAHASSEE, FL, US, 32301") == "Tallahassee, FL"


def test_feeds_that_declare_entities_are_refused():
    with pytest.raises(ValueError):
        parse_feed('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel/></rss>')
    with pytest.raises(ValueError):
        parse_sitemap('<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><urlset/>')


def test_sitemap_reads_title_place_and_date_from_each_job_link():
    session = FakeSession(SITEMAP)
    jobs = Sitemap(session).fetch(UF)
    assert session.urls == ["https://explore.jobs.ufl.edu/sitemap.xml"]
    assert [(j.title, j.location, j.posted_at) for j in jobs] == [
        ("Applic Developer Analyst II", "Gainesville, FL", "2026-12-11"),
        ("Data Scientist", "Jacksonville, FL", "2026-12-10"),  # the id the site adds is dropped from the title
    ]
    assert job_from_link("https://explore.jobs.ufl.edu/pages/benefits", UF) is None  # not a job


def test_employer_types_from_names_or_config():
    assert sector_of("Carnegie Mellon University") == "university"
    assert sector_of("Ivy Tech Community College") == "university"
    assert sector_of("State of North Carolina") == "government"
    assert sector_of("Fort Bend County") == "government"
    for company in ("State Farm", "College Board", "American College of Obstetricians and Gynecologists", "Stripe"):
        assert sector_of(company) is None
    assert sector_of("MITRE", "government") == "government"  # config wins


def test_public_sector_titles_count_as_tech_roles():
    for title in ("Systems Programmer II", "Distributed Computer Systems Analyst II", "Applic Developer Analyst II",
                  "Information Technology Specialist", "IT Business Consultant - GIS", "Database Administrator"):
        assert classify_cs_role(title, "", "")[0], title
    for title in ("Desktop Support Analyst", "Human Resource Analyst", "Criminal Justice Information Analyst II"):
        assert not classify_cs_role(title, "", "")[0], title


def test_the_sector_filter_splits_the_board(tmp_path):
    db = DB(tmp_path / "t.db")
    for board, company in (("acme", "Acme"), ("uf", "University of Florida"), ("fl", "State of Florida")):
        db.record_board("greenhouse", board, [Job(source="greenhouse", board=board, company=company, ext_id="1",
                                                  title="Software Engineer", url=f"https://x/{board}",
                                                  location="Tampa, FL", posted_at="2099-01-01")],
                        "2026-12-01T00:00:00+00:00")
    classify_all(db, {}, tmp_path)
    counts = sync_sector_tags(db, [("greenhouse", {"name": "Acme"}), ("sitemap", {"name": "University of Florida"}),
                                   ("successfactors", {"name": "State of Florida", "sector": "government"})])
    assert counts == {"university": 1, "government": 1}

    def companies(**f):
        return sorted(r["company"] for r in query_jobs(db, **f))
    assert companies(sector="company") == ["Acme"]
    assert companies(sector="public") == ["State of Florida", "University of Florida"]
    assert companies(sector="university") == ["University of Florida"]
    assert {r["company"]: r["sector"] for r in query_jobs(db)} == {
        "Acme": "", "University of Florida": "university", "State of Florida": "government"}
