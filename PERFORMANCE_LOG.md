# Performance log

What the board's latency is, where the time goes, and what changed it. The numbers come from two scripts:

| Script | What it measures |
|---|---|
| `python3 latency_outreach.py <api-url> -n 100` | P50/P95/max of the API endpoints the board calls, one request at a time, from your machine. Read-only. |
| `cd backend && python scripts/db_breakdown.py --env ../.env.render` | One job list request split into steps (connect, network round trip, database time, whole request) against a real database, on a read-only connection. |
| `cd backend && python -m app.cli latency --fake` | Labelling/scoring rules, the job list on the local database, and drafting (`--fake` = no model calls). |

Both of the first two append every run to the bottom of this file (date, git commit, full table). Percentiles are nearest-rank.

## Headline numbers (21 Dec 2026)

**Production, before the fix** (100 requests per endpoint, signed out, Render free tier + Neon, timed from a Mac):

| Endpoint | P50 | P95 |
|---|---|---|
| health (no database) | 78 ms | 102 ms |
| job list, 100 rows | 492–514 ms | 640–668 ms |

**Where the ~420 ms of the job list went:** network round trips to the database, not the database.

- Neon runs both queries in about **4 ms each** (EXPLAIN ANALYZE).
- One request made **8 round trips** to Neon but needed 2: each of its two queries took its own pooled connection, and each connection did a liveness check (`pool_pre_ping`), `BEGIN`, the query, then `ROLLBACK`.
- Neon is in AWS us-east-2 (Ohio). `render.yaml` sets no region, so the API most likely runs in Render's default region, Oregon (check in the Render dashboard). At about 50 ms per round trip, 8 trips ≈ 400 ms, which is what production shows.

**The fix (deployed 21 Dec 2026, commit `68756d4`):**

1. Reads use a separate connection pool that is in autocommit from the start, so there's no `BEGIN`/`ROLLBACK` around a single `SELECT`. (Switching an existing connection into autocommit per request cost about 2 extra round trips, which is why the pool is separate.)
2. The job list runs its counts query and its rows query on one connection, so the liveness check happens once instead of twice.

The result is 3 round trips per request instead of 8.

**Measured, same machine, same Neon database, deployed code vs the fix** (50 requests each, local API on a read-only connection):

| Job list | Before P50 | After P50 | Before P95 | After P95 |
|---|---|---|---|---|
| best match | 232 ms | 115 ms | 266 ms | 128 ms |
| newest | 232 ms | 114 ms | 254 ms | 129 ms |
| search "python" | 227 ms | 115 ms | 249 ms | 127 ms |

That's **about 2× faster (−50%)**, at ~23 ms per round trip from this Mac to Neon. The database part alone (`db_breakdown.py`) went from **225 ms to 104 ms P50**.

**Measured on production after the deploy** (100 requests per endpoint, signed out, same script and machine as the "before" run):

| Job list | P50 before | P50 after | P95 before | P95 after |
|---|---|---|---|---|
| best match | 496 ms | 295 ms | 668 ms | 452 ms |
| newest | 492 ms | 285 ms | 652 ms | 420 ms |
| search "python" | 514 ms | 281 ms | 640 ms | 424 ms |

That's **about 42% lower at P50 and about 33% lower at P95**. The network baseline (health) was slightly slower in the after run (87 ms vs 78 ms), so this isn't flattered by a quicker network. Taking out that baseline, the server-side part of a job list request went from about 420 ms to about 200 ms. This is one run each, under light traffic, from one machine.

**Next step, not done:** moving the Render service to Ohio, next to Neon, would cut each of the 3 remaining round trips to a few ms. Render can't change an existing service's region, so that means recreating the service.

**Not affected:** a visitor who arrives after Render's free tier has put the server to sleep still waits 30–60 s for it to wake. That wait is reported separately ("cold start") and kept out of every percentile here.

## Other numbers

- **Labelling one job** (experience, tech role, sponsorship, US location; rules only, no AI): P50 1.9 ms, P95 6.5 ms over 2,500 runs.
- **Scoring one job against a profile:** P50 under 0.1 ms, P95 22 ms (a few long descriptions).
- **Job list on local SQLite:** about 53 ms P50 (best match) and 78 ms (newest).
- **New database connection to Neon:** about 200 ms P50, up to 600 ms. That's why connections are pooled and reused.

