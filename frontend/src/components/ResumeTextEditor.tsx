"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, useSyncExternalStore } from "react";
import { api, type ResumeSection } from "@/lib/api";
import { parseSections, sectionsSnapshot, setResumeSections, subscribeStore } from "@/lib/browserStore";

const field = "w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700";

function rows(text: string): number {
  return Math.min(16, Math.max(3, text.split("\n").length + 1));
}

type Props = {
  /** The upload whose text is kept on the server (the board owner's), if any. */
  uploadId: number | null;
  /** Open the editor straight away (right after an upload, so the text gets checked). */
  autoOpen?: boolean;
};

/** The text read from the resume, split into its sections, to check and fix. Drafts are written only from this. */
export default function ResumeTextEditor({ uploadId, autoOpen = false }: Props) {
  const queryClient = useQueryClient();
  const browserRaw = useSyncExternalStore(subscribeStore, sectionsSnapshot, () => null);
  const inBrowser = parseSections(browserRaw);
  const onServer = useQuery({
    queryKey: ["resumeSections", uploadId],
    queryFn: () => api.resumeSections(uploadId as number),
    enabled: uploadId !== null && !inBrowser,
    retry: false,
  });
  const [draft, setDraft] = useState<ResumeSection[] | null>(null);
  const [open, setOpen] = useState(autoOpen);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  const saved = inBrowser ?? onServer.data?.sections ?? null;
  const sections = draft ?? saved;
  const dirty = draft !== null;

  const save = useMutation({
    mutationFn: async (next: ResumeSection[]) => {
      if (inBrowser) {
        setResumeSections(next);
        return next;
      }
      return (await api.saveResumeSections(uploadId as number, next)).sections;
    },
    onSuccess: (next) => {
      if (!inBrowser) queryClient.setQueryData(["resumeSections", uploadId], { sections: next });
      setDraft(null);
      setNotice({ ok: true, text: "Saved. New drafts are written from this text." });
    },
    onError: (err) => setNotice({ ok: false, text: `Not saved: ${err.message}` }),
  });

  if (!sections) {
    if (onServer.isLoading) return null;
    return null; // no resume text to show yet (none uploaded, or kept in another browser)
  }

  const edit = (i: number, part: Partial<ResumeSection>) => {
    setDraft(sections.map((s, j) => (j === i ? { ...s, ...part } : s)));
    setNotice(null);
  };

  return (
    <section className="rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
      <details open={open} onToggle={(e) => setOpen((e.target as HTMLDetailsElement).open)}>
        <summary className="cursor-pointer select-none">
          <span className="font-semibold">Resume text for drafts</span>{" "}
          <span className="text-sm text-zinc-500">
            ({sections.length} sections{dirty ? ", unsaved changes" : ""})
          </span>
        </summary>
        <div className="mt-4 space-y-4">
          <p className="text-sm text-zinc-500">
            This is what was read from your resume. Fix anything that came out wrong, such as a broken line, a wrong number or a
            section in the wrong place. LinkedIn notes and emails are written only from this text.{" "}
            {inBrowser ? "It is saved in this browser only." : "It is saved on the server, visible only with the access code."}
          </p>
          {sections.map((s, i) => (
            <div key={i} className="space-y-1.5 rounded-lg bg-zinc-50 p-3 dark:bg-zinc-900/60">
              <div className="flex items-center gap-2">
                <input
                  aria-label={`Heading of section ${i + 1}`}
                  className={`${field} font-semibold`}
                  value={s.title}
                  onChange={(e) => edit(i, { title: e.target.value })}
                />
                <button
                  aria-label={`Remove section ${s.title || i + 1}`}
                  onClick={() => {
                    setDraft(sections.filter((_, j) => j !== i));
                    setNotice(null);
                  }}
                  className="shrink-0 rounded px-2 text-sm text-zinc-400 hover:text-red-600"
                >
                  Remove
                </button>
              </div>
              <textarea
                aria-label={`Text of ${s.title || `section ${i + 1}`}`}
                className={`${field} leading-relaxed`}
                rows={rows(s.text)}
                value={s.text}
                onChange={(e) => edit(i, { text: e.target.value })}
              />
            </div>
          ))}
          <div className="flex flex-wrap items-center gap-3">
            <button
              onClick={() => {
                setDraft([...sections, { title: "New section", text: "" }]);
                setNotice(null);
              }}
              className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
            >
              + Add section
            </button>
            <button
              onClick={() => draft && save.mutate(draft)}
              disabled={!dirty || save.isPending}
              className="rounded-md bg-blue-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              {save.isPending ? "Saving…" : "Save text"}
            </button>
            {dirty && (
              <button
                onClick={() => {
                  setDraft(null);
                  setNotice(null);
                }}
                className="text-sm text-zinc-500 underline hover:text-foreground"
              >
                Discard changes
              </button>
            )}
            {notice && (
              <span role="status" className={`text-sm ${notice.ok ? "text-green-700 dark:text-green-400" : "text-red-600"}`}>
                {notice.text}
              </span>
            )}
          </div>
        </div>
      </details>
    </section>
  );
}
