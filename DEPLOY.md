# Deploying (all free tiers)

```
Vercel (React app)  ──►  Render (FastAPI)  ──►  Postgres (Neon or Supabase)
                                                      ▲
GitHub Actions (daily fetch + classify) ──────────────┘
```

Free-tier limits change, so check each provider's current page before relying on a number here.
Steps marked **YOU** need your accounts or secrets; everything else is already in the repo.

## 0. Put the code on GitHub (YOU)

The code is committed locally on `main`. `.gitignore` keeps `.env`, `node_modules`, your profile and the local
database out. Create an empty GitHub repo (no README), then:

```bash
git remote add origin https://github.com/<you>/outreach-agent.git && git push -u origin main
```
A public repo gets free Actions minutes and shows up on your resume; nothing secret is in it.

## 1. Database (YOU)

Create a free Postgres project on **Neon** (works over IPv4, wakes on demand) or **Supabase**
(use the *pooler* connection string, not the direct one: the direct host is IPv6-only and Render and
GitHub Actions cannot reach it). Copy the connection string and change its start to `postgresql+psycopg2://`
and make sure it ends with `?sslmode=require`:

```
postgresql+psycopg2://USER:PASSWORD@HOST/DBNAME?sslmode=require
```

## 2. Create the tables and copy your data

```bash
cd backend
export DATABASE_URL="postgresql+psycopg2://..."        # the string from step 1
alembic upgrade head                                    # creates the tables
python -m app.cli copy-db --to "$DATABASE_URL"          # copies the local SQLite data, then verifies row counts
```
`copy-db` refuses a database that already has rows, so running it twice cannot duplicate anything.
The copy takes seconds.

**Size.** The free databases hold about 500 MB. Only fresh US tech roles are stored and untracked jobs are deleted
after 7 days, so a full database stays around 40 MB. To slim an older local database before copying, run
`python -m app.cli prune --full --vacuum`. Check the hosted size after the copy:
```sql
SELECT pg_size_pretty(pg_database_size(current_database()));
```

## 3. API on Render (YOU)

1. Render dashboard, **New > Blueprint**, pick the repo. It reads `render.yaml`.
2. Fill the secrets it asks for:
   - `DATABASE_URL`: the string from step 1
   - `WRITE_TOKEN`: a long random string. This is the access code people type to unlock editing. Without it anyone with the link can edit.
   - `CORS_ORIGINS`: leave a placeholder for now, set it in step 4 (a JSON list, e.g. `["https://your-app.vercel.app"]`)
   - `PROFILE_YAML`: optional. The easier route is the board's **Profile** page: upload a resume, review, save. That
     profile is stored in the database and wins over `PROFILE_YAML`. Use this variable only to start from your
     `backend/config/profile.yaml` (not committed, because it describes you). Resume files are never stored.
3. Deploy. Check `https://<your-service>.onrender.com/api/health` returns `{"status":"ok"}`, and `/docs` shows the API.

The container runs `alembic upgrade head` on every start, so schema changes apply themselves.

## 4. Frontend on Vercel (YOU)

1. Vercel, **Add New > Project**, pick the repo, and set **Root Directory** to `frontend`.
2. Add the environment variable `NEXT_PUBLIC_API_URL` = your Render URL (no trailing slash).
3. Deploy, then go back to Render and set `CORS_ORIGINS` to `["https://<your-project>.vercel.app"]`, and redeploy the API.

## 5. Daily fetch on GitHub Actions (YOU)

Repo **Settings > Secrets and variables > Actions**, add `DATABASE_URL` (the same string).
Optionally `GEMINI_API_KEY` and `PROFILE_YAML` (same text as on Render). Each run re-ranks jobs
for the profile saved on the board, or `PROFILE_YAML` when none is saved. Then **Actions > Daily fetch > Run workflow** to test it once.
After that it runs twice a day, at 11:17 and 23:17 UTC (edit the cron in `.github/workflows/fetch.yml`).

## 6. Check it works

- Open the Vercel URL: jobs load (the first request after idle can take up to a minute while Render wakes).
- Click **Unlock editing**, enter your `WRITE_TOKEN`, change a status, press Save, reload: it stuck.
- The Actions run is green and `python -m app.cli stats` in its log shows the job counts.

## 7. Sign-in (optional)

Without these settings the site is one person's board, with the access code (`WRITE_TOKEN`) for editing. With them,
anyone can browse the last week's US tech jobs, and people who sign in get their own profile, tracking and drafts.

1. In the Neon console, the project's **Auth** page (or `neon.ts` with `auth: true` and `neon deploy`) gives the Auth
   URL and JWKS URL. Allow the board's address: `npx neon@latest neon-auth domain add https://<your-project>.vercel.app`.
2. **Render:** `NEON_AUTH_JWKS_URL` (the JWKS URL) and `OWNER_EMAIL` (the email you will sign in with; that account
   keeps the board's existing data and is the only one that can fetch).
3. **Vercel:** `NEON_AUTH_BASE_URL` (the Auth URL), `NEON_AUTH_COOKIE_SECRET` (`openssl rand -base64 32`), optionally
   `NEXT_PUBLIC_SIGN_IN=true`. Redeploy. The board also switches to sign-in on its own when the API is in sign-in mode.
4. Open the site, **Sign in**, create your account with `OWNER_EMAIL`.

Google sign-in uses Neon's shared development credentials until you add your own Google OAuth app in Neon Auth.

## 8. Optional extras

- **Fetch button on the live site:** on Render, `GITHUB_FETCH_TOKEN` (a fine-grained token for this repository only,
  with "Actions: read and write") and `GITHUB_REPO` (`owner/name`). The button then starts the GitHub Actions fetch.
- **Daily email of new matches:** GitHub repository secrets `SMTP_HOST` (e.g. `smtp.gmail.com`), `SMTP_USER`,
  `SMTP_PASSWORD` (a Gmail app password), optional `DIGEST_FROM`, and `BOARD_URL`. People turn it on from their
  Profile page; it is sent after the morning fetch, once a day, never empty.
- **Drafting with the board's own key:** `GEMINI_API_KEY` on Render (the owner's drafts; everyone else brings a key).

## Known limits

- **Without sign-in, one shared board.** Everyone with the access code edits the same tracking; turn on sign-in (step 7)
  for per-person data.
- **Cold starts.** Render's free API sleeps when idle.
- **One match profile.** "Best match" ranks jobs for a single profile (set on the Profile page). Scores for several
  people need user accounts; the `job_matches` table is already keyed by profile. Saving re-ranks every job in about
  10 s locally; expect longer on Render's free CPU.
- **Postgres is first exercised in CI.** The tests in `backend/tests/test_postgres.py` run against a real Postgres
  service in GitHub Actions. They cannot run on the machine this was written on, so watch the first CI run.
