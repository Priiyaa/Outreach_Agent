"""The daily digest email: new strong matches since your last one, for people who turned it on.

It is opt-in per person (the Profile page), goes only to that person's own address, and is never sent empty. It runs
after the morning fetch (`python -m app.cli digest`), at most once a day per person, over SMTP: a Gmail app password
works, or any mail service's SMTP login.
"""
from __future__ import annotations

import html
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Optional

MAX_JOBS = 15
MIN_GAP = timedelta(hours=20)  # "once a day", with room for the scheduled run starting late
FIRST_WINDOW = timedelta(days=1)  # the first email covers the last day


def new_matches(db, profile: str, since: datetime, min_score: int = 70, limit: int = MAX_JOBS) -> list[dict]:
    """Strong matches first seen since `since` that the person hasn't acted on, best first."""
    rows = db.query(
        "SELECT j.id, j.company, j.title, j.url, j.location, j.also_in, j.sponsorship, m.score, "
        "COALESCE(NULLIF(j.posted_at, ''), SUBSTR(j.first_seen, 1, 10)) AS posted, "
        "CASE WHEN EXISTS (SELECT 1 FROM watched_companies w WHERE w.profile = :p AND w.company_key = j.company_key) "
        "THEN 1 ELSE 0 END AS applied_company "
        "FROM job_matches m JOIN jobs j ON j.id = m.job_id "
        "LEFT JOIN user_job_state s ON s.job_id = j.id AND s.profile = :p "
        "WHERE m.profile = :p AND m.score >= :min AND j.closed_at IS NULL AND j.dup_of IS NULL "
        "AND COALESCE(s.status, 'new') = 'new' AND j.first_seen >= :since "
        "ORDER BY m.score DESC, j.first_seen DESC, j.id LIMIT :n",
        p=profile, min=int(min_score), since=since.isoformat(), n=int(limit))
    return [dict(r) for r in rows]


def compose(jobs: list[dict], board_url: str = "") -> tuple[str, str, str]:
    """(subject, plain text, HTML) for a digest of these jobs."""
    n = len(jobs)
    subject = f"{n} new job match{'es' if n != 1 else ''} for you" + (f": {jobs[0]['title']} at {jobs[0]['company']}" if jobs else "")
    lines, items = [], []
    for j in jobs:
        where = j["location"] or "Location not given"
        if j.get("also_in"):
            where += f" +{len(j['also_in'].split('; '))} more"
        tags = ["sponsors visas" if j.get("sponsorship") == "Yes" else "", "you applied here before" if j.get("applied_company") else ""]
        extra = " · ".join(t for t in tags if t)
        lines.append(f"{j['score']}  {j['title']} at {j['company']} ({where}{', ' + extra if extra else ''})\n    {j['url']}")
        items.append(
            f'<li style="margin:0 0 10px"><b>{j["score"]}</b> &nbsp;<a href="{html.escape(j["url"])}">{html.escape(j["title"])}</a>'
            f" at {html.escape(j['company'])}<br><span style=\"color:#666\">{html.escape(where)}"
            f"{' · ' + html.escape(extra) if extra else ''} · posted {html.escape(str(j.get('posted') or ''))}</span></li>")
    footer = ("You get this because you turned on the daily email on your job board. "
              "Turn it off on your Profile page" + (f": {board_url}/profile" if board_url else "") + ".")
    text = "New strong matches since your last email (score 70+ is a strong fit):\n\n" + "\n\n".join(lines) + f"\n\n{footer}\n"
    page = (f"<p>New strong matches since your last email:</p><ul style=\"padding-left:18px\">{''.join(items)}</ul>"
            + (f'<p><a href="{html.escape(board_url)}">Open the board</a></p>' if board_url else "")
            + f'<p style="color:#888;font-size:12px">{html.escape(footer)}</p>')
    return subject, text, page


def send(settings, to: str, subject: str, text: str, page: str, smtp_factory=smtplib.SMTP) -> None:
    message = EmailMessage()
    message["Subject"], message["From"], message["To"] = subject, settings.digest_from or settings.smtp_user, to
    message.set_content(text)
    message.add_alternative(page, subtype="html")
    with smtp_factory(settings.smtp_host, settings.smtp_port, timeout=30) as smtp:
        smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password or "")
        smtp.send_message(message)


def sending_ready(settings) -> bool:
    return bool(settings.smtp_host and (settings.digest_from or settings.smtp_user))


def run_digests(db, settings, now: Optional[datetime] = None, smtp_factory=smtplib.SMTP) -> dict:
    """Send each due digest. Returns counts: sent, empty (nothing new: not sent), waiting (sent within the day)."""
    now = now or datetime.now(timezone.utc)
    counts = {"sent": 0, "empty": 0, "waiting": 0, "failed": 0}
    for sub in db.digest_subscriptions():
        last = datetime.fromisoformat(sub["last_sent_at"]) if sub.get("last_sent_at") else None
        if last and now - last < MIN_GAP:
            counts["waiting"] += 1
            continue
        jobs = new_matches(db, sub["profile"], last or now - FIRST_WINDOW, sub["min_score"])
        if not jobs:
            counts["empty"] += 1
            continue
        try:
            send(settings, sub["email"], *compose(jobs, settings.board_url.rstrip("/")), smtp_factory=smtp_factory)
        except (smtplib.SMTPException, OSError):
            counts["failed"] += 1  # tried again on the next run
            continue
        db.mark_digest_sent(sub["profile"], now.isoformat())
        counts["sent"] += 1
    return counts
