"use client";

import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState, useSyncExternalStore } from "react";
import { api, type DraftKind, type Job } from "@/lib/api";
import { DEFAULT_FILTERS, PUBLIC_DAYS, type Filters, type Sector } from "@/lib/filters";
import { useDebounced } from "@/lib/useDebounced";
import { useJobEditing, type Notice } from "@/lib/useJobEditing";
import { useSignedIn } from "@/lib/auth/useSignedIn";
import Link from "next/link";
import FilterPanel from "./FilterPanel";
import JobsTable from "./JobsTable";
import OutreachPanel from "./OutreachPanel";

const PAGE_SIZE = 100;
const FILTERS_KEY = "show-filters";

// Whether the filter sidebar is open, remembered in this browser (open when storage is blocked).
const filterListeners = new Set<() => void>();
let memoryShown: boolean | null = null; // used when storage is blocked
function filtersShown(): boolean {
  if (memoryShown !== null) return memoryShown;
  try {
    const saved = window.localStorage.getItem(FILTERS_KEY);
    if (saved !== null) return saved !== "0";
  } catch {
    /* storage blocked: decide by screen size below */
  }
  // Not chosen yet: open beside the jobs on wide screens; closed on phones, where it would push the jobs off screen
  return window.matchMedia?.("(min-width: 768px)").matches ?? true;
}
function setFiltersShown(shown: boolean): void {
  try {
    window.localStorage.setItem(FILTERS_KEY, shown ? "1" : "0");
  } catch {
    /* not remembered, but still toggled below */
  }
  memoryShown = shown;
  filterListeners.forEach((notify) => notify());
}
const noSubscribe = () => () => {};
function subscribeFilters(callback: () => void): () => void {
  filterListeners.add(callback);
  return () => filterListeners.delete(callback);
}

const KINDS: { value: Sector; label: string }[] = [
  { value: "public", label: "All" },
  { value: "university", label: "Universities" },
  { value: "government", label: "Government" },
];

function PublicSectorIntro({ sector, onChange }: { sector: Sector; onChange: (sector: Sector) => void }) {
  return (
    <div className="space-y-3 rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm dark:border-emerald-900 dark:bg-emerald-950/30">
      <p>
        <span className="font-medium">Universities are exempt from the H-1B cap:</span> they can sponsor a visa at any
        time of year, with no lottery. Most government agencies don&rsquo;t sponsor, so check each posting.
      </p>
      <div role="group" aria-label="Kind of employer" className="flex gap-1">
        {KINDS.map((k) => (
          <button
            key={k.value}
            onClick={() => onChange(k.value)}
            aria-pressed={sector === k.value}
            className={`rounded-md px-3 py-1 ${
              sector === k.value
                ? "bg-emerald-700 text-white"
                : "border border-emerald-300 hover:bg-emerald-100 dark:border-emerald-800 dark:hover:bg-emerald-900/40"
            }`}
          >
            {k.label}
          </button>
        ))}
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number | undefined }) {
  return (
    <div className="rounded-lg border border-zinc-200 px-4 py-2 dark:border-zinc-800">
      <div className="text-xl font-semibold">
        {value === undefined ? (
          <span
            className="inline-block h-6 w-10 animate-pulse rounded bg-zinc-200 align-middle dark:bg-zinc-800"
            aria-label="Loading"
          />
        ) : (
          value.toLocaleString()
        )}
      </div>
      <div className="text-xs text-zinc-500">{label}</div>
    </div>
  );
}

/** The job board. `scope` "company" is the Jobs tab; "public" is the Universities & government tab, the same board
 * limited to universities and government employers, with a switch between the two kinds. */
