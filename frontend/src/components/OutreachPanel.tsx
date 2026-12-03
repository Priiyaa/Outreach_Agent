"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { api, type DraftKind, type DraftRequest, type Job, type OutreachDraft } from "@/lib/api";
import { getLLM, getResumeText } from "@/lib/browserStore";

const LINKEDIN_MAX = 300;
const KIND_LABELS: Record<DraftKind, string> = { linkedin: "LinkedIn note", email: "Email" };
const ROLES: { value: DraftRequest["recipient_role"]; label: string }[] = [
  { value: "", label: "Not sure" },
  { value: "recruiter", label: "Recruiter" },
  { value: "hiring_manager", label: "Hiring manager" },
  { value: "engineer", label: "Engineer on the team" },
  { value: "alum", label: "Alum of my school" },
];

const field = "w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700";

/** A mailto: link with the subject and text filled in (opens your default mail app). */
export function mailtoLink(subject: string, body: string): string {
  return `mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

/** Opens your Gmail inbox with a new message window already filled in, like pressing Compose. (Gmail's own mailto
 * handler; the view=cm link opened a bare compose-only page instead.) */
export function gmailLink(subject: string, body: string): string {
  return `https://mail.google.com/mail/?extsrc=mailto&url=${encodeURIComponent(mailtoLink(subject, body))}`;
}

type Props = { job: Job; kind: DraftKind; onKind: (kind: DraftKind) => void; onClose: () => void };

