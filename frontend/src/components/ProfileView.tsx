"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useRef, useState, type ReactNode } from "react";
import { api, type Profile, type ResumeUpload } from "@/lib/api";
import { setResumeSections } from "@/lib/browserStore";
import AISettingsCard from "./AISettingsCard";
import SignInPrompt from "./SignInPrompt";
import YourDataCard from "./YourDataCard";
import DigestCard from "./DigestCard";
import { useSignedIn } from "@/lib/auth/useSignedIn";
import ResumeTextEditor from "./ResumeTextEditor";

const ROLE_LABELS: Record<string, string> = {
  ai: "AI / agentic / LLM",
  software: "Software (SWE, full-stack, backend, frontend)",
  ml: "Machine learning",
  research: "Research engineer / scientist",
  data: "Data engineer / scientist",
  other: "Other tech (DevOps, SRE, security, QA ...)",
};
const SKILL_LEVELS: Record<number, string> = { 3: "Core", 2: "Strong", 1: "Nice to have" };
const LEVEL_HINTS: Record<number, string> = {
  3: "Weigh the most: you use these every day",
  2: "Solid working knowledge",
  1: "Familiar, would ramp up",
};
const SOURCE_LABELS: Record<string, string> = {
  board: "Saved on this board",
  file: "From the config file",
  none: "Not set up yet",
};

type FullProfile = Required<Profile>;

const EMPTY: FullProfile = {
  years_experience: 0,
  max_years_required: 2,
  needs_sponsorship: true,
  has_phd: false,
  has_masters: false,
  preferred_locations: [],
  role_weights: { ai: 1, software: 1, ml: 0.8, research: 0.5, data: 0.5, other: 0.3 },
  skills: {},
  weights: {},
  languages: [],
  resume_id: null,
};

const field = "w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700";
const card = "rounded-xl border border-zinc-200 p-5 dark:border-zinc-800";

