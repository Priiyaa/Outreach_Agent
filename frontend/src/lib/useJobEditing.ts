"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type Job, type JobEdit, type JobsPage } from "@/lib/api";

export type Notice = { ok: boolean; text: string } | null;

function dropSaved(edits: Record<string, JobEdit>, id: string, change: JobEdit): Record<string, JobEdit> {
  const left = { ...edits[id] } as Record<string, unknown>;
  for (const [key, value] of Object.entries(change)) if (left[key] === value) delete left[key];
  const next = { ...edits };
  if (Object.keys(left).length) next[id] = left as JobEdit;
  else delete next[id];
  return next;
}

/** Status, sponsorship and note edits that save as you make them, plus good/bad labels: the same behaviour wherever
 * a job table is shown (the Jobs page, a company on the Applied companies page). Rows already on screen are updated
 * in place instead of refetched, so a row doesn't jump or vanish under the cursor. */
export function useJobEditing(setNotice: (notice: Notice) => void) {
  const queryClient = useQueryClient();
  const [edits, setEdits] = useState<Record<string, JobEdit>>({});

  const patchRows = (id: string, change: Partial<Job>) =>
    queryClient.setQueriesData<JobsPage>(
      { queryKey: ["jobs"] },
      (old) => old && { ...old, rows: old.rows.map((r) => (r.id === id ? ({ ...r, ...change } as Job) : r)) },
    );

  const save = useMutation({
    mutationFn: ({ id, change }: { id: string; change: JobEdit }) => api.editJobs({ [id]: change }),
    onSuccess: (_res, { id, change }) => {
      patchRows(id, change as Partial<Job>);
      setEdits((prev) => dropSaved(prev, id, change));
      setNotice({ ok: true, text: "Saved." });
      if (change.status) queryClient.invalidateQueries({ queryKey: ["watched"] }); // applied/skipped counts change
    },
    onError: (err, { id, change }) => {
      setEdits((prev) => dropSaved(prev, id, change));
      setNotice({ ok: false, text: `Not saved: ${err.message}` });
    },
  });

  const label = useMutation({
    mutationFn: ({ id, value }: { id: string; value: "good" | "bad" | null }) => api.labelJob(id, value),
    onSuccess: (counts, { id, value }) => {
      patchRows(id, { match_label: value });
      const total = counts.good + counts.bad;
      const next =
        total < 20
          ? ` About ${20 - total} more (at least 5 of each) and the ranking can be tuned to you.`
          : " Enough to tune: run `python -m app.cli tune`.";
      setNotice({ ok: true, text: `Labels: ${counts.good} good, ${counts.bad} bad.${next}` });
    },
    onError: (err) => setNotice({ ok: false, text: `Label not saved: ${err.message}` }),
  });

  /** The note while you type (saved on blur or Enter). */
  const draft = (id: string, change: JobEdit) => setEdits((prev) => ({ ...prev, [id]: { ...prev[id], ...change } }));
  /** Save this change now (dropdowns, and the note when you leave the box). */
  const saveNow = (id: string, change: JobEdit) => {
    draft(id, change);
    save.mutate({ id, change });
  };
  const labelJob = (id: string, value: "good" | "bad" | null) => label.mutate({ id, value });

  return { edits, draft, saveNow, labelJob };
}
