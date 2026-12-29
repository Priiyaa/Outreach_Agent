import type { components } from "./api-types";
import { getAccessCode } from "./auth";
import {
  type NoTokenReason,
  SIGN_IN_ENABLED,
  SignInTokenMissing,
  apiToken,
  dropApiToken,
  noteAuthMode,
  signInEnabled,
} from "./auth/client";
import { type Filters, toParams } from "./filters";

type Schemas = components["schemas"];
export type Job = Schemas["Job"];
export type JobsPage = Schemas["JobsPage"];
export type JobEdit = Schemas["JobEdit"];
export type Meta = Schemas["Meta"];
export type FetchStatus = Schemas["FetchStatus"];
export type Profile = Schemas["Profile"];
export type ProfileState = Schemas["ProfileState"];
export type ProfileSaved = Schemas["ProfileSaved"];
export type WatchedCompany = Schemas["WatchedCompany"];
export type FreshJob = Schemas["FreshJob"];
export type ResumeUpload = Schemas["ResumeUpload"];
export type ResumeDraft = Schemas["ResumeDraft"];
export type OutreachDraft = Schemas["OutreachDraft"];
export type DraftRequest = Schemas["DraftRequest"];
export type DraftKind = DraftRequest["kind"];
export type LLMChoice = Schemas["LLMChoice"];
export type Me = Schemas["Me"];
export type DigestSettings = Schemas["DigestSettings"];
export type DigestUpdate = Schemas["DigestUpdate"];
export type DigestPreview = Schemas["DigestPreview"];
export type ResumeSection = Schemas["ResumeSection"];

export const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

let authMode: Promise<void> | null = null;

/** Learn once whether the API uses sign-in, before any other call. Without this, calls made while /api/meta is still
 * on its way (slow while Render wakes up) went out without the sign-in token and got the signed-out board: your
 * scores and statuses vanished until the next refresh. */
function knowAuthMode(): Promise<void> {
  authMode ??= api.meta().then(
    () => undefined,
    () => {
      authMode = null; // try again with the next call
    },
  );
  return authMode;
}

let reportedNoToken = false;

/** A signed-in request was stopped for want of a token: say so in the console every time, and tell the API once
 * per page load so it can count how often this happens. Only fixed labels and the path without its query string:
 * never the token, your email, or what you searched for. Sent outside `request` (it has no token, by definition)
 * and never retried; a lost report is fine. */