function day(iso: string): string {
  return new Date(iso).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function kb(bytes: number): string {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

function Section({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className={`${card} space-y-4`}>
      <div>
        <h2 className="font-semibold">{title}</h2>
        {hint && <p className="mt-0.5 text-sm text-zinc-500">{hint}</p>}
      </div>
      {children}
    </section>
  );
}

function Toggle({
  checked,
  onChange,
  label,
  hint,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: string;
  hint: string;
}) {
  return (
    <label className="flex cursor-pointer items-start justify-between gap-4 rounded-lg border border-zinc-200 px-3 py-2.5 dark:border-zinc-800">
      <span>
        <span className="block text-sm font-medium">{label}</span>
        <span className="block text-xs text-zinc-500">{hint}</span>
      </span>
      <input
        type="checkbox"
        checked={checked}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-1 h-4 w-4 shrink-0 accent-blue-600"
      />
    </label>
  );
}

export default function ProfileView() {
  const who = useSignedIn();
  if (who.enabled && !who.signedIn) return who.pending ? <ProfileLoading /> : <SignInPrompt what="your profile" />;
  return <YourProfile />;
}

function ProfileLoading() {
  return (
    <p role="status" className="py-10 text-center text-sm text-zinc-500">
      Loading your profile&hellip;
    </p>
  );
}

function YourProfile() {
  const queryClient = useQueryClient();
  const state = useQuery({ queryKey: ["profile"], queryFn: api.profile });
  const me = useQuery({ queryKey: ["me", "profile"], queryFn: api.me });
  const [draft, setDraft] = useState<Profile | null>(null);
  const [draftResume, setDraftResume] = useState<ResumeUpload | null>(null);
  const [locations, setLocations] = useState<string | null>(null);
  const [languages, setLanguages] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);

  const saved = state.data?.profile ?? null;
  const profile: FullProfile = { ...EMPTY, ...(draft ?? saved ?? {}) } as FullProfile;
  const dirty = draft !== null;
  const history = state.data?.resumes ?? [];
  const inUse = state.data?.resume ?? null;
  const shownResume = draftResume ?? inUse;

  const edit = (changes: Partial<Profile>) => setDraft({ ...profile, ...changes });
  const resetText = () => {
    setLocations(null);
    setLanguages(null);
  };

  const upload = useMutation({
    mutationFn: api.readResume,
    onSuccess: (res) => {
      setDraft(res.profile);
      setDraftResume(res.resume);
      resetText();
      const n = Object.keys(res.profile.skills ?? {}).length;
      const same = res.same_file_as ? ` It's the same file you uploaded on ${day(res.same_file_as.uploaded_at)}.` : "";
      // the server isn't keeping the text: this browser does, as sections to review, for drafts
      if (res.resume_sections) setResumeSections(res.resume_sections);
      setNotice({
        ok: true,
        text: `Read ${res.resume.filename}: ${n} skills, ${res.profile.years_experience} year(s) of experience.${same} Check them below and the resume text the drafts will use, then save.`,
      });
      queryClient.invalidateQueries({ queryKey: ["profile"] });
    },
    onError: (err) => setNotice({ ok: false, text: `Could not read the resume: ${err.message}` }),
    onSettled: () => {
      if (fileInput.current) fileInput.current.value = "";
    },
  });

  const save = useMutation({
    mutationFn: () => api.saveProfile(profile),
    onSuccess: (res) => {
      setDraft(null);
      setDraftResume(null);
      resetText();
      setNotice({
        ok: true,
        text: `Saved. ${res.scored.toLocaleString()} jobs fit your profile, ${res.strong.toLocaleString()} of them score 70 or more. "Best match" on the Jobs page is updated.`,
      });
      queryClient.invalidateQueries({ queryKey: ["profile"] });
      queryClient.invalidateQueries({ queryKey: ["jobs"] });
    },
    onError: (err) => setNotice({ ok: false, text: `Nothing saved: ${err.message}` }),
  });

  const discard = () => {
    setDraft(null);
    setDraftResume(null);
    resetText();
    setNotice(null);
  };

  const pick = (file: File | undefined) => {
    if (!file) return;
    if (!/\.pdf$/i.test(file.name) && file.type !== "application/pdf") {
      setNotice({ ok: false, text: "That isn't a PDF. Export your resume from Word or Docs as a PDF, then upload it." });
      return;
    }
    upload.mutate(file);
  };

  const skills = Object.entries(profile.skills).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  const unused = (state.data?.known_skills ?? []).filter((s) => !(s in profile.skills));
  const families = state.data?.role_families ?? Object.keys(ROLE_LABELS);

  // an empty form while the saved profile is on its way looked like the profile was gone
  if (state.isPending) return <ProfileLoading />;

  return (
    <div className="mx-auto max-w-5xl space-y-6 pb-28">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">Your profile</h1>
          <p className="mt-1 max-w-2xl text-sm text-zinc-500">
            &ldquo;Best match&rdquo; on the Jobs page ranks every job against this. Upload your resume to fill it in, fix anything
            it got wrong, then save to re-rank.
          </p>
        </div>
        {state.data && (
          <span className="rounded-full border border-zinc-300 px-3 py-1 text-xs text-zinc-600 dark:border-zinc-700 dark:text-zinc-400">
            {SOURCE_LABELS[state.data.source] ?? state.data.source}
          </span>
        )}
      </header>

      {notice && (
        <p
          role="status"
          className={`rounded-lg px-4 py-2.5 text-sm ${notice.ok ? "bg-green-100 dark:bg-green-950/40" : "bg-red-100 dark:bg-red-950/40"}`}
        >
          {notice.text}
        </p>
      )}
      {state.isError && <p role="alert">Could not load the profile: {state.error.message}</p>}

      <section className={`${card} grid gap-5 md:grid-cols-[1fr_minmax(0,22rem)]`}>
        <div className="min-w-0 space-y-3">
          <h2 className="font-semibold">Resume</h2>
          {shownResume ? (
            <div className="space-y-1">
              <p className="flex flex-wrap items-center gap-2">
                <span className="break-all font-medium">{shownResume.filename}</span>
                {draftResume ? (
                  <span className="rounded bg-amber-100 px-1.5 py-0.5 text-xs font-semibold text-amber-800 dark:bg-amber-900/40 dark:text-amber-300">
                    Not saved yet
                  </span>
                ) : (
                  <span className="rounded bg-emerald-100 px-1.5 py-0.5 text-xs font-semibold text-emerald-800 dark:bg-emerald-900/40 dark:text-emerald-300">
                    In use
                  </span>
                )}
              </p>
              <p className="text-sm text-zinc-500">
                Uploaded {day(shownResume.uploaded_at)} · {shownResume.pages} page{shownResume.pages === 1 ? "" : "s"} ·{" "}
                {kb(shownResume.size_bytes)} · {shownResume.skills} skills read · {shownResume.years_experience} yr experience
              </p>
            </div>
          ) : (
            <p className="text-sm text-zinc-500">
              {state.data?.source === "none"
                ? "No resume yet. Upload one to build your profile."
                : "This profile wasn't built from an uploaded resume."}
            </p>
          )}
          {history.length > 0 && (
            <details className="group text-sm">
              <summary className="cursor-pointer select-none text-zinc-600 hover:text-foreground dark:text-zinc-400">
                Upload history ({history.length})
              </summary>
              <ul className="mt-2 divide-y divide-zinc-200 rounded-lg border border-zinc-200 dark:divide-zinc-800 dark:border-zinc-800">
                {history.map((r) => {
                  const earlier = history.find((o) => o.sha256 === r.sha256 && o.id < r.id);
                  return (
                    <li key={r.id} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5 px-3 py-2">
                      <span className="min-w-0 break-all">
                        {r.filename}
                        {r.id === inUse?.id && (
                          <span className="ml-2 text-xs font-semibold text-emerald-700 dark:text-emerald-400">in use</span>
                        )}
                        {earlier && <span className="ml-2 text-xs text-zinc-500">same file as {day(earlier.uploaded_at)}</span>}
                      </span>
                      <span className="whitespace-nowrap text-xs text-zinc-500 tabular-nums">
                        {day(r.uploaded_at)} · {r.pages}p · {r.skills} skills
                      </span>
                    </li>
                  );
                })}
              </ul>
            </details>
          )}
          <p className="text-xs text-zinc-500">
            The PDF itself is never stored. Its name, size and what was read from it are kept; its text is kept either for this
            board&rsquo;s owner on the server or, for anyone else, only in their own browser, to write drafts.
          </p>
        </div>

        <label
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            pick(e.dataTransfer.files?.[0]);
          }}
          className={`flex cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border-2 border-dashed px-4 py-6 text-center text-sm transition-colors ${
            dragging
              ? "border-blue-500 bg-blue-50 dark:bg-blue-950/30"
              : "border-zinc-300 hover:border-blue-400 dark:border-zinc-700"
          } ${upload.isPending ? "pointer-events-none opacity-60" : ""}`}
        >
          <input
            ref={fileInput}
            type="file"
            accept="application/pdf,.pdf"
            aria-label="Resume PDF"
            className="sr-only"
            onChange={(e) => pick(e.target.files?.[0])}
          />
          <span className="font-medium">
            {upload.isPending ? "Reading resume…" : shownResume ? "Upload a new version" : "Upload your resume"}
          </span>
          <span className="text-xs text-zinc-500">Drop a PDF here or click to browse · up to 5 MB</span>
        </label>
      </section>

      <ResumeTextEditor key={shownResume?.id ?? "none"} uploadId={shownResume?.id ?? null} autoOpen={draftResume !== null} />

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Eligibility" hint="Jobs you can't realistically get are hidden, not just ranked lower.">
          <div className="grid grid-cols-2 gap-3">
            <label className="space-y-1 text-sm">
              <span className="block text-zinc-600 dark:text-zinc-400">Years of full-time experience</span>
              <input
                type="number"
                min={0}
                max={40}
                value={profile.years_experience}
                className={field}
                onChange={(e) => edit({ years_experience: Math.max(0, Number(e.target.value) || 0) })}
              />
            </label>
            <label className="space-y-1 text-sm">
              <span className="block text-zinc-600 dark:text-zinc-400">Hide jobs asking for more than (years)</span>
              <input
                type="number"
                min={0}
                max={40}
                value={profile.max_years_required}
                className={field}
                onChange={(e) => edit({ max_years_required: Math.max(0, Number(e.target.value) || 0) })}
              />
            </label>
          </div>
          <div className="space-y-2">
            <Toggle
              checked={profile.needs_sponsorship}
              onChange={(v) => edit({ needs_sponsorship: v })}
              label="I need visa sponsorship"
              hint="Hides jobs that won't sponsor, need a clearance or are for citizens only."
            />
            <Toggle
              checked={profile.has_masters}
              onChange={(v) => edit({ has_masters: v })}
              label="I have a master's degree"
              hint="When a job asks different years per degree (bachelor's + 7, master's + 4), the master's path counts."
            />
            <Toggle
              checked={profile.has_phd}
              onChange={(v) => edit({ has_phd: v })}
              label="I have a PhD"
              hint="Otherwise PhD-required roles rank lower."
            />
          </div>
        </Section>

        <Section title="Location and languages">
          <label className="block space-y-1 text-sm">
            <span className="block text-zinc-600 dark:text-zinc-400">Preferred locations</span>
            <input
              value={locations ?? profile.preferred_locations.join(", ")}
              placeholder="Anywhere in the US"
              className={field}
              onChange={(e) => {
                setLocations(e.target.value);
                edit({
                  preferred_locations: e.target.value
                    .split(",")
                    .map((s) => s.trim())
                    .filter(Boolean),
                });
              }}
            />
            <span className="block text-xs text-zinc-500">
              Comma separated. Leave empty for anywhere in the US; listed places rank a little higher.
            </span>
          </label>
          <label className="block space-y-1 text-sm">
            <span className="block text-zinc-600 dark:text-zinc-400">Languages you speak besides English</span>
            <input
              value={languages ?? profile.languages.join(", ")}
              placeholder="e.g. Hindi, Spanish"
              className={field}
              onChange={(e) => {
                setLanguages(e.target.value);
                edit({
                  languages: e.target.value
                    .split(",")
                    .map((s) => s.trim().toLowerCase())
                    .filter(Boolean),
                });
              }}
            />
            <span className="block text-xs text-zinc-500">Jobs that require any other language are hidden.</span>
          </label>
        </Section>
      </div>

      <Section title="Roles you want" hint="How much each kind of role counts toward the score. Matched from the job title.">
        <div className="grid gap-x-8 gap-y-3 md:grid-cols-2">
          {families.map((f) => {
            const value = profile.role_weights[f] ?? 0;
            return (
              <label key={f} className="block space-y-1 text-sm">
                <span className="flex items-center justify-between gap-2">
                  <span>{ROLE_LABELS[f] ?? f}</span>
                  <span className="w-12 rounded bg-zinc-100 px-1.5 text-center text-xs font-semibold tabular-nums dark:bg-zinc-800">
                    {Math.round(value * 100)}%
                  </span>
                </span>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={value}
                  aria-label={`Weight for ${ROLE_LABELS[f] ?? f}`}
                  className="w-full accent-blue-600"
                  onChange={(e) => edit({ role_weights: { ...profile.role_weights, [f]: Number(e.target.value) } })}
                />
              </label>
            );
          })}
        </div>
      </Section>

      <Section
        title={`Skills (${skills.length})`}
        hint="Jobs whose description names more of your skills rank higher; core skills count the most."
      >
        <div className="grid gap-4 md:grid-cols-3">
          {[3, 2, 1].map((level) => {
            const group = skills.filter(([, l]) => l === level);
            return (
              <div key={level} className="rounded-lg bg-zinc-50 p-3 dark:bg-zinc-900/60">
                <h3 className="text-sm font-semibold">
                  {SKILL_LEVELS[level]} <span className="font-normal text-zinc-500">({group.length})</span>
                </h3>
                <p className="mb-2 text-xs text-zinc-500">{LEVEL_HINTS[level]}</p>
                {group.length === 0 ? (
                  <p className="text-xs text-zinc-400">None</p>
                ) : (
                  <ul className="flex flex-wrap gap-1.5">
                    {group.map(([name]) => (
                      <li
                        key={name}
                        className="flex items-center gap-0.5 rounded-full border border-zinc-300 bg-white py-0.5 pl-2.5 pr-0.5 text-sm dark:border-zinc-700 dark:bg-zinc-950"
                      >
                        {name}
                        <select
                          aria-label={`Level of ${name}`}
                          value={level}
                          className="ml-1 rounded bg-transparent text-xs text-zinc-500"
                          onChange={(e) => edit({ skills: { ...profile.skills, [name]: Number(e.target.value) } })}
                        >
                          {[3, 2, 1].map((l) => (
                            <option key={l} value={l}>
                              {SKILL_LEVELS[l]}
                            </option>
                          ))}
                        </select>
                        <button
                          aria-label={`Remove ${name}`}
                          className="rounded-full px-1.5 text-zinc-400 hover:text-red-600"
                          onClick={() => {
                            const rest = { ...profile.skills };
                            delete rest[name];
                            edit({ skills: rest });
                          }}
                        >
                          ×
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            );
          })}
        </div>
        {unused.length > 0 && (
          <select
            aria-label="Add a skill"
            value=""
            className="rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700"
            onChange={(e) => e.target.value && edit({ skills: { ...profile.skills, [e.target.value]: 2 } })}
          >
            <option value="">+ Add a skill</option>
            {unused.map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
        )}
      </Section>

      <AISettingsCard
        boardKey={!me.data?.is_owner ? "none" : me.data.board_drafts ? "ready" : "missing"}
      />

      <DigestCard />

      <YourDataCard />

      <div className="sticky bottom-4 z-10">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-zinc-200 bg-white/95 px-4 py-3 shadow-lg backdrop-blur dark:border-zinc-800 dark:bg-zinc-950/95">
          <span className="text-sm text-zinc-600 dark:text-zinc-400">
            {save.isPending
              ? "Re-ranking every job against your profile (about 10 s)…"
              : dirty
                ? "You have unsaved changes."
                : "All changes saved."}
          </span>
          <div className="flex items-center gap-3">
            {dirty && !save.isPending && (
              <button onClick={discard} className="text-sm text-zinc-500 underline hover:text-foreground">
                Discard changes
              </button>
            )}
            <button
              onClick={() => save.mutate()}
              disabled={(!dirty && state.data?.source === "board") || save.isPending}
              className="rounded-md bg-blue-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              Save and re-rank
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
