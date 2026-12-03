"""Starts the scheduled fetch (the GitHub Actions workflow) from the board, for hosts that can't fetch themselves:
Render's free plan sleeps and would cut a 15-minute fetch short, so the board asks GitHub to run the same workflow
the daily schedule runs, then reports on that run.

Needs a fine-grained GitHub token with access to this repository only and "Actions: read and write" permission
(GITHUB_FETCH_TOKEN), and the repository name (GITHUB_REPO, e.g. "owner/name"). The token stays in the server's
environment and is never sent to a browser.
"""
from __future__ import annotations

import time
from datetime import datetime
from typing import Optional

import requests

API = "https://api.github.com"
WORKFLOW = "fetch.yml"
CACHE_SECONDS = 10  # the board polls while a run is going; GitHub's API allows 5,000 requests an hour


class RemoteFetchError(Exception):
    """GitHub refused or couldn't be reached; the message is safe to show."""


class RemoteFetch:
    def __init__(self, token: str, repo: str, session: Optional[requests.Session] = None, branch: str = "main"):
        self.repo, self.branch = repo, branch
        self.session = session or requests.Session()
        self.headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                        "X-GitHub-Api-Version": "2022-11-28"}
        self._cache: tuple[float, dict] | None = None

    def _call(self, method: str, path: str, **kwargs) -> requests.Response:
        try:
            resp = self.session.request(method, f"{API}/repos/{self.repo}/actions/workflows/{WORKFLOW}{path}",
                                        headers=self.headers, timeout=20, **kwargs)
        except requests.RequestException:
            raise RemoteFetchError("couldn't reach GitHub") from None
        if resp.status_code in (401, 403):
            raise RemoteFetchError("GitHub refused the token (it needs Actions: read and write on this repository)")
        if resp.status_code == 404:
            raise RemoteFetchError("GitHub couldn't find the repository or the fetch workflow")
        if resp.status_code >= 400:
            raise RemoteFetchError(f"GitHub answered HTTP {resp.status_code}")
        return resp

    def latest_run(self) -> Optional[dict]:
        if self._cache and time.monotonic() - self._cache[0] < CACHE_SECONDS:
            return self._cache[1] or None
        runs = self._call("GET", "/runs", params={"per_page": 1}).json().get("workflow_runs") or []
        run = runs[0] if runs else {}
        self._cache = (time.monotonic(), run)
        return run or None

    def start(self) -> None:
        """Ask GitHub to run the fetch now. Refused while one is already queued or running."""
        run = self.latest_run()
        if run and run.get("status") in ("queued", "in_progress", "waiting", "requested", "pending"):
            raise RemoteFetchError("a fetch is already running")
        self._call("POST", "/dispatches", json={"ref": self.branch})
        self._cache = None

    def status(self) -> dict:
        """The FetchStatus fields for the latest run."""
        run = self.latest_run()
        if not run:
            return {"running": False, "output": "", "error": None, "stage": "", "link": ""}
        started = _when(run.get("run_started_at") or run.get("created_at"))
        link = run.get("html_url") or ""
        if run.get("status") != "completed":
            return {"running": True, "output": "", "error": None, "link": link,
                    "stage": f"Fetching on GitHub since {started} (about 15 minutes). New jobs appear when it finishes."}
        finished = _when(run.get("updated_at"))
        if run.get("conclusion") == "success":
            return {"running": False, "error": None, "stage": "", "link": link,
                    "output": f"Last fetch finished {finished}."}
        return {"running": False, "output": "", "stage": "", "link": link,
                "error": f"The last fetch ({finished}) ended: {run.get('conclusion') or 'unknown'}. See it on GitHub."}


def _when(iso: Optional[str]) -> str:
    if not iso:
        return "recently"
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%b %-d, %H:%M UTC")
    except ValueError:
        return iso
