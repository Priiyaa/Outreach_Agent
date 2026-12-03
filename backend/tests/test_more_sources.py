from datetime import date, timedelta

from app.services.ats_urls import ats_ref_for_url, parse_ats_url
from app.sources.smartrecruiters import SmartRecruiters
from app.sources.workable import Workable

TODAY = date.today()
RECENT, OLD = (TODAY - timedelta(days=1)).isoformat(), (TODAY - timedelta(days=40)).isoformat()


class Resp:
    status_code, ok = 200, True

    def __init__(self, body):
        self.body = body

    def json(self):
        return self.body

    def raise_for_status(self):
        pass


class FakeSession:
    def __init__(self, routes):
        self.routes, self.gets = routes, []

    def get(self, url, params=None, timeout=None):
        self.gets.append((url, params))
        return Resp(self.routes(url, params or {}))


SR_POSTINGS = [
    {"id": "101", "name": "Software Engineer I", "releasedDate": f"{RECENT}T10:00:00Z",
     "location": {"city": "Austin", "region": "TX", "country": "us", "fullLocation": "Austin, TX, United States"},
     "department": {"label": "Engineering"}},
    {"id": "102", "name": "Account Executive", "releasedDate": f"{RECENT}T10:00:00Z",
     "location": {"city": "Denver", "region": "CO", "country": "us", "fullLocation": "Denver, CO, United States"}},
    {"id": "103", "name": "Data Engineer", "releasedDate": f"{OLD}T10:00:00Z",
     "location": {"city": "Boise", "region": "ID", "country": "us", "remote": True, "fullLocation": "Boise, ID, United States"}},
]
SR_DETAIL = {"postingUrl": "https://jobs.smartrecruiters.com/Acme/101-software-engineer-i",
             "jobAd": {"sections": {"companyDescription": {"title": "About Acme", "text": "<p>We sell widgets.</p>"},
                                    "jobDescription": {"title": "The role", "text": "<p>Build <b>Python</b> services.</p>"},
                                    "qualifications": {"title": "You have", "text": "<ul><li>SQL</li></ul>"}}}}


def sr_routes(url, params):
    if url.endswith("/postings"):
        assert params["country"] == "us"  # US postings only
        return {"totalFound": 3, "content": SR_POSTINGS}
    assert url.endswith("/postings/101"), url  # only the recent, possibly-tech posting is read in full
    return SR_DETAIL


def test_smartrecruiters_lists_us_postings_and_reads_descriptions_only_where_needed():
    session = FakeSession(sr_routes)
    jobs = {j.ext_id: j for j in SmartRecruiters(session).fetch({"name": "Acme", "slug": "Acme", "fresh_days": 7})}
    assert sorted(jobs) == ["101", "102", "103"]  # all listed, so closings are noticed
    swe = jobs["101"]
    assert swe.description == "The role\nBuild Python services.\n\nYou have\n- SQL"  # the company blurb is left out
    assert swe.url == SR_DETAIL["postingUrl"] and swe.posted_at == RECENT and swe.department == "Engineering"
    assert swe.ats_ref == "smartrecruiters:acme:101"
    assert jobs["103"].description == "" and jobs["103"].remote and "(Remote)" in jobs["103"].location  # too old
    assert len([g for g in session.gets if "/postings/" in g[0]]) == 1
    again = FakeSession(sr_routes)
    SmartRecruiters(again).fetch({"name": "Acme", "slug": "Acme", "fresh_days": 7, "known": {"101": "Austin, TX"}})
    assert not [g for g in again.gets if "/postings/" in g[0]]  # a saved description isn't fetched again


def test_workable_reads_every_job_with_its_description_in_one_request():
    body = {"name": "ColdQuanta", "jobs": [
        {"title": "Software Engineer", "shortcode": "AB12CD", "url": "https://apply.workable.com/j/AB12CD",
         "city": "Louisville", "state": "Colorado", "country": "United States", "telecommuting": True,
         "published_on": RECENT, "department": "Software", "description": "<p>Write <em>C++</em> and Python.</p>"}]}
    session = FakeSession(lambda url, params: body)
    (job,) = Workable(session).fetch({"name": "ColdQuanta", "slug": "coldquanta"})
    assert session.gets == [("https://apply.workable.com/api/v1/widget/accounts/coldquanta", {"details": "true"})]
    assert (job.title, job.ext_id, job.posted_at) == ("Software Engineer", "AB12CD", RECENT)
    assert job.location == "Louisville, Colorado, United States (Remote)" and job.remote
    assert job.description == "Write C++ and Python." and job.ats_ref == "workable:coldquanta:ab12cd"


def test_links_to_these_sites_are_recognised():
    assert parse_ats_url("https://jobs.smartrecruiters.com/WesternDigital/744000164919524-senior-iam-engineer") == (
        "smartrecruiters", "WesternDigital", "744000164919524")
    assert parse_ats_url("https://careers.smartrecruiters.com/Visa") == ("smartrecruiters", "Visa", None)
    assert parse_ats_url("https://apply.workable.com/coldquanta/j/692E509B4A/") == ("workable", "coldquanta", "692E509B4A")
    assert parse_ats_url("https://hirehawk.workable.com/j/ABC123") == ("workable", "hirehawk", "ABC123")
    assert parse_ats_url("https://apply.workable.com/j/692E509B4A") is None  # no account in the link
    assert ats_ref_for_url("https://apply.workable.com/coldquanta/j/692E509B4A/") == "workable:coldquanta:692e509b4a"