export default function JobsView({ scope = "company" }: { scope?: "company" | "public" }) {
  const [outreach, setOutreach] = useState<{
    job: Job;
    kind: DraftKind;
  } | null>(null);
  const who = useSignedIn();
  const signedOut = who.enabled && !who.signedIn && !who.pending; // the public board: this week's jobs, read-only
  const me = useQuery({
    queryKey: ["me", who.email],
    queryFn: api.me,
    enabled: who.signedIn,
  });
  const isOwner = !who.enabled || Boolean(me.data?.is_owner);
  const queryClient = useQueryClient();
  const [chosen, setFilters] = useState<Filters>({
    ...DEFAULT_FILTERS,
    sector: scope,
  });
  // Signed out, the API shows the newest jobs from the last week: show the filters as they really apply, so the
  // panel, the banner and the rows agree.
  const filters: Filters = useMemo(
    () =>
      signedOut
        ? {
            ...chosen,
            sort: "newest",
            sinceDays: chosen.sinceDays > 0 ? chosen.sinceDays : PUBLIC_DAYS,
          }
        : chosen,
    [chosen, signedOut],
  );
  const [page, setPage] = useState(0);
  const [bulkValue, setBulkValue] = useState("Yes");
  const [notice, setNotice] = useState<Notice>(null);
  const { edits, draft, saveNow, labelJob } = useJobEditing(setNotice);

  // Text boxes are debounced so typing does not send a request per keystroke.
  const debounced = useDebounced(filters);
  const meta = useQuery({
    queryKey: ["meta"],
    queryFn: api.meta,
    staleTime: Infinity,
  });
  const jobs = useQuery({
    queryKey: ["jobs", debounced, page, who.email],
    queryFn: () => api.jobs(debounced, PAGE_SIZE, page * PAGE_SIZE),
    placeholderData: keepPreviousData,
  });

  const bulk = useMutation({
    mutationFn: () => api.bulkSponsorship(debounced, bulkValue),
    onSuccess: (res) => {
      setNotice({
        ok: true,
        text: `Set Sponsors? to ${bulkValue} for ${res.saved} jobs.`,
      });
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (err) => setNotice({ ok: false, text: err.message }),
  });

  const total = jobs.data?.stats.total ?? 0;
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const showFilters = useSyncExternalStore(subscribeFilters, filtersShown, () => true);
  // The server renders without /api/meta; the browser can have it before the page hydrates. Use it only once
  // hydrated, so the first browser render matches the server's HTML.
  const hydrated = useSyncExternalStore(
    noSubscribe,
    () => true,
    () => false,
  );
  const metaData = hydrated ? meta.data : undefined;

  const changeFilters = (next: Filters) => {
    setFilters(signedOut ? { ...next, sort: chosen.sort } : next); // keep the sort a person chose for after sign-in
    setPage(0);
  };
  return (
    <div className="space-y-3">
      <button
        onClick={() => setFiltersShown(!showFilters)}
        aria-expanded={showFilters}
        aria-controls="filter-panel"
        aria-label={showFilters ? "Hide filters" : "Show filters"}
        title={showFilters ? "Hide filters" : "Show filters"}
        className="rounded-md p-1.5 text-zinc-600 hover:bg-zinc-100 dark:text-zinc-300 dark:hover:bg-zinc-900"
      >
        <svg
          width="22"
          height="22"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          aria-hidden="true"
        >
          <path d="M4 6h16M4 12h16M4 18h16" />
        </svg>
      </button>
      <div className="flex flex-col gap-6 md:flex-row">
        {showFilters && (
          <div id="filter-panel" className="contents">
            <FilterPanel meta={metaData} filters={filters} onChange={changeFilters} personal={!signedOut} />
          </div>
        )}
        <section className="min-w-0 flex-1 space-y-4">
          {signedOut && (
            <p className="rounded-lg border border-blue-200 bg-blue-50 px-4 py-3 text-sm dark:border-blue-900 dark:bg-blue-950/30">
              You&rsquo;re seeing US tech jobs posted in the last {filters.sinceDays} days, newest first.{" "}
              <Link href="/sign-in" className="font-medium text-blue-700 underline dark:text-blue-400">
                Sign in
              </Link>{" "}
              to track jobs, upload your resume for matches ranked to you, and draft LinkedIn notes and emails.
            </p>
          )}
          {scope === "public" && (
            <PublicSectorIntro sector={filters.sector} onChange={(sector) => changeFilters({ ...filters, sector })} />
          )}
          <div className="flex flex-wrap gap-3">
            <Stat label="Jobs shown" value={jobs.data?.stats.total} />
            <Stat label="New grad" value={jobs.data?.stats.new_grad} />
            <Stat label="Sponsor: Yes" value={jobs.data?.stats.sponsor_yes} />
            {!signedOut && <Stat label="Not yet applied" value={jobs.data?.stats.not_applied} />}
          </div>

          <div className="flex flex-wrap items-center gap-3">
            <a
              href={api.csvUrl(debounced)}
              className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
            >
              Download filtered CSV
            </a>
            {isOwner && !signedOut && (
              <>
                <span className="flex-1" />
                <select
                  aria-label="Value for bulk sponsorship"
                  value={bulkValue}
                  onChange={(e) => setBulkValue(e.target.value)}
                  className="rounded border border-zinc-300 bg-transparent px-1.5 py-1 text-sm dark:border-zinc-700"
                >
                  {(meta.data?.sponsorship ?? ["Yes", "No", "Unknown"]).map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
                <button
                  onClick={() => {
                    if (
                      window.confirm(
                        `Set Sponsors? to '${bulkValue}' for all ${total.toLocaleString()} matching jobs? This locks them as manual.`,
                      )
                    )
                      bulk.mutate();
                  }}
                  disabled={total === 0 || bulk.isPending}
                  className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm hover:bg-zinc-100 disabled:opacity-50 dark:border-zinc-700 dark:hover:bg-zinc-900"
                >
                  Set Sponsors? for all matching
                </button>
              </>
            )}
          </div>

          {notice && (
            <p
              role="status"
              className={`rounded-md px-3 py-2 text-sm ${notice.ok ? "bg-green-100 dark:bg-green-950/40" : "bg-red-100 dark:bg-red-950/40"}`}
            >
              {notice.text}
            </p>
          )}
          {jobs.isError && (
            <p role="alert" className="rounded-md bg-red-100 px-3 py-2 text-sm dark:bg-red-950/40">
              Could not load jobs: {jobs.error.message}. Is the API running?
            </p>
          )}

          {jobs.isPending && !jobs.isError && (
            <p
              role="status"
              className="rounded-md bg-zinc-100 px-3 py-2 text-sm text-zinc-600 dark:bg-zinc-900 dark:text-zinc-300"
            >
              Loading jobs&hellip; The API runs on a free server that sleeps when no one is using it, so the first load
              can take up to a minute.
            </p>
          )}
          {jobs.data && jobs.data.rows.length === 0 ? (
            <p className="py-10 text-center text-zinc-500">
              No jobs match. Loosen the filters, or fetch new jobs if the database is empty.
            </p>
          ) : (
            <div className={jobs.isPlaceholderData ? "opacity-60 transition-opacity" : undefined}>
              <JobsTable
                rows={jobs.data?.rows ?? []}
                meta={meta.data}
                edits={edits}
                onSave={saveNow}
                onDraft={draft}
                onLabel={signedOut ? undefined : labelJob}
                onOutreach={signedOut ? undefined : (job, kind) => setOutreach({ job, kind })}
                readOnly={signedOut}
              />
            </div>
          )}
          {outreach && (
            <OutreachPanel
              key={outreach.job.id}
              job={outreach.job}
              kind={outreach.kind}
              onKind={(kind) => setOutreach({ ...outreach, kind })}
              onClose={() => setOutreach(null)}
            />
          )}

          <nav className="flex items-center justify-between text-sm" aria-label="Pagination">
            <button
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0}
              className="rounded-md border border-zinc-300 px-3 py-1 disabled:opacity-40 dark:border-zinc-700"
            >
              Previous
            </button>
            <span className="text-zinc-500">
              Page {page + 1} of {pages.toLocaleString()}
            </span>
            <button
              onClick={() => setPage((p) => Math.min(pages - 1, p + 1))}
              disabled={page >= pages - 1}
              className="rounded-md border border-zinc-300 px-3 py-1 disabled:opacity-40 dark:border-zinc-700"
            >
              Next
            </button>
          </nav>
        </section>
      </div>
    </div>
  );
}

/** Edits left once `change` is saved (or failed): a field the person has changed again since stays. */
