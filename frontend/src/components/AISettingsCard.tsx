"use client";

import { useState, useSyncExternalStore } from "react";
import type { LLMChoice } from "@/lib/api";
import { llmSnapshot, parseLLM, resumeSnapshot, setLLM, setResumeText, subscribeStore } from "@/lib/browserStore";

type Provider = LLMChoice["provider"] | "";

const PROVIDERS: { value: Provider; label: string; model: string }[] = [
  { value: "", label: "This board's own key", model: "" },
  { value: "gemini", label: "Google Gemini", model: "gemini-3.5-flash-lite (default)" },
  { value: "anthropic", label: "Anthropic (Claude)", model: "claude-opus-5-5 (default)" },
  { value: "openai", label: "OpenAI", model: "required: a model your account can use" },
  { value: "openai_compatible", label: "Other (OpenAI-compatible: Groq, OpenRouter, ...)", model: "required" },
];

const field = "w-full rounded-md border border-zinc-300 bg-transparent px-3 py-1.5 text-sm dark:border-zinc-700";

/** Your own LLM key for writing drafts, kept in this browser only. `boardKey` is for the board's owner: "ready" when
 * the server has its Gemini key (no key needed here), "missing" when it doesn't; "none" for everyone else. */
export default function AISettingsCard({ boardKey = "none" }: { boardKey?: "ready" | "missing" | "none" }) {
  const savedRaw = useSyncExternalStore(subscribeStore, llmSnapshot, () => null);
  const resumeRaw = useSyncExternalStore(subscribeStore, resumeSnapshot, () => null);
  const saved = parseLLM(savedRaw);
  const [draft, setDraft] = useState<{ provider: Provider; api_key: string; model: string; base_url: string } | null>(null);
  const [notice, setNotice] = useState("");

  const form = draft ?? {
    provider: (saved?.provider ?? "") as Provider,
    api_key: "",
    model: saved?.model ?? "",
    base_url: saved?.base_url ?? "",
  };
  const chosen = PROVIDERS.find((p) => p.value === form.provider) ?? PROVIDERS[0];
  const change = (part: Partial<typeof form>) => {
    setDraft({ ...form, ...part });
    setNotice("");
  };

  const save = () => {
    if (!form.provider) {
      setLLM(null);
      setDraft(null);
      setNotice("Drafts will use this board's own key.");
      return;
    }
    const key = form.api_key.trim() || (saved?.provider === form.provider ? saved.api_key : "");
    if (!key) {
      setNotice("Enter your API key first.");
      return;
    }
    setLLM({ provider: form.provider, api_key: key, model: form.model.trim(), base_url: form.base_url.trim() });
    setDraft(null);
    setNotice("Saved in this browser.");
  };

  return (
    <section className="space-y-4 rounded-xl border border-zinc-200 p-5 dark:border-zinc-800">
      <div>
        <h2 className="font-semibold">AI for drafts</h2>
        <p className="mt-0.5 text-sm text-zinc-500">
          Use your own LLM to write LinkedIn notes and emails. Your key stays in this browser: it is sent only with a draft
          request and never stored on the server.
        </p>
        {boardKey === "ready" && (
          <p className="mt-2 rounded-md bg-emerald-50 px-3 py-2 text-sm text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200">
            You own this board: drafts use its Gemini key from the server, so you don&apos;t need to enter one.
          </p>
        )}
        {boardKey === "missing" && (
          <p className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
            You own this board, but the server has no Gemini key yet. Add GEMINI_API_KEY to the API&apos;s settings on
            Render (Environment), or enter a key below.
          </p>
        )}
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">
          <span className="block text-zinc-600 dark:text-zinc-400">Provider</span>
          <select
            className={field}
            value={form.provider}
            onChange={(e) => change({ provider: e.target.value as Provider, model: "" })}
          >
            {PROVIDERS.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
        {form.provider && (
          <>
            <label className="space-y-1 text-sm">
              <span className="block text-zinc-600 dark:text-zinc-400">API key</span>
              <input
                type="password"
                autoComplete="off"
                className={field}
                value={form.api_key}
                placeholder={
                  saved?.provider === form.provider
                    ? `Saved (ends in ${saved.api_key.slice(-4)}); type to replace`
                    : "Paste your key"
                }
                onChange={(e) => change({ api_key: e.target.value })}
              />
            </label>
            <label className="space-y-1 text-sm">
              <span className="block text-zinc-600 dark:text-zinc-400">Model</span>
              <input
                className={field}
                value={form.model}
                placeholder={chosen.model}
                onChange={(e) => change({ model: e.target.value })}
              />
            </label>
            {form.provider === "openai_compatible" && (
              <label className="space-y-1 text-sm">
                <span className="block text-zinc-600 dark:text-zinc-400">Base URL</span>
                <input
                  className={field}
                  value={form.base_url}
                  placeholder="https://api.groq.com/openai/v1"
                  onChange={(e) => change({ base_url: e.target.value })}
                />
              </label>
            )}
          </>
        )}
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <button
          onClick={save}
          className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
        >
          Save in this browser
        </button>
        {saved && (
          <button
            onClick={() => {
              setLLM(null);
              setDraft(null);
              setNotice("Your key was removed from this browser.");
            }}
            className="text-sm text-zinc-500 underline hover:text-red-600"
          >
            Remove my key
          </button>
        )}
        {notice && (
          <span role="status" className="text-sm text-zinc-600 dark:text-zinc-400">
            {notice}
          </span>
        )}
      </div>
      <p className="text-xs text-zinc-500">
        {saved
          ? `Drafts use ${PROVIDERS.find((p) => p.value === saved.provider)?.label}${saved.model ? `, ${saved.model}` : ""}.`
          : "Drafts use this board's own key."}{" "}
        {resumeRaw ? (
          <>
            Your resume&rsquo;s text is kept in this browser for drafts.{" "}
            <button className="underline hover:text-red-600" onClick={() => setResumeText(null)}>
              Forget it
            </button>
          </>
        ) : (
          "Your resume's text is kept on the server for drafts, or not available until you upload it."
        )}
      </p>
    </section>
  );
}