## How to repeat

```
python3 latency_outreach.py https://outreach-api-vncl.onrender.com -n 100 --note "after deploy"
cd backend && source ../.venv/bin/activate && python scripts/db_breakdown.py --env ../.env.render --runs 50
```

## Runs

### 2026-12-21 · API latency · https://outreach-api-vncl.onrender.com · n=100 · production, before fix (transcribed)

Code: 19eff8f (deployed). Cold start: 0.2 s (the server was already awake), not in the table.

| endpoint | n | P50 | P95 | max | failed |
|---|---|---|---|---|---|
| health | 100 | 78 ms | 102 ms | 110 ms | 0 |
| meta (sign-in mode) | 100 | 79 ms | 102 ms | 318 ms | 0 |
| job list, best match | 100 | 496 ms | 668 ms | 785 ms | 0 |
| job list, newest | 100 | 492 ms | 652 ms | 813 ms | 0 |
| job list, search 'python' | 100 | 514 ms | 640 ms | 710 ms | 0 |
| universities & government* | 100 | 486 ms | 623 ms | 927 ms | 0 |

\* Not deployed yet: production ignores the filter, so this row is the plain job list.

### 2026-12-21 · API latency · local API on Neon (read-only) · n=50 · before vs after (transcribed)

Two rounds, alternating. Round 1:

| endpoint | before P50 | before P95 | after P50 | after P95 |
|---|---|---|---|---|
| job list, best match | 232 ms | 266 ms | 115 ms | 128 ms |
| job list, newest | 232 ms | 254 ms | 114 ms | 129 ms |
| job list, search 'python' | 227 ms | 249 ms | 115 ms | 127 ms |
| universities & government | 227 ms | 251 ms | 104 ms | 117 ms |

Round 2 (a noisier network for both):

| endpoint | before P50 | before P95 | after P50 | after P95 |
|---|---|---|---|---|
| job list, best match | 232 ms | 324 ms | 163 ms | 265 ms |
| job list, newest | 236 ms | 406 ms | 133 ms | 217 ms |
| job list, search 'python' | 235 ms | 357 ms | 167 ms | 265 ms |
| universities & government | 236 ms | 380 ms | 110 ms | 200 ms |

### 2026-12-21 · round-trip experiments · Neon us-east-2 (transcribed)

40–50 runs each, from this Mac (~23 ms per round trip):

| variant | P50 | round trips |
|---|---|---|
| SELECT 1, pooled, pre-ping, in a transaction | 108 ms | 4 (ping, BEGIN, query, ROLLBACK) |
| SELECT 1, pooled, no pre-ping, in a transaction | 81 ms | 3 |
| SELECT 1, autocommit switched per connection | 95 ms | 4 (switching costs ~2) |
| SELECT 1, autocommit pool, pre-ping | 53 ms | 2 |
| job list queries: 2 connections, transactions (deployed) | 218 ms | 8 |
| job list queries: 1 connection, autocommit, pre-ping (the fix) | 97 ms | 3 |
| job list queries: 1 connection, autocommit, no pre-ping | 71 ms | 2 |

Pre-ping was kept: Neon suspends idle computes and drops their connections, and the check costs one round trip but avoids an error on the first request after that.

### 2026-12-21 · rules and local job list · local SQLite · `app.cli latency --fake` (transcribed)

| step | n | P50 | P95 |
|---|---|---|---|
| rules: label one job | 2500 | 1.9 ms | 6.5 ms |
| rules: score one job | 2500 | 0.0 ms | 22.2 ms |
| api: job list, best match | 30 | 52.7 ms | 56.2 ms |
| api: job list, newest | 30 | 77.7 ms | 81.7 ms |
| api: universities & government | 30 | 15.9 ms | 17.7 ms |

### 2026-12-22 04:03 UTC · database breakdown · Neon us-east-2 · runs=50 · before vs after the round-trip fix

Code: 19eff8f + local changes. Read-only connection, timed from the machine running the script.

