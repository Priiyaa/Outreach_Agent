# Outreach Agent

A job board for international students looking for early-career tech roles in the US. Every day it reads about 200,000
postings straight from ~1,450 company career sites, keeps the fresh US tech roles, labels each one (experience level,
visa sponsorship, real tech role or not), and ranks them against your resume, with the reasons shown. You track what
you apply to, and it drafts a LinkedIn note or email for any job, from your resume.

**Live:** https://outreach-agent-puce.vercel.app

![CI](https://github.com/Priiyaa/Outreach_Agent/actions/workflows/ci.yml/badge.svg)

## What it does

| Without signing in | Signed in |
|---|---|
| Browse US tech jobs posted in the last 7 days, newest first | Matches ranked 0-100 against your resume, with reasons ("you have 10 of 16 skills it names", "sponsors visas") |
| Search and filter by title, company, location, experience, sponsorship, YC startups | Jobs you can't realistically get are hidden: too senior (including company level numbers such as "Engineer 5"), no visa sponsorship, a spoken language you don't list |
| Download the list as CSV | Your own tracking: saved / applied / skipped, notes, your sponsorship answers |
| | Companies you applied to are checked on every fetch; their new roles are listed with full tracking |
| | Draft a LinkedIn note (300 characters) or an email for any job, from your resume; open it in Gmail and send it yourself |
| | Upload a resume (the PDF is never stored); review and edit the text drafts are written from |
| | Bring your own LLM key for drafts (Gemini, Claude, OpenAI or any OpenAI-compatible service), kept in your browser |
| | An optional daily email of new strong matches, to your own address |
| | See what is stored about you, and delete it all |

Nothing is ever sent on your behalf: drafts are copied or opened in your mail app, and there is no LinkedIn automation.

## How it works

```mermaid
flowchart LR
    A[~1,450 company boards<br/>Greenhouse, Lever, Ashby, Workday,<br/>SmartRecruiters, Workable + YC startups<br/>and curated new-grad lists] --> B[Keep fresh US tech roles<br/>7-day window]
    B --> C[Label each job<br/>rules first, Gemini for the unclear ones]
    C --> D[Group the same role<br/>posted in several cities]
    D --> E[Rank against each<br/>person's profile]
    E --> F[(Neon Postgres)]
    F --> G[FastAPI on Render]
    G --> H[Next.js board on Vercel]
    I[GitHub Actions<br/>twice a day] --> A
```

- **Sources:** company boards are read through their public JSON APIs, not by scraping pages. Workday's career sites
  are read through the endpoint the page itself calls, filtered to the US; descriptions are fetched only for postings
  recent enough to keep. Boards are found automatically from job links (`discover`) and from YC's company list
  (`discover-yc`).
- **Storage:** only fresh US tech roles are stored; untracked jobs are deleted after 7 days, so the database stays at
  about 40 MB on Neon's free plan. Jobs anyone saved, applied to or labelled are kept.
- **Labels:** regex rules settle experience level, sponsorship, US location and "is this a tech role" for most jobs,
  free and explainably. Only the uncertain ones go to Gemini (free tier), 10 postings per request, cached by a hash of
  the text so nothing is asked twice.
- **Ranking:** eligibility rules first (seniority, years asked, sponsorship, language), then a 0-100 score from role
  fit, skill overlap, seniority, sponsorship, freshness and location, with penalties for PhD requirements and skill
  gaps. Every score carries its reasons. A `tune` command checks the ranking against your 👍/👎 labels with
  cross-validation.
- **Drafts:** one LLM request per draft, written only from facts in your resume, checked for placeholders, length
  and stock phrases, and rewritten once if it breaks a rule.

## Stack

| Layer | Choice |
|---|---|
| Backend | Python, FastAPI, Pydantic, SQLAlchemy 2 with hand-written SQL, Alembic (13 migrations), pypdf |
| Data | SQLite locally, Neon Postgres in production |
| Sign-in | Neon Auth (Managed Better Auth); the API verifies its EdDSA tokens |
| LLM | Gemini Flash-Lite for classification; drafts with Gemini or your own Claude/OpenAI key (Anthropic SDK for Claude) |
| Frontend | Next.js 16, React 19, TypeScript, Tailwind, TanStack Query; API types generated from the OpenAPI spec |
| Hosting | Vercel (board), Render (API, Docker), Neon (database), GitHub Actions (fetch twice a day, CI) |
| Quality | pytest (215 tests, including a real Postgres in CI), Vitest (44), ruff, ESLint, TypeScript, migration check |

## Privacy and security

- **Kept on the server, visible only to you:** your profile (skills and preferences), a record of each resume upload
  (file name, size, what was read), your tracking, labels, applied companies, saved drafts.
- **Kept only in your browser:** your resume's text and your own LLM key. Both are sent with a draft request, used for
  it, and never stored or logged on the server.
- **Never kept:** the resume PDF.
- **Delete my data** on the Profile page removes everything stored for you.
- No secrets are in this repository; they live in each host's settings. User-supplied LLM addresses must be public
  `https`, so a draft request can't reach the server's own network.

## Run it locally

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend
alembic upgrade head                 # create or upgrade the database (a SQLite file by default)
python -m app.cli fetch              # download, label and rank jobs (15-35 minutes the first time)
uvicorn app.main:app --port 8000     # API at http://localhost:8000, interactive docs at /docs
```

Board, in a second terminal:

```bash
cd frontend && npm install && npx next dev -p 3100   # http://localhost:3100
```

Without sign-in settings the board runs as one person's board, with an optional access code (`WRITE_TOKEN`) for
editing. Tests: `pytest` in `backend/` (set `TEST_DATABASE_URL` to include the Postgres tests), `npx vitest run` in
`frontend/`.

## Configuration

**API (Render or `backend/.env`)**

| Setting | What it does |
|---|---|
| `DATABASE_URL` | Postgres (`postgresql+psycopg2://...`); unset = local SQLite |
| `CORS_ORIGINS` | The board's address, e.g. `https://your-board.vercel.app` (a plain URL, a comma list or JSON) |
| `NEON_AUTH_JWKS_URL`, `OWNER_EMAIL` | Turn on sign-in; `OWNER_EMAIL`'s account owns the board's data and can fetch |
| `WRITE_TOKEN` | Access code for editing on a one-person board (no sign-in) |
| `ALLOW_FETCH` | `false` where the server sleeps; the scheduled job fetches instead |
| `GITHUB_FETCH_TOKEN`, `GITHUB_REPO` | Optional: the board's Fetch button starts the GitHub Actions fetch |
| `GEMINI_API_KEY` | Optional: the owner's drafts and the classifier's second opinion |
| `RESUME_TEXT_ON_SERVER` | `true` (default): the owner's resume text is kept for drafts; everyone else's stays in their browser |

**Board (Vercel):** `NEXT_PUBLIC_API_URL`, and for sign-in `NEON_AUTH_BASE_URL` and `NEON_AUTH_COOKIE_SECRET`.

**Scheduled fetch (GitHub repository secrets):** `DATABASE_URL`, optional `GEMINI_API_KEY`, and for the daily email
`SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD`, `DIGEST_FROM`, `BOARD_URL`.

Step by step: [DEPLOY.md](DEPLOY.md).

## Commands

Run from `backend/` as `python -m app.cli <command>`.

| Command | What it does |
|---|---|
| `fetch` | Download every board, keep fresh US tech roles, clean up, label, rank, then the Gemini check |
| `classify [--all]` | Re-label stored jobs and re-rank |
| `match --top N` | Re-rank every profile and print the top N |
| `digest` | Send the daily email to everyone who turned it on (once a day each, never empty) |
| `discover` | Add the company boards found in saved job links |
| `discover-yc` | Find the job boards of hiring YC startups |
| `tune [--apply]` | Check the ranking against your good/bad labels; suggest (or save) better weights |
| `prune [--dry-run]` | Delete closed and old untracked jobs |
| `check` | Test each board without saving anything |
| `sample`, `eval` | Draw 200 jobs to hand-label, then measure the tech-role labels' precision and recall |
| `copy-db --to URL` | Copy the local data into Postgres and verify the row counts |

## Project layout

```
backend/
  app/api/        HTTP layer: routes, request/response schemas, sign-in (auth.py)
  app/services/   classify, match, outreach drafts, resume, watch list, digest, storage, duplicates, tune
  app/sources/    one adapter per job source
  app/db/         tables (models.py) and all SQL (repository.py)
  alembic/        database migrations
  config/         fetch targets, company level ladders, classifier settings
  tests/          pytest, no internet needed
frontend/
  src/app/        pages: jobs, applied companies, profile, sign-in; /api/auth proxy for Neon Auth
  src/components/ job table, filters, outreach panel, profile cards
  src/lib/        API client (types generated from the backend), sign-in, browser storage
.github/workflows fetch.yml (twice a day), ci.yml (lint, tests with Postgres, migration check, build)
```

Layers only depend downward (`api` to `services` to `db`), so the same logic serves the API and the command line.

## Limits and next steps

- The tech-role labels are spot-checked, not yet measured against hand labels (`sample` / `eval` are ready).
- Match weights are hand-set until there are enough good/bad labels for `tune`.
- A full fetch takes 12-18 minutes on GitHub's runners; GitHub starts scheduled runs late.
- Some career sites can't be read (company-hosted pages, YC's own job board).
## Webiste
- Profile Page
<img width="1142" height="756" alt="Screenshot 2026-12-02 at 11 57 03 PM" src="https://github.com/user-attachments/assets/370cdc73-fc36-4d78-b134-63e00884197b" />

- Applied Job Section

<img width="1438" height="591" alt="Screenshot 2026-12-02 at 11 56 07 PM" src="https://github.com/user-attachments/assets/0e1a309c-3e1c-498d-9564-6f25a624255d" />

- Dashboard
  
<img width="1438" height="750" alt="Screenshot 2026-12-02 at 11 55 53 PM" src="https://github.com/user-attachments/assets/02d9a3db-3df4-48ea-92a5-bf2601ce27a4" />

- Linkedin/email reach out generator
  
<img width="1438" height="750" alt="Screenshot 2026-12-02 at 11 55 33 PM" src="https://github.com/user-attachments/assets/a7114978-81df-4d15-a8c5-456583099670" />
