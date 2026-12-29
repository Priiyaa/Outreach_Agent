"""Sign-in mode (Neon Auth): tokens are checked, each person sees and changes only their own data, signed-out
visitors get the public board, and the owner keeps the board's original data."""
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.api import auth, routes
from app.api.deps import get_db, get_writer
from app.core.config import settings
from app.db.repository import DB
from app.domain import Job
from app.main import app
from app.services.classify import classify_all

KEY = Ed25519PrivateKey.generate()
OTHER_KEY = Ed25519PrivateKey.generate()  # a token signed by anyone else must be refused


class FakeJWKS:
    def get_signing_key_from_jwt(self, token):
        class Signing:
            key = KEY.public_key()
        return Signing()


def token(sub, email, key=KEY, expires_in=900):
    return jwt.encode({"sub": sub, "email": email, "exp": int(time.time()) + expires_in}, key, algorithm="EdDSA")


def as_(sub, email="", **kw):
    return {"Authorization": f"Bearer {token(sub, email, **kw)}"}


OWNER = as_("acct-owner", "owner@example.com")
ALEX = as_("acct-alex", "alex@example.com")
SAM = as_("acct-sam", "sam@example.com")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "neon_auth_jwks_url", "https://auth.example/jwks")
    monkeypatch.setattr(settings, "owner_email", "Owner@Example.com")
    monkeypatch.setattr(settings, "write_token", None)
    monkeypatch.setattr(auth, "_jwks", lambda url: FakeJWKS())
    db = DB(tmp_path / "t.db")
    db.record_board("greenhouse", "zed", [
        Job(source="greenhouse", board="zed", company="Zed", ext_id=str(i), title=title, url=f"https://x/{i}",
            location="Chicago, IL", posted_at=posted)
        for i, (title, posted) in enumerate([("Software Engineer", "2099-01-01"), ("Backend Engineer", "2099-01-01"),
                                             ("Data Engineer", "2020-01-01")])], "2026-12-01T00:00:00+00:00")
    classify_all(db, {}, tmp_path)
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app), db
    app.dependency_overrides.clear()


def test_tokens_are_checked(client):
    api, _ = client
    assert api.get("/api/me", headers=ALEX).json() == {"signed_in": True, "email": "alex@example.com",
                                                       "is_owner": False, "auth_mode": "neon",
                                                       "board_drafts": False}
    assert api.get("/api/me", headers=OWNER).json()["is_owner"]  # OWNER_EMAIL, compared without case
    assert api.get("/api/me").json()["signed_in"] is False  # no token: a visitor
    # a token that doesn't check out is turned down, not answered with the public board: the page then gets a fresh
    # token and asks again, instead of showing you the visitor's list while you're signed in
    for bad in (as_("x", "x@example.com", key=OTHER_KEY), as_("x", "x@example.com", expires_in=-60),
                {"Authorization": "Bearer not-a-token"}):
        assert api.get("/api/me", headers=bad).status_code == 401
        assert api.get("/api/jobs", headers=bad, params={"sort": "match"}).status_code == 401


def test_signed_out_visitors_get_the_public_board_only(client):
    api, db = client
    page = api.get("/api/jobs", params={"cs_only": False, "sort": "match", "status": "applied"}).json()
    assert [r["title"] for r in page["rows"]] == ["Backend Engineer", "Software Engineer"] or \
        sorted(r["title"] for r in page["rows"]) == ["Backend Engineer", "Software Engineer"]  # last week only, newest
    assert all(r["status"] == "new" and r["match_score"] is None for r in page["rows"])  # nothing personal
    job = page["rows"][0]["id"]
    for method, path, body in (("get", "/api/profile", None), ("get", "/api/watched", None),
                               ("patch", "/api/jobs", {job: {"status": "saved"}}), ("delete", "/api/me", None)):
        assert getattr(api, method)(path, **({"json": body} if body else {})).status_code == 401
    assert api.get("/api/meta").json()["writes_locked"] is False  # no access code in this mode: sign in instead


