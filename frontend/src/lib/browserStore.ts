import type { LLMChoice, ResumeSection } from "@/lib/api";

/** What stays in this browser only: someone's own LLM settings and, when the server doesn't keep it, their resume's
 * text. Both are sent with a draft request and never stored on the server. Storage can be blocked (private windows,
 * strict settings): every call tolerates that and the app keeps working without it. */
const LLM_KEY = "outreach.llm";
const RESUME_KEY = "outreach.resumeText"; // older: plain text
const SECTIONS_KEY = "outreach.resumeSections"; // the reviewed text, as sections
const memory: Record<string, string | null> = {}; // used when storage is blocked

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return memory[key] ?? null;
  }
}

const CHANGED = "outreach-store-changed";

function write(key: string, value: string | null): void {
  memory[key] = value;
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    /* storage blocked: the setting lasts for this page only */
  }
  window.dispatchEvent(new Event(CHANGED));
}

/** For useSyncExternalStore: re-render when either value changes, here or in another tab. */
export function subscribeStore(onChange: () => void): () => void {
  window.addEventListener(CHANGED, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(CHANGED, onChange);
    window.removeEventListener("storage", onChange);
  };
}

/** Raw stored strings (stable between calls), for useSyncExternalStore snapshots. */
export const llmSnapshot = (): string | null => read(LLM_KEY);
export const resumeSnapshot = (): string | null => read(SECTIONS_KEY) ?? read(RESUME_KEY);
export const sectionsSnapshot = (): string | null => read(SECTIONS_KEY);

export function parseLLM(raw: string | null): LLMChoice | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw) as LLMChoice;
    return value.provider && value.api_key ? value : null;
  } catch {
    return null;
  }
}

export function getLLM(): LLMChoice | null {
  return parseLLM(read(LLM_KEY));
}

export function setLLM(value: LLMChoice | null): void {
  write(LLM_KEY, value ? JSON.stringify(value) : null);
}

/** The text drafts are written from: each heading marked "## ", then its text (the same as the server's
 * join_sections, so either side can split it back into the same sections). */
export function joinSections(sections: ResumeSection[]): string {
  return sections
    .filter((s) => (s.text ?? "").trim())
    .map((s) => `## ${(s.title ?? "").trim() || "Section"}\n${(s.text ?? "").trim()}`)
    .join("\n\n");
}

export function parseSections(raw: string | null): ResumeSection[] | null {
  if (!raw) return null;
  try {
    const value = JSON.parse(raw);
    return Array.isArray(value) ? (value as ResumeSection[]) : null;
  } catch {
    return null;
  }
}

export function getResumeSections(): ResumeSection[] | null {
  return parseSections(read(SECTIONS_KEY));
}

export function setResumeSections(sections: ResumeSection[] | null): void {
  write(SECTIONS_KEY, sections ? JSON.stringify(sections) : null);
}

export function getResumeText(): string {
  const sections = getResumeSections();
  return sections ? joinSections(sections) : (read(RESUME_KEY) ?? "");
}

/** Forget the resume text kept in this browser (both forms). */
export function setResumeText(value: string | null): void {
  if (value === null) write(SECTIONS_KEY, null);
  write(RESUME_KEY, value);
}
