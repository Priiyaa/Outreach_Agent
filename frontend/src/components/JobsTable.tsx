"use client";

import type { DraftKind, Job, JobEdit, Meta } from "@/lib/api";
import { scoreClass } from "@/lib/score";

type Props = {
  rows: Job[];
  meta: Meta | undefined;
  /** Values typed or picked but not yet confirmed by the server, shown over the saved ones. */
  edits: Record<string, JobEdit>;
  /** Save this change now (dropdowns, and the note when you leave the box). */
  onSave: (id: string, change: JobEdit) => void;
  /** The note while you type; saved on blur or Enter. */
  onDraft: (id: string, change: JobEdit) => void;
  /** Mark the match good or bad for you (null clears it); used to tune the ranking. */
  onLabel?: (id: string, label: "good" | "bad" | null) => void;
  /** Open the outreach panel to draft a LinkedIn note or an email for this job. */
  onOutreach?: (job: Job, kind: DraftKind) => void;
  /** Signed out: show the jobs only, without scores, tracking or notes. */
  readOnly?: boolean;
};

const outreachButton =
  "rounded border border-zinc-300 px-1.5 py-0.5 text-[11px] font-medium text-zinc-600 hover:border-blue-400 hover:text-blue-700 dark:border-zinc-700 dark:text-zinc-400 dark:hover:text-blue-400";

const labelButton = (on: boolean, tone: string) =>
  `rounded px-1 text-sm leading-none ${on ? tone : "opacity-40 grayscale hover:opacity-100 hover:grayscale-0"}`;

const cell = "px-3 py-2 align-top";

/** Row colour by status, so applied / skipped / saved jobs stand out at a glance. */
export const STATUS_ROW: Record<string, string> = {
  applied: "bg-green-50 dark:bg-green-950/30",
  skipped: "bg-yellow-50 dark:bg-yellow-950/30",
  saved: "bg-sky-50 dark:bg-sky-950/30",
};

const control = "rounded border border-zinc-300 bg-transparent px-1.5 py-1 text-sm dark:border-zinc-700";

