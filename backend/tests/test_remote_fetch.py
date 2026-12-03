import pytest
from fastapi.testclient import TestClient

from app.api import deps
from app.core.config import settings
from app.main import app
from app.services.remote_fetch import RemoteFetch, RemoteFetchError

TOKEN = "github_pat_test_0123456789"


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self.body = status, body or {}

    def json(self):
        return self.body


class FakeGitHub:
    """The two calls the board makes: list the fetch workflow's runs, and start a new one."""

    def __init__(self, runs=(), status=200):
        self.runs, self.status, self.calls = list(runs), status, []

    def request(self, method, url, headers=None, timeout=None, params=None, json=None):
        self.calls.append((method, url, json, headers))
        if self.status != 200:
            return Resp(self.status)
        if method == "POST":
            self.runs.insert(0, {"status": "queued", "created_at": "2026-12-03T14:00:00Z", "html_url": "https://github.com/run/2"})
            return Resp(204)
        return Resp(200, {"workflow_runs": self.runs[:1]})


DONE = {"status": "completed", "conclusion": "success", "run_started_at": "2026-12-03T11:20:00Z",
        "updated_at": "2026-12-03T11:36:00Z", "html_url": "https://github.com/run/1"}


def test_starts_the_github_fetch_and_reports_on_it(monkeypatch):
    monkeypatch.setattr("app.services.remote_fetch.CACHE_SECONDS", 0)
    github = FakeGitHub([DONE])
    remote = RemoteFetch(TOKEN, "owner/repo", session=github)
    assert remote.status() == {"running": False, "error": None, "stage": "", "link": "https://github.com/run/1",
                               "output": "Last fetch finished Dec 3, 11:36 UTC."}
    remote.start()
    method, url, body, headers = github.calls[-1]
    assert (method, body) == ("POST", {"ref": "main"})
    assert url == "https://api.github.com/repos/owner/repo/actions/workflows/fetch.yml/dispatches"
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    status = remote.status()
    assert status["running"] and "Fetching on GitHub" in status["stage"]
    with pytest.raises(RemoteFetchError, match="already running"):
        remote.start()  # one at a time
    with pytest.raises(RemoteFetchError, match="refused the token") as err:
        RemoteFetch(TOKEN, "owner/repo", session=FakeGitHub(status=401)).start()
    assert TOKEN not in str(err.value)


def test_the_board_button_uses_github_where_the_server_cant_fetch(monkeypatch):
    monkeypatch.setattr("app.services.remote_fetch.CACHE_SECONDS", 0)
    monkeypatch.setattr(settings, "allow_fetch", False)
    client = TestClient(app)
    assert client.get("/api/meta").json()["fetch_mode"] == "off"  # no token: the button stays hidden
    assert client.post("/api/fetch").status_code == 403

    monkeypatch.setattr(settings, "github_fetch_token", TOKEN)
    monkeypatch.setattr(settings, "github_repo", "owner/repo")
    github = FakeGitHub([DONE])
    remote = RemoteFetch(TOKEN, "owner/repo", session=github)
    app.dependency_overrides[deps.get_remote_fetch] = lambda: remote
    try:
        meta = client.get("/api/meta").json()
        assert meta["fetch_mode"] == "github" and meta["fetch_enabled"]
        started = client.post("/api/fetch")
        assert started.status_code == 202 and started.json()["running"]
        assert TOKEN not in started.text  # the token never reaches the browser
        assert client.post("/api/fetch").status_code == 409
    finally:
        app.dependency_overrides.clear()
