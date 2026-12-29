"use client";

import type { Meta } from "@/lib/api";
import type { Filters } from "@/lib/filters";

type ListKey = "experience" | "sponsorship" | "status";
type Props = {
  meta: Meta | undefined;
  filters: Filters;
  onChange: (next: Filters) => void;
  /** Signed in (or a one-person board): show the filters about you (match, status, companies you applied to). */
  personal?: boolean;
};

function CheckGroup({
  legend,
  options,
  selected,
  onToggle,
  unavailable = [],
  note,
}: {
  legend: string;
  options: [value: string, label: string][];
  selected: string[];
  onToggle: (value: string) => void;
  /** Options that can't apply right now: shown greyed out and unticked. */
  unavailable?: string[];
  note?: string;
}) {
  return (
    <fieldset className="space-y-1">
      <legend className="mb-1 text-sm font-semibold">{legend}</legend>
      {options.map(([value, label]) => {
        const off = unavailable.includes(value);
        return (
          <label key={value} className={`flex items-center gap-2 text-sm ${off ? "text-zinc-400" : ""}`}>
            <input
              type="checkbox"
              checked={!off && selected.includes(value)}
              disabled={off}
              onChange={() => onToggle(value)}
            />
            {label}
          </label>
        );
      })}
      {note && <p className="text-xs text-zinc-500">{note}</p>}
    </fieldset>
  );
}

const input = "w-full rounded-md border border-zinc-300 bg-transparent px-2 py-1.5 text-sm dark:border-zinc-700";

export default function FilterPanel({ meta, filters, onChange, personal = true }: Props) {
  const set = <K extends keyof Filters>(key: K, value: Filters[K]) => onChange({ ...filters, [key]: value });
  const same = (values: string[]): [string, string][] => values.map((v) => [v, v]);
  // Best match lists only jobs scored for you, and the score leaves out roles above your level: "Experienced" can't
  // apply there, so it isn't offered (it looked ticked and did nothing).
  const bestMatch = personal && filters.sort === "match";
  const unavailable = (key: ListKey): string[] => (key === "experience" && bestMatch ? ["Experienced"] : []);
  const all = (key: ListKey): string[] =>
    (meta ? (key === "status" ? Object.keys(meta.status) : meta[key]) : []).filter(
      (v) => !unavailable(key).includes(v),
    );
  // Switching to best match drops "Experienced" from the experience choice: there it would only empty the board.
  const changeSort = (sort: Filters["sort"]) => {
    const experience = sort === "match" ? filters.experience.filter((v) => v !== "Experienced") : filters.experience;
    onChange({ ...filters, sort, experience });
  };
  // An empty list means "all" to the API, so show it as every box checked.
  const shown = (key: ListKey): string[] => (filters[key].length ? filters[key] : all(key));
  const toggle = (key: ListKey) => (value: string) => {
    const current = shown(key);
    const next = current.includes(value) ? current.filter((v) => v !== value) : [...current, value];
    if (next.length === 0) return; // unchecking the last box would mean "nothing", which has no use
    set(key, next.length === all(key).length ? [] : next);
  };

  return (
    <aside className="w-full shrink-0 space-y-5 md:w-64">
      <div className="space-y-2">
        {personal && (
          <>
            <label className="flex items-center justify-between gap-2 text-sm font-semibold">
              Sort
              <select
                className={`${input} w-40`}
                value={filters.sort}
                onChange={(e) => changeSort(e.target.value as Filters["sort"])}
              >
                <option value="match">Best match for me</option>
                <option value="newest">Newest first</option>
              </select>
            </label>
            <label className="flex items-center justify-between gap-2 text-sm">
              Minimum match
              <select
                className={`${input} w-40`}
                value={filters.minScore}
                onChange={(e) => set("minScore", Number(e.target.value))}
              >
                <option value={0}>Any</option>
                <option value={60}>60+ (decent)</option>
                <option value={70}>70+ (strong)</option>
                <option value={80}>80+ (best)</option>
              </select>
            </label>
          </>
        )}
        <input
          className={input}
          placeholder="Search title or company"
          value={filters.search}
          onChange={(e) => set("search", e.target.value)}
        />
        <input
          className={input}
          placeholder="Location: seattle, chicago, remote"
          value={filters.location}
          onChange={(e) => set("location", e.target.value)}
        />
        <label className="flex items-center justify-between gap-2 text-sm">
          {personal ? "Posted in the last N days (0 = any)" : "Posted in the last N days"}
          <input
            type="number"
            min={personal ? 0 : 1}
            className={`${input} w-16`}
            value={filters.sinceDays}
            onChange={(e) => set("sinceDays", Math.max(0, Number(e.target.value) || 0))}
          />
        </label>
      </div>
      {meta && (
        <>
          <CheckGroup
            legend="Experience"
            options={same(meta.experience)}
            selected={shown("experience")}
            onToggle={toggle("experience")}
            unavailable={unavailable("experience")}
            note={bestMatch ? "Best match leaves out roles above your level. Sort by newest to see them." : undefined}
          />
          <CheckGroup
            legend="Sponsors visas?"
            options={same(meta.sponsorship)}
            selected={shown("sponsorship")}
            onToggle={toggle("sponsorship")}
          />
          {personal && (
            <CheckGroup
              legend="Status"
              options={Object.entries(meta.status)}
              selected={shown("status")}
              onToggle={toggle("status")}
            />
          )}
        </>
      )}
      <div className="space-y-1 text-sm">
        {(
          [
            ["csOnly", "CS-related roles only"],
            ["usOnly", "US jobs only"],
            ["internships", "Include internships"],
            ["closed", "Include closed postings"],
            ["watched", "Only companies I applied to"],
            ["yc", "YC startups only"],
          ] as const
        )
          .filter(([key]) => personal || key !== "watched")
          .map(([key, label]) => (
            <label key={key} className="flex items-center gap-2">
              <input type="checkbox" checked={filters[key]} onChange={(e) => set(key, e.target.checked)} />
              {label}
            </label>
          ))}
      </div>
    </aside>
  );
}