def test_each_person_tracks_their_own_jobs(client):
    api, db = client
    rows = api.get("/api/jobs", headers=ALEX, params={"cs_only": False}).json()["rows"]
    swe = next(r["id"] for r in rows if r["title"] == "Software Engineer")
    assert api.patch("/api/jobs", headers=ALEX, json={swe: {"status": "applied", "sponsorship": "Yes",
                                                             "sponsorship_note": "asked the recruiter"}}).status_code == 200
    mine = {r["id"]: r for r in api.get("/api/jobs", headers=ALEX, params={"cs_only": False}).json()["rows"]}
    theirs = {r["id"]: r for r in api.get("/api/jobs", headers=SAM, params={"cs_only": False}).json()["rows"]}
    assert (mine[swe]["status"], mine[swe]["sponsorship"], mine[swe]["sponsorship_note"]) == ("applied", "Yes", "asked the recruiter")
    assert (theirs[swe]["status"], theirs[swe]["sponsorship_note"]) == ("new", "")  # Sam's board is untouched
    assert [c["company"] for c in api.get("/api/watched", headers=ALEX).json()] == ["Zed"]
    assert api.get("/api/watched", headers=SAM).json() == []
    assert db.query("SELECT profile FROM user_job_state")[0]["profile"] == "u_acct-alex"


def test_the_owner_keeps_the_boards_data_and_owner_only_actions(client, monkeypatch):
    api, db = client
    job = db.query("SELECT id FROM jobs")[0]["id"]
    db.set_job_state("me", job, status="saved")  # the board's original data lives under "me"
    assert any(r["status"] == "saved" for r in api.get("/api/jobs", headers=OWNER, params={"cs_only": False}).json()["rows"])
    assert api.post("/api/jobs/bulk-sponsorship", headers=ALEX, json={"value": "Yes"}).status_code == 403
    assert api.post("/api/fetch", headers=ALEX).status_code == 403


def test_someone_elses_resume_stays_in_their_browser_and_drafts_need_their_key(client, monkeypatch):
    api, db = client
    monkeypatch.setattr(routes, "read_pdf", lambda data: ("Alex Example\nEXPERIENCE\nBuilt things in Python.\n" * 3, 1))
    pdf = {"content": b"%PDF x", "headers": {**ALEX, "Content-Type": "application/pdf"}}
    upload = api.post("/api/profile/resume", params={"filename": "alex.pdf"}, **pdf).json()
    assert upload["resume_text"] and upload["resume_sections"]  # handed back, for Alex's browser
    assert db.resume_text(upload["resume"]["id"]) == ""  # not kept on the server
    assert api.put("/api/profile", headers=ALEX, json=upload["profile"]).status_code == 200
    assert db.saved_profile("u_acct-alex") is not None and db.saved_profile("me") is None
    assert api.get(f"/api/resumes/{upload['resume']['id']}/sections", headers=SAM).status_code == 404  # not Sam's

    app.dependency_overrides[get_writer] = lambda: object()  # the board's own key exists...
    job = db.query("SELECT id FROM jobs")[0]["id"]
    draft = api.post(f"/api/jobs/{job}/draft", headers=ALEX, json={"kind": "linkedin", "resume_text": "Alex resume"})
    assert draft.status_code == 503 and "own API key" in draft.json()["detail"]  # ...but it is the owner's


def test_delete_my_data_removes_only_yours(client):
    api, db = client
    job = db.query("SELECT id FROM jobs")[0]["id"]
    for who in (ALEX, SAM):
        api.patch("/api/jobs", headers=who, json={job: {"status": "applied"}})
        api.put(f"/api/jobs/{job}/label", headers=who, json={"label": "good"})
    gone = api.delete("/api/me", headers=ALEX).json()
    assert gone["deleted"] >= 3 and gone["tables"]["user_job_state"] == 1 and gone["tables"]["match_labels"] == 1
    left = {r["profile"] for r in db.query("SELECT profile FROM user_job_state")}
    assert left == {"u_acct-sam"}
    assert api.get("/api/watched", headers=ALEX).json() == []


def test_daily_email_settings_are_yours_and_go_to_your_own_address(client):
    api, db = client
    assert api.get("/api/digest").status_code == 401  # signed out
    on = api.put("/api/digest", headers=ALEX, json={"enabled": True, "email": "someone-else@example.com"}).json()
    assert on["enabled"] and on["email"] == "alex@example.com"  # your sign-in address, not one typed in
    assert api.get("/api/digest", headers=SAM).json()["enabled"] is False
    preview = api.get("/api/digest/preview", headers=ALEX).json()
    assert preview["jobs"] == 0 and "new job match" in preview["subject"]
    assert api.delete("/api/me", headers=ALEX).json()["tables"]["digest_subscriptions"] == 1
