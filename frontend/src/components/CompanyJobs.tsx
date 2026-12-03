"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api, type DraftKind, type Job } from "@/lib/api";
import { DEFAULT_FILTERS } from "@/lib/filters";
import { useJobEditing, type Notice } from "@/lib/useJobEditing";
import JobsTable from "./JobsTable";
import OutreachPanel from "./OutreachPanel";

const WEEK = 7;

/** One company's matching roles posted this week, in any status, as the same table the Jobs page uses: status and
 * sponsorship tracking, notes, good/bad labels, LinkedIn note and email drafts. */
export default function CompanyJobs({ companyKey, company }: { companyKey: string; company: string }) {
  const filters = { ...DEFAULT_FILTERS, company: companyKey, sinceDays: WEEK, status: [] as string[] };
  const meta = useQuery({ queryKey: ["meta"], queryFn: api.meta, staleTime: Infinity });
  const jobs = useQuery({ queryKey: ["jobs", "company", companyKey], queryFn: () => api.jobs(filters, 100, 0) });
  const [notice, setNotice] = useState<Notice>(null);
  const { edits, draft, saveNow, labelJob } = useJobEditing(setNotice);
  const [outreach, setOutreach] = useState<{ job: Job; kind: DraftKind } | null>(null);

  if (jobs.isLoading) return <p className="px-1 py-2 text-sm text-zinc-500">Loading {company}&rsquo;s roles…</p>;
  if (jobs.isError)
    return (
      <p role="alert">
        Could not load {company}&rsquo;s roles: {jobs.error.message}
      </p>
    );
  const rows = jobs.data?.rows ?? [];
  if (rows.length === 0) {
    return <p className="px-1 py-2 text-sm text-zinc-500">No matching roles posted at {company} this week.</p>;
  }

  return (
    <div className="space-y-2" aria-label={`Roles at ${company} this week`}>
      {notice && (
        <p
          role="status"
          className={`rounded-md px-3 py-1.5 text-sm ${notice.ok ? "bg-green-100 dark:bg-green-950/40" : "bg-red-100 dark:bg-red-950/40"}`}
        >
          {notice.text}
        </p>
      )}
      <JobsTable
        rows={rows}
        meta={meta.data}
        edits={edits}
        onSave={saveNow}
        onDraft={draft}
        onLabel={labelJob}
        onOutreach={(job, kind) => setOutreach({ job, kind })}
      />
      {outreach && (
        <OutreachPanel
          key={outreach.job.id}
          job={outreach.job}
          kind={outreach.kind}
          onKind={(kind) => setOutreach({ ...outreach, kind })}
          onClose={() => setOutreach(null)}
        />
      )}
    </div>
  );
}
