"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { api } from "@/lib/api";
import CompanyJobs from "./CompanyJobs";
import SignInPrompt from "./SignInPrompt";
import { useSignedIn } from "@/lib/auth/useSignedIn";

const SOURCE_NAMES: Record<string, string> = {
  greenhouse: "Greenhouse",
  lever: "Lever",
  ashby: "Ashby",
  workday: "Workday",
  smartrecruiters: "SmartRecruiters",
  workable: "Workable",
};

/** Companies you applied to. Their careers pages are checked on every fetch; new matching postings are listed here. */
export default function AppliedCompaniesView() {
  const who = useSignedIn();
  if (who.enabled && !who.signedIn) return who.pending ? null : <SignInPrompt what="companies you applied to" />;
  return <YourCompanies />;
}

function YourCompanies() {
  const queryClient = useQueryClient();
  const companies = useQuery({ queryKey: ["watched"], queryFn: api.watched });
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [open, setOpen] = useState<Set<string>>(new Set());
  const toggle = (key: string) =>
    setOpen((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  const stop = useMutation({
    mutationFn: api.unwatch,
    onSuccess: () => {
      setNotice({ ok: true, text: "Stopped checking that company." });
      queryClient.invalidateQueries({ queryKey: ["watched"] });
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (err) => setNotice({ ok: false, text: `Not changed: ${err.message}` }),
  });

  const rows = companies.data ?? [];
  const fresh = rows.reduce((n, c) => n + c.fresh_matches, 0);

  return (
    <div className="space-y-4">
      <p className="text-sm text-zinc-500">
        Marking a job <strong>Applied</strong> adds its company here, and every fetch checks its careers page for new postings.
        Open
        <strong> Roles this week</strong> to see a company&rsquo;s matching roles posted in the last 7 days, including ones you
        already applied to or skipped, and track them or draft a LinkedIn note or email right there.
      </p>
      {rows.length > 0 && (
        <p className="text-sm font-medium">
          {fresh > 0
            ? `${fresh} new matching posting${fresh === 1 ? "" : "s"} this week at companies you applied to.`
            : "No new matching postings this week at these companies."}
        </p>
      )}
      {notice && (
        <p
          role="status"
          className={`rounded-md px-3 py-2 text-sm ${notice.ok ? "bg-green-100 dark:bg-green-950/40" : "bg-red-100 dark:bg-red-950/40"}`}
        >
          {notice.text}
        </p>
      )}
      {companies.isError && <p role="alert">Could not load companies: {companies.error.message}</p>}
      {companies.data && rows.length === 0 && (
        <p className="py-8 text-center text-zinc-500">
          No companies yet. Mark a job Applied on the Jobs page to add its company.
        </p>
      )}
      {rows.length > 0 && (
        <div className="overflow-auto rounded-lg border border-zinc-200 dark:border-zinc-800">
          <table className="w-full text-left text-sm">
            <thead className="bg-zinc-100 text-xs uppercase tracking-wide text-zinc-600 dark:bg-zinc-900 dark:text-zinc-400">
              <tr>
                {["Company", "Careers page checked", "Open matches", "Roles this week", "Since", ""].map((h) => (
                  <th key={h} className="whitespace-nowrap px-3 py-2 font-medium">
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-200 dark:divide-zinc-800">
              {rows.map((c) => (
                <Fragment key={c.company_key}>
                  <tr>
                    <td className="px-3 py-2 font-medium">{c.company}</td>
                    <td className="px-3 py-2">
                      {c.boards.length ? (
                        c.boards.map((b) => SOURCE_NAMES[b.split(":")[0]] ?? b.split(":")[0]).join(", ")
                      ) : (
                        <span
                          className="text-zinc-500"
                          title="Its careers site isn't one the app can read (Greenhouse, Lever, Ashby, Workday, SmartRecruiters or Workable)."
                        >
                          Not automatically
                        </span>
                      )}
                    </td>
                    <td className="px-3 py-2 tabular-nums">{c.open_matches}</td>
                    <td className="px-3 py-2">
                      {(c.recent_matches ?? 0) > 0 ? (
                        <button
                          onClick={() => toggle(c.company_key)}
                          aria-expanded={open.has(c.company_key)}
                          aria-controls={`roles-${c.company_key}`}
                          className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border border-zinc-300 px-2 py-0.5 text-sm hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
                        >
                          <span
                            aria-hidden
                            className={`inline-block transition-transform ${open.has(c.company_key) ? "rotate-90" : ""}`}
                          >
                            ▸
                          </span>
                          {c.recent_matches} this week
                          {c.fresh_matches > 0 && (
                            <span className="rounded bg-emerald-100 px-1.5 text-xs font-semibold text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300">
                              {c.fresh_matches} new
                            </span>
                          )}
                        </button>
                      ) : (
                        <span className="text-zinc-500">None</span>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-3 py-2 text-zinc-500">{c.added_at.slice(0, 10)}</td>
                    <td className="px-3 py-2 text-right">
                      <button
                        onClick={() => stop.mutate(c.company_key)}
                        disabled={stop.isPending}
                        className="text-xs text-zinc-500 underline hover:text-red-600 disabled:opacity-50"
                      >
                        Stop checking
                      </button>
                    </td>
                  </tr>
                  {open.has(c.company_key) && (
                    <tr id={`roles-${c.company_key}`}>
                      <td colSpan={6} className="bg-zinc-50/60 px-3 pb-4 pt-2 dark:bg-zinc-900/30">
                        <CompanyJobs companyKey={c.company_key} company={c.company} />
                      </td>
                    </tr>
                  )}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
