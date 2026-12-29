from datetime import datetime, timedelta, timezone

from app.services import accuracy

NOW = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)


def job(i, **kw):
    base = {"id": f"j{i}", "company": "Acme", "company_key": "acme", "title": f"Engineer {i}", "location": "Austin, TX",
            "url": f"https://example.com/{i}", "source": "greenhouse", "board": "acme", "ext_id": str(i),
            "experience": "New grad", "sponsorship": "Unknown"}
    return {**base, **kw}


class Resp:
    def __init__(self, status, data=None):
        self.status_code, self._data = status, data or {}
        self.ok = 200 <= status < 300

    def json(self):
        return self._data


class Session:
    def __init__(self, answers):
        self.answers, self.asked = answers, []

    def get(self, url, timeout=None):
        self.asked.append(url)
        return self.answers.get(url, Resp(500))


def test_wilson_interval_is_sound_at_the_edges_and_narrows_with_more_data():
    lo, hi = accuracy.wilson(10, 10)
    assert hi == 1.0 and 0.65 < lo < 0.75  # 10 of 10 right is not proof of 100%
    assert accuracy.wilson(0, 0) == (0.0, 1.0)
    small, large = accuracy.wilson(9, 10), accuracy.wilson(90, 100)
    assert (large[1] - large[0]) < (small[1] - small[0])


def test_open_check_asks_each_employers_own_api():
    session = Session({
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs/1": Resp(200),
        "https://boards-api.greenhouse.io/v1/boards/acme/jobs/2": Resp(404),
        "https://api.ashbyhq.com/posting-api/job-board/acme": Resp(200, {"jobs": [{"id": "a1"}]}),
        "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/Austin/Engineer_R1": Resp(200, {"jobPostingInfo": {"id": 1}}),
        "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/Careers/job/Austin/Engineer_R2": Resp(404),
    })
    ashby = {}
    check = lambda row: accuracy.check_open(row, session, ashby)  # noqa: E731
    assert check(job(1)) == "open"
    assert check(job(2)) == "closed"
    assert check(job(3, source="ashby", ext_id="a1")) == "open"
    assert check(job(4, source="ashby", ext_id="gone")) == "closed"
    assert sum("ashbyhq" in u for u in session.asked) == 1  # one board list for every Ashby job of the company
    wd = dict(source="workday", board="acme.wd5.myworkdayjobs.com/acme/Careers")
    assert check(job(5, url="https://acme.wd5.myworkdayjobs.com/Careers/job/Austin/Engineer_R1", **wd)) == "open"
    assert check(job(6, url="https://acme.wd5.myworkdayjobs.com/Careers/job/Austin/Engineer_R2", **wd)) == "closed"
    assert check(job(7, source="workable", url="https://example.com/down")) == "unknown"  # a 500 says nothing


def test_duplicates_and_freshness_over_what_is_shown():
    rows = [job(1, title="SWE"), job(2, title="SWE"), job(3, title="SWE", location="Boston, MA"), job(4)]
    dup = accuracy.duplicate_rate(rows)
    assert dup["duplicate_rows"] == 1 and dup["same_title_other_city"] == 1
    seen = {"j1": (NOW - timedelta(hours=3)).isoformat(), "j2": (NOW - timedelta(hours=30)).isoformat(),
            "j3": (NOW - timedelta(days=9)).isoformat()}
    fresh = accuracy.freshness(rows, seen, NOW)
    assert fresh["n"] == 3 and round(fresh["within_24h"], 2) == 0.33 and round(fresh["within_48h"], 2) == 0.67


def test_judge_reply_is_read_and_a_bad_reply_is_skipped():
    reply = ('```json\n{"tech": true, "us": true, "experience": "Experienced", "sponsorship": "No", '
             '"sponsorship_quote": "will not sponsor", "years": 5, "years_quote": "5+ years"}\n```')
    v = accuracy.judge(lambda prompt: reply, job(1), "We will not sponsor. 5+ years of experience.")
    assert v["sponsorship"] == "No" and v["years"] == 5 and v["experience"] == "Experienced"
    assert accuracy.judge(lambda prompt: "not json", job(1), "") == {}
    assert accuracy.judge(lambda prompt: "[" + reply.strip("`json\n") + "]", job(1), "")["years"] == 5  # list reply
    assert accuracy.judge(lambda prompt: '"just text"', job(1), "") == {}


def test_truth_is_filled_where_board_and_judge_agree_and_scored():
    jobs = [job(1, sponsorship="No"), job(2, sponsorship="Unknown"), job(3, sponsorship="Unknown")]
    descriptions = {"j1": "We do not sponsor visas. 1+ years of experience.", "j2": "2+ years of experience.", "j3": ""}
    verdicts = {
        "j1": {"tech": True, "us": True, "experience": "New grad", "sponsorship": "No", "years": 1},
        "j2": {"tech": True, "us": True, "experience": "New grad", "sponsorship": "No", "years": 2},  # disagree
        "j3": {"tech": False, "us": True, "experience": "New grad", "sponsorship": "Unknown", "years": None},
    }
    rows = accuracy.worksheet_rows(jobs, descriptions, {"j1": "open", "j2": "closed", "j3": "unknown"}, verdicts)
    assert [r["truth_sponsorship"] for r in rows] == ["No", "", "Unknown"]  # the disagreement waits for a person
    assert rows[2]["truth_tech"] == ""  # board says tech, judge says not: unsettled
    s = accuracy.score(rows)
    assert s["sponsorship"]["n"] == 2 and s["sponsorship"]["unsettled"] == 1
    rows[1]["truth_sponsorship"] = "No"  # settled: the posting does say no; the board missed it
    rows[2]["truth_tech"] = "True"
    s = accuracy.score(rows)
    assert s["sponsorship"]["right"] == 2 and s["sponsorship"]["n"] == 3
    assert s["sponsorship"]["wrong"] == [("Acme", "Engineer 2", "Unknown", "No")]
    assert s["sponsorship_no_recall"]["n"] == 2 and s["sponsorship_no_recall"]["caught"] == 1
    assert s["open_now"]["n"] == 2 and s["open_now"]["open"] == 1 and s["open_now"]["unknown"] == 1
    assert s["years"]["accuracy"] == 1.0
