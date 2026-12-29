# Eval log

How the labelling rules and the match ranking are checked before a change ships, and what each check found.
Latency for the same changes is in `PERFORMANCE_LOG.md`.

## How a rules change is checked

1. **Unit tests with real wording.** Every phrasing a fix is for goes into `backend/tests/` as the exact sentence from
   the posting, next to sentences that must *not* trigger it (e.g. "company-sponsored 401(k)", "Visa and Mastercard").
2. **Corpus diff, old rules vs new.** Both versions label every open job with a description (local database, the
   same rows for both). Every job whose answer changed is listed with the sentence that decided it, and each one is
   read. That measures the precision of the change, which a passing test suite can't.
3. **Ranking against your own verdicts.** Jobs you marked good or bad on the board are scored by both versions.
   Agreement is the share of (good, bad) pairs where the good job scores higher (AUC; 0.5 is a coin flip). The key
   regression check: no job you marked good may become hidden.
4. **Production data, read-only.** The new API runs against a read-only connection to the production database to see
   what the live board would show after the deploy.

## 2026-12-29 · sponsorship, years asked, US location · 1537bbc vs local changes

### 1. Unit tests

Backend 258 passed (6 skipped), frontend 54 passed. New tests cover 25 real "no sponsorship" sentences, 3 real "yes"
sentences, 5 look-alikes that must stay Unknown, the Cencora / Abbott / T-Mobile / Trace3 years lines, company and
benefits text, and the Slovakia location.

### 2. Corpus diff (2,278 open jobs with a description, from employers' own pages)

| rule | jobs changed | reviewed | wrong |
|---|---|---|---|
| sponsorship | 112 (94 Unknown→No, 16 Unknown→Yes, 2 Yes→No) | 112 | 0 |
| years asked (for a master's holder) | 95 on the first pass, 94 after the fix below | 95 | 2 found, both fixed |
| US location | 1 (Bratislava, Slovakia → not US) | 1 | 0 |

The review was done by reading each deciding sentence (by Claude, not a hand-labelled gold set), so treat "0 wrong" as
"none found on reading", not as a measured error rate.

Notes from the review:

- The two Yes→No are Render and ICF: "not eligible for **new** visa sponsorship", with transfers of existing visas
  possible. For a student on F-1/OPT, who needs a new H-1B, No is the right answer.
- Most years changes come from the degree ladder: with a master's, "Bachelors + 7 years, Masters + 4, PhD + 1" (Cisco)
  is 4, not 1. The rest come from "N+ years, including M+ years with X", which is now N, not M (Cencora 5, not 2).

**Regressions the eval caught (fixed before this entry):**

1. **Abbott**, "4+ years' experience (including internships) or 2+ years of experience and Master's degree": the new
   "including" rule cut the line and lost the master's path (read 4, should be 2). This hid two jobs you had marked
   good. Fix: "including" only narrows when a number follows it.
2. **T-Mobile**, "Bachelor's Degree plus 7 years … OR Advanced degree with 5 years": that fix let "with 5 years" count
   as narrowing (read 7, should be 5). Fix: a line that offers an "or" path keeps all its numbers.

**Known gaps (not fixed):**

- Walmart: a degree ladder that lists PhD and master's paths but puts the bachelor's path on another line reads 12;
  the bachelor's option is 5. No effect for this profile (both are above 2) but wrong in principle.
- Years on **separate bullet lines** still take the smallest ("5+ years of software engineering" and "2+ years with
  GenAI" as two bullets read 2). Separate bullets are often unrelated asks, so taking the largest would hide too much.
- Sponsorship is pattern matching: new wordings will keep slipping through. The audit query (Unknown rows whose text
  mentions visa and sponsor) is the way to find them; 35 such rows were left after this batch, most of them Clera's
  "visa sponsorship policy was not provided" (correctly Unknown).

### 3. Ranking against your verdicts (29 jobs marked good or bad on the board)

| | before | after |
|---|---|---|
| labelled jobs hidden as not a fit | 12 | 15 |
| of those, jobs you marked **good** | 2 | 2 (the same two: Atlas asks 3 yrs; Capital One "AI Engineer 4" is a level-4 title) |
| of those, jobs you marked **bad** | 10 | 13 (+ Cencora 5 yrs, Cisco 4 yrs, Clera 5 yrs) |
| agreement (AUC) on the rest | 0.45 (12 good × 5 bad) | 0.75 (12 good × 2 bad) |
| precision in the top 10 | 0.8 | 0.9 |

Too few labels to trust the AUC on its own (24 pairs after; the tuner wants 20+ labels with 5 of each kind still
shown). The robust result is the first two rows: the three "bad" jobs that were hidden all ask more years than the
profile allows, and no job marked good became hidden. (The two good-but-hidden jobs predate this change; they show
that your 2-year limit and the level-4 rule also hide some jobs you'd want, which is worth a separate look.) Marking more jobs good or bad on the board makes this check stronger.

### 4. Production data, read-only

On the production database, Best match for the owner's profile drops from **876 to 60 jobs** with the new code.
That is the official-pages-only rule hiding the Jobright/Simplify rows before production has fetched the 101 boards
found for those companies. So a deploy must be followed straight away by a fetch (which also runs `discover`) and a
one-time re-label of existing jobs; otherwise the board is nearly empty until the next scheduled fetch.
