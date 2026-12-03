"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "@/lib/api";
import { setLLM, setResumeText } from "@/lib/browserStore";

/** What the board keeps about you, and a way to delete it all. */
export default function YourDataCard() {
  const queryClient = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const remove = useMutation({
    mutationFn: api.deleteMyData,
    onSuccess: (res) => {
      setResumeText(null); // what this browser kept for you goes too
      setLLM(null);
      setConfirming(false);
      setDone(`Deleted ${res.deleted.toLocaleString()} records. Your board is empty again; jobs themselves are shared and stay.`);
      queryClient.invalidateQueries();
    },
  });

  return (
    <section className="space-y-3 rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
      <h2 className="font-semibold">Your data</h2>
      <ul className="list-disc space-y-1 pl-5 text-sm text-zinc-600 dark:text-zinc-400">
        <li>
          <strong>Kept on the server, visible only to you:</strong> your profile (skills, preferences), a record of each resume
          upload (file name, size, what was read), your job statuses, notes and sponsorship answers, good/bad labels, companies
          you applied to, and saved drafts.
        </li>
        <li>
          <strong>Kept only in this browser:</strong> your resume&rsquo;s text (used to write drafts) and your own AI key, if you
          added one.
        </li>
        <li>
          <strong>Never kept:</strong> the resume PDF itself.
        </li>
      </ul>
      {done && (
        <p role="status" className="rounded-md bg-green-100 px-3 py-2 text-sm dark:bg-green-950/40">
          {done}
        </p>
      )}
      {remove.isError && (
        <p role="alert" className="rounded-md bg-red-100 px-3 py-2 text-sm dark:bg-red-950/40">
          Nothing deleted: {remove.error.message}
        </p>
      )}
      {confirming ? (
        <div className="flex flex-wrap items-center gap-3 rounded-lg bg-red-50 p-3 text-sm dark:bg-red-950/30">
          <span>Delete everything above for good? This can&rsquo;t be undone.</span>
          <button
            onClick={() => remove.mutate()}
            disabled={remove.isPending}
            className="rounded-md bg-red-600 px-3 py-1.5 font-medium text-white hover:bg-red-700 disabled:opacity-50"
          >
            {remove.isPending ? "Deleting…" : "Yes, delete my data"}
          </button>
          <button onClick={() => setConfirming(false)} className="text-zinc-600 underline dark:text-zinc-400">
            Cancel
          </button>
        </div>
      ) : (
        <button
          onClick={() => {
            setDone(null);
            setConfirming(true);
          }}
          className="rounded-md border border-red-300 px-3 py-1.5 text-sm font-medium text-red-700 hover:bg-red-50 dark:border-red-900 dark:text-red-400 dark:hover:bg-red-950/30"
        >
          Delete my data
        </button>
      )}
    </section>
  );
}
