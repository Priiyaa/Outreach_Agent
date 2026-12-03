"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { api, type DigestSettings } from "@/lib/api";
import { useSignedIn } from "@/lib/auth/useSignedIn";

const field = "rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700";

/** Your daily email of new strong matches: on or off, where it goes, and a preview of the next one. */
export default function DigestCard() {
  const who = useSignedIn();
  const queryClient = useQueryClient();
  const state = useQuery({ queryKey: ["digest"], queryFn: api.digest });
  const [email, setEmail] = useState<string | null>(null);
  const [minScore, setMinScore] = useState<number | null>(null);
  const [showPreview, setShowPreview] = useState(false);
  const preview = useQuery({ queryKey: ["digestPreview"], queryFn: api.previewDigest, enabled: showPreview });
  const save = useMutation({
    mutationFn: (enabled: boolean) =>
      api.setDigest({ enabled, email: email ?? state.data?.email ?? "", min_score: minScore ?? state.data?.min_score ?? 70 }),
    onSuccess: (next: DigestSettings) => {
      queryClient.setQueryData(["digest"], next);
      setEmail(null);
    },
  });

  const d = state.data;
  if (!d) return null;
  const address = email ?? d.email;

  return (
    <section className="space-y-3 rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
      <div>
        <h2 className="font-semibold">Daily email</h2>
        <p className="mt-0.5 text-sm text-zinc-500">
          Once a day, after the morning fetch: new strong matches you haven&rsquo;t acted on yet, with links. Nothing is sent when
          there&rsquo;s nothing new.
        </p>
      </div>
      {!d.sending_ready && (
        <p className="rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
          Email sending isn&rsquo;t set up on this board yet, so nothing goes out even when this is on.
        </p>
      )}
      <div className="flex flex-wrap items-center gap-3 text-sm">
        {who.enabled ? (
          <span>
            Sent to <strong>{d.email}</strong>, the address you signed in with.
          </span>
        ) : (
          <label className="flex items-center gap-2">
            Send to
            <input
              aria-label="Email address for the daily email"
              type="email"
              className={field}
              value={address}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
        )}
        <label className="flex items-center gap-2">
          Matches scoring
          <select
            aria-label="Lowest match score in the daily email"
            className={field}
            value={minScore ?? d.min_score}
            onChange={(e) => setMinScore(Number(e.target.value))}
          >
            {[60, 70, 80].map((s) => (
              <option key={s} value={s}>
                {s}+
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button
          onClick={() => save.mutate(!d.enabled)}
          disabled={save.isPending}
          className={`rounded-md px-4 py-1.5 text-sm font-medium disabled:opacity-50 ${
            d.enabled
              ? "border border-zinc-300 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
              : "bg-blue-600 text-white hover:bg-blue-700"
          }`}
        >
          {d.enabled ? "Turn off the daily email" : "Turn on the daily email"}
        </button>
        {d.enabled && (minScore !== null || email !== null) && (
          <button onClick={() => save.mutate(true)} className="text-sm text-blue-700 underline dark:text-blue-400">
            Save changes
          </button>
        )}
        <button onClick={() => setShowPreview(!showPreview)} className="text-sm text-zinc-600 underline dark:text-zinc-400">
          {showPreview ? "Hide preview" : "Preview the next email"}
        </button>
        <span role="status" className="text-sm text-zinc-500">
          {d.enabled ? `On${d.last_sent_at ? `, last sent ${d.last_sent_at.slice(0, 10)}` : ", not sent yet"}.` : "Off."}
        </span>
      </div>
      {save.isError && (
        <p role="alert" className="rounded-md bg-red-100 px-3 py-2 text-sm dark:bg-red-950/40">
          Not saved: {save.error.message}
        </p>
      )}
      {showPreview && preview.data && (
        <div className="rounded-lg bg-zinc-50 p-3 text-sm dark:bg-zinc-900/60">
          {preview.data.jobs === 0 ? (
            <p className="text-zinc-500">Nothing new right now, so no email would go out.</p>
          ) : (
            <>
              <p className="font-medium">{preview.data.subject}</p>
              <pre className="mt-2 whitespace-pre-wrap font-sans text-zinc-600 dark:text-zinc-400">{preview.data.text}</pre>
            </>
          )}
        </div>
      )}
    </section>
  );
}