/** A side panel that drafts a LinkedIn note or an email for one job. Nothing is sent: copy it or open it in Gmail. */
export default function OutreachPanel({ job, kind, onKind, onClose }: Props) {
  const queryClient = useQueryClient();
  const saved = useQuery({ queryKey: ["draft", job.id, kind], queryFn: () => api.latestDraft(job.id, kind) });
  const [form, setForm] = useState<Pick<DraftRequest, "recipient_name" | "recipient_role" | "context">>({
    recipient_name: "",
    recipient_role: "",
    context: "",
  });
  const [text, setText] = useState<{ subject: string; body: string } | null>(null);
  const [copied, setCopied] = useState(false);

  const shown: { subject: string; body: string } | null =
    text ?? (saved.data ? { subject: saved.data.subject, body: saved.data.body } : null);

  const write = useMutation({
    mutationFn: () => {
      // a key and a resume kept in this browser go with the request (used for it only, never stored)
      const llm = getLLM();
      const resume = getResumeText();
      return api.writeDraft(job.id, { kind, ...form, ...(llm ? { llm } : {}), resume_text: resume });
    },
    onSuccess: (draft: OutreachDraft) => {
      setText(null);
      queryClient.setQueryData(["draft", job.id, kind], draft);
    },
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const switchKind = (next: DraftKind) => {
    setText(null);
    setCopied(false);
    write.reset();
    onKind(next);
  };

  const copy = async () => {
    if (!shown) return;
    const value = kind === "email" ? `Subject: ${shown.subject}\n\n${shown.body}` : shown.body;
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const chars = shown?.body.length ?? 0;
  const words = shown?.body.trim() ? shown.body.trim().split(/\s+/).length : 0;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/30" onClick={onClose}>
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Draft a ${KIND_LABELS[kind]} for ${job.title}`}
        onClick={(e) => e.stopPropagation()}
        className="flex h-full w-full max-w-xl flex-col gap-4 overflow-y-auto bg-white p-5 shadow-xl dark:bg-zinc-950"
      >
        <header className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs uppercase tracking-wide text-zinc-500">Outreach draft</p>
            <h2 className="font-semibold">
              {job.title} <span className="font-normal text-zinc-500">at {job.company}</span>
            </h2>
          </div>
          <button
            onClick={onClose}
            aria-label="Close"
            className="rounded px-2 text-xl leading-none text-zinc-500 hover:text-foreground"
          >
            ×
          </button>
        </header>

        <div role="tablist" className="flex gap-1 rounded-lg bg-zinc-100 p-1 dark:bg-zinc-900">
          {(Object.keys(KIND_LABELS) as DraftKind[]).map((k) => (
            <button
              key={k}
              role="tab"
              aria-selected={k === kind}
              onClick={() => switchKind(k)}
              className={`flex-1 rounded-md px-3 py-1.5 text-sm font-medium ${
                k === kind ? "bg-white shadow-sm dark:bg-zinc-800" : "text-zinc-500 hover:text-foreground"
              }`}
            >
              {KIND_LABELS[k]}
            </button>
          ))}
        </div>

        <section className="grid gap-3 sm:grid-cols-2">
          <label className="space-y-1 text-sm">
            <span className="block text-zinc-600 dark:text-zinc-400">Their name (optional)</span>
            <input
              className={field}
              value={form.recipient_name}
              placeholder="e.g. Sam Lee"
              maxLength={80}
              onChange={(e) => setForm({ ...form, recipient_name: e.target.value })}
            />
          </label>
          <label className="space-y-1 text-sm">
            <span className="block text-zinc-600 dark:text-zinc-400">Who they are</span>
            <select
              className={field}
              value={form.recipient_role}
              onChange={(e) => setForm({ ...form, recipient_role: e.target.value as DraftRequest["recipient_role"] })}
            >
              {ROLES.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
          <label className="space-y-1 text-sm sm:col-span-2">
            <span className="block text-zinc-600 dark:text-zinc-400">Anything to mention (optional)</span>
            <input
              className={field}
              value={form.context}
              placeholder="e.g. we met at the career fair on Nov 12"
              maxLength={300}
              onChange={(e) => setForm({ ...form, context: e.target.value })}
            />
          </label>
        </section>

        <div className="flex flex-wrap items-center gap-3">
          <button
            onClick={() => write.mutate()}
            disabled={write.isPending}
            className="rounded-md bg-blue-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            {write.isPending ? "Writing…" : shown ? "Regenerate" : `Write ${KIND_LABELS[kind].toLowerCase()}`}
          </button>
          <span className="text-xs text-zinc-500">
            Written from your resume and this job&rsquo;s description. Check every fact before sending.
          </span>
        </div>

        {write.isError && (
          <p role="alert" className="rounded-md bg-red-100 px-3 py-2 text-sm dark:bg-red-950/40">
            {write.error.message}
          </p>
        )}
        {saved.isError && !write.isError && (
          <p role="alert" className="rounded-md bg-red-100 px-3 py-2 text-sm dark:bg-red-950/40">
            Could not load the saved draft: {saved.error.message}
          </p>
        )}

        {shown && (
          <section className="space-y-3">
            {kind === "email" && (
              <label className="block space-y-1 text-sm">
                <span className="block text-zinc-600 dark:text-zinc-400">Subject</span>
                <input className={field} value={shown.subject} onChange={(e) => setText({ ...shown, subject: e.target.value })} />
              </label>
            )}
            <label className="block space-y-1 text-sm">
              <span className="flex items-center justify-between text-zinc-600 dark:text-zinc-400">
                <span>{kind === "email" ? "Message" : "Note"}</span>
                {kind === "linkedin" ? (
                  <span
                    className={`tabular-nums text-xs ${chars > LINKEDIN_MAX ? "font-semibold text-red-600" : "text-zinc-500"}`}
                  >
                    {chars}/{LINKEDIN_MAX}
                  </span>
                ) : (
                  <span className="tabular-nums text-xs text-zinc-500">{words} words</span>
                )}
              </span>
              <textarea
                aria-label={kind === "email" ? "Email message" : "LinkedIn note"}
                className={`${field} min-h-48 leading-relaxed`}
                rows={kind === "email" ? 12 : 6}
                value={shown.body}
                onChange={(e) => setText({ ...shown, body: e.target.value })}
              />
            </label>
            <div className="flex flex-wrap items-center gap-3">
              <button
                onClick={copy}
                className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
              >
                {copied ? "Copied" : kind === "email" ? "Copy email" : "Copy note"}
              </button>
              {kind === "email" && (
                <>
                  <a
                    href={gmailLink(shown.subject, shown.body)}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
                  >
                    Open in Gmail
                  </a>
                  <a
                    href={mailtoLink(shown.subject, shown.body)}
                    className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
                  >
                    Open in mail app
                  </a>
                </>
              )}
            </div>
            <p className="text-xs text-zinc-500">
              {kind === "linkedin"
                ? "On LinkedIn, choose Connect, then Add a note, and paste it. Notes are limited to 300 characters."
                : "Gmail opens your inbox with a new message holding this subject and text (Mail app: your default mail program). Add the recipient and send it yourself."}{" "}
              Edits you make here aren&rsquo;t saved; Regenerate writes a new version.
            </p>
          </section>
        )}
      </aside>
    </div>
  );
}
