"""Keep-awake: the API pings itself only after it has been idle, and never where no address is set."""
import time

import requests

from app.core import keep_awake


def test_pings_only_after_the_idle_time():
    pinged = []
    keep_awake.note_request()
    now = time.monotonic()
    assert not keep_awake.ping_if_idle("https://api.example/api/health", 10, get=lambda u, timeout: pinged.append(u),
                                       now=now + 9 * 60)  # used 9 minutes ago: leave it
    assert keep_awake.ping_if_idle("https://api.example/api/health", 10, get=lambda u, timeout: pinged.append(u),
                                   now=now + 10 * 60)
    assert pinged == ["https://api.example/api/health"]
    assert keep_awake.idle_seconds() < 5  # the ping counts as activity, so the next one waits a full interval


def test_a_failed_ping_is_not_an_error():
    def down(url, timeout):
        raise requests.ConnectionError("asleep")
    keep_awake.note_request()
    assert keep_awake.ping_if_idle("https://api.example/api/health", 10, get=down, now=time.monotonic() + 3600)


def test_off_without_an_address_or_with_zero_minutes():
    assert keep_awake.start("", 10) is None
    assert keep_awake.start("https://api.example", 0) is None


def test_every_request_counts_as_activity(monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    keep_awake._last_request = time.monotonic() - 3600
    TestClient(app).get("/api/health")
    assert keep_awake.idle_seconds() < 5