| step | n | P50 | P95 | round trips |
|---|---|---|---|---|
| connect (new connection) | 10 | 180.1 ms | 478.9 ms |  |
| round trip (SELECT 1) | 50 | 26.7 ms | 32.9 ms |  |
| server time: counts (job_stats) | 50 | 3.7 ms | 3.9 ms |  |
| server time: 100 rows (query_jobs) | 50 | 2.8 ms | 3.0 ms |  |
| query, timed: counts (job_stats) | 50 | 37.9 ms | 44.4 ms |  |
| query, timed: 100 rows (query_jobs) | 50 | 37.5 ms | 42.1 ms |  |
| before: 2 connections, BEGIN/ROLLBACK | 50 | 232.6 ms | 254.4 ms | 2 queries + 2 pre-pings + 2 BEGIN + 2 ROLLBACK |
| after: 1 connection, autocommit | 50 | 105.8 ms | 119.6 ms | 2 queries + 1 pre-ping |

### 2026-12-22 04:18 UTC · API latency · https://outreach-api-vncl.onrender.com · n=100 · production, after round-trip fix (68756d4)

Code: 68756d4 + local changes. Cold start: 0.4 s (the server was already awake), not in the table.

| endpoint | n | P50 | P95 | max | failed |
|---|---|---|---|---|---|
| health | 100 | 87 ms | 104 ms | 111 ms | 0 |
| meta (sign-in mode) | 100 | 88 ms | 100 ms | 116 ms | 0 |
| job list, best match | 100 | 295 ms | 452 ms | 501 ms | 0 |
| job list, newest | 100 | 285 ms | 420 ms | 502 ms | 0 |
| job list, search 'python' | 100 | 281 ms | 424 ms | 648 ms | 0 |
| universities & government | 100 | 285 ms | 433 ms | 616 ms | 0 |

### 2026-12-29 · pre-push check · deployed code (1537bbc) vs local changes · same data, read-only

What changed in this batch: job list hides list-site rows (a subquery on saved/applied), bigger sponsorship and
years rules, degree-aware years, a token retry on 401. Both copies of the API ran side by side on this Mac against
the production Neon database (read-only connection, one-person mode so the owner's scores are used), two rounds,
alternating, 50 requests per endpoint per round.

**API, through the network (P50 / P95)**

| endpoint | before r1 | after r1 | before r2 | after r2 |
|---|---|---|---|---|
| job list, best match | 119 / 131 ms | 113 / 126 ms | 117 / 134 ms | 109 / 124 ms |
| job list, newest | 123 / 149 ms | 120 / 135 ms | 121 / 132 ms | 119 / 152 ms |
| job list, search 'python' | 118 / 140 ms | 111 / 185 ms | 118 / 132 ms | 109 / 135 ms |
| universities & government | 98 / 119 ms | 98 / 154 ms | 100 / 113 ms | 100 / 113 ms |

Same within noise (−2 to −8 ms at P50). The P95 spikes in "after r1" did not repeat in round 2: network.

**Inside the database** (`scripts/db_breakdown.py`, 50 runs each, server time from EXPLAIN ANALYZE)

| step | before P50 / P95 | after P50 / P95 |
|---|---|---|
| server time: counts (job_stats) | 3.4 / 3.7 ms | 1.4 / 1.5 ms |
| server time: 100 rows (query_jobs) | 5.1 / 5.4 ms | 2.6 / 2.8 ms |
| query, timed: counts | 38.6 / 53.2 ms | 36.0 / 42.2 ms |
| query, timed: 100 rows | 44.9 / 66.5 ms | 37.5 / 45.7 ms |

Faster, not slower: hiding the list-site rows leaves fewer rows to count and sort, which outweighs the extra subquery.
Network round trips (~35 ms each from this Mac) still dominate.

**Rules** (`app.cli latency --fake`, same local SQLite snapshot, 2,500 jobs, three runs each)

| step | before P50 / P95 | after P50 / P95 |
|---|---|---|
| label one job | 0.7 / 6.5–6.6 ms | 0.8–0.9 / 8.8–9.1 ms |
| score one job | 0.0 / 15.8 ms | 0.0 / 18.1 ms |
| job list on SQLite, best match | 36.6 / 38.4 ms | 35.3 / 57.6 ms |

Labelling is about +0.1 ms at P50 and +2.5 ms at P95 per job (longer regexes). It runs in the scheduled fetch, not
when someone opens the board: a full re-label of ~4,400 jobs is a few seconds either way.

**Verdict:** no latency regression for visitors; the database part is about 2× quicker.
