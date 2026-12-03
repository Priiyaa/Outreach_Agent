from datetime import datetime, timedelta, timezone

from app.db.repository import DB
from app.domain import Job
from app.services.classify import classify_all
from app.services.digest import compose, new_matches, run_digests
from app.services.match import Profile, score_all

NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)


class Settings:
    smtp_host, smtp_port, smtp_user, smtp_password, digest_from = "smtp.example.com", 587, "board@example.com", "pw", ""
    board_url = "https://board.example"


class FakeSMTP:
    sent: list = []

    def __init__(self, host, port, timeout=None):
        self.host = host

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        pass

    def login(self, user, password):
        assert (user, password) == ("board@example.com", "pw")

    def send_message(self, message):
        FakeSMTP.sent.append(message)


def board(tmp_path):
    db = DB(tmp_path / "t.db")
    db.record_board("greenhouse", "zed", [
        Job(source="greenhouse", board="zed", company="Zed", ext_id=str(i), title=t, url=f"https://x/{i}",
            location="Chicago, IL", description="Python, SQL and AWS services. We sponsor visas.", posted_at="2026-12-03")
        for i, t in enumerate(["Software Engineer, New Grad", "Backend Engineer", "Account Executive"])],
        (NOW - timedelta(hours=3)).isoformat())
    classify_all(db, {}, tmp_path)
    score_all(db, Profile(id="me", skills={"python": 3, "sql": 3, "aws": 3}, role_weights={"software": 1.0}), NOW)
    return db


def test_new_strong_matches_you_havent_acted_on(tmp_path):
    db = board(tmp_path)
    jobs = new_matches(db, "me", NOW - timedelta(days=1), min_score=0)
    assert {j["title"] for j in jobs} == {"Software Engineer, New Grad", "Backend Engineer"}
    db.set_job_state("me", jobs[0]["id"], status="applied")
    assert len(new_matches(db, "me", NOW - timedelta(days=1), min_score=0)) == 1  # acted on: left out
    assert new_matches(db, "me", NOW, min_score=0) == []  # nothing new since now
    subject, text, page = compose(jobs, "https://board.example")
    assert subject.startswith("2 new job matches for you") and "https://x/" in text and "/profile" in text
    assert "<a href=" in page


def test_sends_once_a_day_only_to_people_who_turned_it_on(tmp_path):
    db = board(tmp_path)
    FakeSMTP.sent = []
    assert run_digests(db, Settings, NOW, FakeSMTP)["sent"] == 0  # nobody asked for it
    db.set_digest_subscription("me", "me@example.com", True, 50, NOW.isoformat())
    assert run_digests(db, Settings, NOW, FakeSMTP)["sent"] == 1
    (message,) = FakeSMTP.sent
    assert message["To"] == "me@example.com" and message["From"] == "board@example.com"
    assert run_digests(db, Settings, NOW + timedelta(hours=2), FakeSMTP)["waiting"] == 1  # once a day
    later = run_digests(db, Settings, NOW + timedelta(days=1), FakeSMTP)
    assert later["empty"] == 1 and len(FakeSMTP.sent) == 1  # nothing new since: no empty email
    db.set_digest_subscription("me", "me@example.com", False, 50, NOW.isoformat())
    assert run_digests(db, Settings, NOW + timedelta(days=2), FakeSMTP) == {"sent": 0, "empty": 0, "waiting": 0, "failed": 0}
