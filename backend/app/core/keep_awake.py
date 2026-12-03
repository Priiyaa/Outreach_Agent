"""Keep a free Render server awake, but only when nobody is using it.

Render's free plan puts a web service to sleep after 15 minutes without incoming requests, and the next visitor waits
30-60 seconds for it to wake. Every request the API answers is noted here; once `idle_minutes` pass with none, it
calls its own public address (`/api/health`), which goes out through Render's edge and counts as a visit. While
people are using the board nothing extra is sent.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

import requests

log = logging.getLogger(__name__)

_last_request = time.monotonic()


def note_request() -> None:
    """Record that the API just answered a request."""
    global _last_request
    _last_request = time.monotonic()


def idle_seconds(now: Optional[float] = None) -> float:
    return (time.monotonic() if now is None else now) - _last_request


def ping_if_idle(url: str, idle_minutes: int, get: Callable = requests.get, now: Optional[float] = None) -> bool:
    """Ping `url` if nothing has been asked of the API for `idle_minutes`. Returns whether it pinged."""
    if idle_seconds(now) < idle_minutes * 60:
        return False
    try:
        get(url, timeout=30)
    except requests.RequestException as exc:  # the next check tries again
        log.warning("keep-awake ping failed: %s", exc)
    note_request()  # wait a full interval before the next one, even if this one failed
    return True


def start(base_url: str, idle_minutes: int, check_every: float = 60) -> Optional[threading.Thread]:
    """Start the background check (once a minute). Nothing starts without an address or with idle_minutes 0."""
    if not base_url or idle_minutes <= 0:
        return None
    url = base_url.rstrip("/") + "/api/health"

    def loop() -> None:
        while True:
            time.sleep(check_every)
            ping_if_idle(url, idle_minutes)

    thread = threading.Thread(target=loop, name="keep-awake", daemon=True)
    thread.start()
    log.info("keep-awake: pinging %s after %d idle minutes", url, idle_minutes)
    return thread