export default function JobsTable({ rows, meta, edits, onSave, onDraft, onLabel, onOutreach, readOnly = false }: Props) {
  return (
    <div className="overflow-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
      <table className="w-full min-w-[1000px] text-left text-sm">
        <thead className="sticky top-0 bg-zinc-100 text-xs uppercase tracking-wide text-zinc-600 dark:bg-zinc-900 dark:text-zinc-400">
          <tr>
            {["Match", "Company and title", "Location", "Role", "Experience", "Sponsors?", "Sponsorship note", "Status", "Posted"]
              .filter((h) => !readOnly || !["Match", "Sponsorship note", "Status"].includes(h))
              .map((h) => (
                <th key={h} className="whitespace-nowrap px-3 py-2 font-medium">
                  {h}
                </th>
              ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
          {rows.map((job) => {
            const edit = edits[job.id] ?? {};
            const status = edit.status ?? job.status;
            const note = edit.sponsorship_note ?? job.sponsorship_note;
            const posted = (job.posted_at || job.first_seen).slice(0, 10);
            return (
              <tr key={job.id} data-status={status} className={STATUS_ROW[status]}>
                {!readOnly && (
                  <td className={cell}>
                    {job.match_score == null ? (
                      <span className="text-zinc-400" title="Not a fit for your profile (too senior, no sponsorship ...)">
                        -
                      </span>
                    ) : (
                      <div className="flex flex-col items-start gap-1">
                        <span
                          className={`rounded px-1.5 py-0.5 text-xs font-semibold ${scoreClass(job.match_score)}`}
                          title={job.match_reasons}
                        >
                          {job.match_score}
                        </span>
                        {onLabel && (
                          <span className="flex gap-0.5">
                            <button
                              aria-label={`Good match: ${job.title}`}
                              aria-pressed={job.match_label === "good"}
                              title="A good match for me"
                              className={labelButton(job.match_label === "good", "bg-emerald-100 dark:bg-emerald-900/40")}
                              onClick={() => onLabel(job.id, job.match_label === "good" ? null : "good")}
                            >
                              👍
                            </button>
                            <button
                              aria-label={`Bad match: ${job.title}`}
                              aria-pressed={job.match_label === "bad"}
                              title="Not a good match for me"
                              className={labelButton(job.match_label === "bad", "bg-red-100 dark:bg-red-900/40")}
                              onClick={() => onLabel(job.id, job.match_label === "bad" ? null : "bad")}
                            >
                              👎
                            </button>
                          </span>
                        )}
                      </div>
                    )}
                  </td>
                )}
                <td className={`${cell} min-w-[280px]`}>
                  <div className="flex items-center gap-2 font-semibold">
                    {job.company}
                    {job.yc_batch && (
                      <span
                        className="rounded bg-orange-100 px-1.5 py-0.5 text-[11px] font-medium text-orange-800 dark:bg-orange-900/40 dark:text-orange-300"
                        title={`Y Combinator company, batch ${job.yc_batch}`}
                      >
                        YC {job.yc_batch}
                      </span>
                    )}
                    {status !== "applied" && (job.applied_elsewhere ?? 0) > 0 ? (
                      <span
                        className="rounded bg-violet-100 px-1.5 py-0.5 text-[11px] font-medium text-violet-800 dark:bg-violet-900/40 dark:text-violet-300"
                        title="Not this role: you applied to a different role at this company. Its careers page is checked on every fetch."
                      >
                        You applied to {job.applied_elsewhere} other {job.applied_elsewhere === 1 ? "role" : "roles"} here
                      </span>
                    ) : (
                      status !== "applied" &&
                      job.watched && (
                        <span
                          className="rounded bg-violet-100 px-1.5 py-0.5 text-[11px] font-medium text-violet-800 dark:bg-violet-900/40 dark:text-violet-300"
                          title="A company on your Applied companies list. Its careers page is checked on every fetch."
                        >
                          Company you&rsquo;re tracking
                        </span>
                      )
                    )}
                  </div>
                  <a
                    href={job.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-blue-600 hover:underline dark:text-blue-400"
                  >
                    {job.title}
                  </a>
                  {job.match_reasons && <p className="mt-0.5 text-xs text-zinc-500">{job.match_reasons}</p>}
                  {onOutreach && (
                    <div className="mt-1.5 flex gap-1.5">
                      <button
                        className={outreachButton}
                        aria-label={`Draft a LinkedIn note for ${job.title}`}
                        onClick={() => onOutreach(job, "linkedin")}
                      >
                        LinkedIn note
                      </button>
                      <button
                        className={outreachButton}
                        aria-label={`Draft an email for ${job.title}`}
                        onClick={() => onOutreach(job, "email")}
                      >
                        Email
                      </button>
                    </div>
                  )}
                </td>
                <td className={cell}>
                  {job.location || "-"}
                  {job.also_in && (
                    <span className="mt-0.5 block text-xs text-zinc-500" title={`Same role, also posted in: ${job.also_in}`}>
                      +{job.also_in.split("; ").length} more {job.also_in.split("; ").length === 1 ? "location" : "locations"}
                    </span>
                  )}
                </td>
                <td className={cell} title={job.cs_role_evidence}>
                  {job.role_family || <span className="text-zinc-400">rules</span>}
                </td>
                <td className={`${cell} whitespace-nowrap`}>{job.experience}</td>
                <td className={cell}>
                  {readOnly ? (
                    job.sponsorship
                  ) : (
                    <select
                      aria-label={`Sponsors visas for ${job.title}`}
                      className={control}
                      value={edit.sponsorship ?? job.sponsorship}
                      onChange={(e) => onSave(job.id, { sponsorship: e.target.value })}
                    >
                      {(meta?.sponsorship ?? [job.sponsorship]).map((v) => (
                        <option key={v}>{v}</option>
                      ))}
                    </select>
                  )}
                </td>
                {!readOnly && (
                  <>
                    <td className={cell}>
                      <input
                        aria-label={`Sponsorship note for ${job.title}`}
                        className={`${control} w-44`}
                        value={note}
                        onChange={(e) => onDraft(job.id, { sponsorship_note: e.target.value })}
                        onKeyDown={(e) => e.key === "Enter" && e.currentTarget.blur()}
                        onBlur={() => note !== job.sponsorship_note && onSave(job.id, { sponsorship_note: note })}
                      />
                    </td>
                    <td className={cell}>
                      <select
                        aria-label={`Status for ${job.title}`}
                        className={control}
                        value={status}
                        onChange={(e) => onSave(job.id, { status: e.target.value })}
                      >
                        {Object.entries(meta?.status ?? { [job.status]: job.status }).map(([value, label]) => (
                          <option key={value} value={value}>
                            {label}
                          </option>
                        ))}
                      </select>
                    </td>
                  </>
                )}
                <td
                  className={`${cell} whitespace-nowrap text-zinc-500`}
                  title={`Tracker first saw it on ${job.first_seen.slice(0, 10)}`}
                >
                  {posted}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