function reportNoToken(path: string, reason: NoTokenReason): void {
  const where = path.split("?")[0];
  console.error(`[sign-in] stopped ${where}: signed in, but no sign-in token (${reason})`);
  if (reportedNoToken) return;
  reportedNoToken = true;
  fetch(`${API_URL}/api/client-events`, {
    method: "POST",
    keepalive: true,
    credentials: "omit",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ event: "signin_no_token", reason, path: where }),
  }).catch(() => {});
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  // A build with sign-in switched on already knows to send the token: don't wait for /api/meta (slow while the API wakes)
  if (path !== "/api/meta" && !SIGN_IN_ENABLED) await knowAuthMode();
  const attempt = async () => {
    // signed in: your short-lived sign-in token; a one-person board: its access code, once unlocked
    let bearer: string | null;
    try {
      // /api/meta is the same for everyone (the board's settings, asked first): no token, so it never waits on one
      bearer = !signInEnabled() ? getAccessCode() : path === "/api/meta" ? null : await apiToken();
    } catch (err) {
      if (err instanceof SignInTokenMissing) reportNoToken(path, err.reason);
      throw err;
    }
    const auth: Record<string, string> = bearer ? { Authorization: `Bearer ${bearer}` } : {};
    const res = await fetch(`${API_URL}${path}`, { ...init, headers: { "Content-Type": "application/json", ...auth, ...init?.headers } });
    return { res, sentToken: Boolean(bearer) && signInEnabled() };
  };
  const first = await attempt();
  let res = first.res;
  if (res.status === 401 && first.sentToken) {
    // the API turned the sign-in token down (expired, or it couldn't check it while waking up): get a new one, once
    dropApiToken();
    ({ res } = await attempt());
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    const detail = typeof body?.detail === "string" ? body.detail : res.statusText;
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

const send = (method: string, body: unknown) => ({ method, body: JSON.stringify(body) });

export const api = {
  meta: async () => {
    const meta = await request<Meta>("/api/meta");
    noteAuthMode(meta.auth_mode); // later calls carry your sign-in token when the API uses sign-in
    return meta;
  },
  checkAccess: (code: string) => request<{ ok: boolean }>("/api/auth/check", { headers: { Authorization: `Bearer ${code}` } }),
  jobs: (filters: Filters, limit: number, offset: number) =>
    request<JobsPage>(`/api/jobs?${toParams(filters, { limit, offset })}`),
  csvUrl: (filters: Filters) => `${API_URL}/api/jobs.csv?${toParams(filters)}`,
  editJobs: (edits: Record<string, JobEdit>) => request<{ saved: number }>("/api/jobs", send("PATCH", edits)),
  bulkSponsorship: (filters: Filters, value: string) =>
    request<{ saved: number }>(`/api/jobs/bulk-sponsorship?${toParams(filters)}`, send("POST", { value })),
  startFetch: () => request<FetchStatus>("/api/fetch", { method: "POST" }),
  fetchStatus: () => request<FetchStatus>("/api/fetch"),
  profile: () => request<ProfileState>("/api/profile"),
  /** Who the board thinks you are: signed in or not, and whether you own the board. */
  me: () => request<Me>("/api/me"),
  digest: () => request<DigestSettings>("/api/digest"),
  setDigest: (body: DigestUpdate) => request<DigestSettings>("/api/digest", send("PUT", body)),
  previewDigest: () => request<DigestPreview>("/api/digest/preview"),
  /** Delete everything stored for you (profile, resume records, drafts, tracking, labels, applied companies). */
  deleteMyData: () => request<{ deleted: number; tables: Record<string, number> }>("/api/me", { method: "DELETE" }),
  watched: () => request<WatchedCompany[]>("/api/watched"),
  labelJob: (id: string, label: "good" | "bad" | null) =>
    request<{ good: number; bad: number }>(`/api/jobs/${encodeURIComponent(id)}/label`, send("PUT", { label })),
  unwatch: (companyKey: string) =>
    request<{ saved: number }>(`/api/watched/${encodeURIComponent(companyKey)}`, { method: "DELETE" }),
  /** Sends the PDF's bytes and name; the server returns a draft profile and records the upload, not the file. */
  readResume: (file: File) =>
    request<ResumeDraft>(`/api/profile/resume?filename=${encodeURIComponent(file.name)}`, {
      method: "POST",
      body: file,
      headers: { "Content-Type": "application/pdf" },
    }),
  saveProfile: (profile: Profile) => request<ProfileSaved>("/api/profile", send("PUT", profile)),
  /** The stored resume text (the owner's), split into sections to review. */
  resumeSections: (uploadId: number) => request<{ sections: ResumeSection[] }>(`/api/resumes/${uploadId}/sections`),
  saveResumeSections: (uploadId: number, sections: ResumeSection[]) =>
    request<{ sections: ResumeSection[] }>(`/api/resumes/${uploadId}/sections`, send("PUT", { sections })),
  /** The last saved draft of this kind for a job, or null. */
  latestDraft: (jobId: string, kind: DraftKind) =>
    request<OutreachDraft | null>(`/api/jobs/${encodeURIComponent(jobId)}/draft?kind=${kind}`),
  /** Write a new draft from the resume and the job description. Nothing is sent anywhere. */
  writeDraft: (jobId: string, body: DraftRequest) =>
    request<OutreachDraft>(`/api/jobs/${encodeURIComponent(jobId)}/draft`, send("POST", body)),
};
