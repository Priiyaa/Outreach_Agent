"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { authClient, clearApiToken } from "@/lib/auth/client";
import ResetPasswordForm from "./ResetPasswordForm";

const field = "w-full rounded-md border border-zinc-300 bg-transparent px-3 py-2 text-sm dark:border-zinc-700";

/** Sign in or create an account with email and password, or with Google. */
export default function SignInForm() {
  const router = useRouter();
  const queryClient = useQueryClient();
  const [mode, setMode] = useState<"sign-in" | "sign-up" | "reset">("sign-in");
  const [form, setForm] = useState({ name: "", email: "", password: "" });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const done = () => {
    clearApiToken();
    queryClient.clear();
    router.push("/");
    router.refresh();
  };

  // A failed sign-in (sign-in not set up on this copy of the board, Google turned off, offline) says so on the page
  // instead of failing silently with an error in the console.
  const google = async () => {
    setError("");
    setBusy(true);
    try {
      const result = await authClient().signIn.social({
        provider: "google",
        callbackURL: window.location.origin + "/",
      });
      if (result?.error) setError(result.error.message || "Google sign-in didn't work. Try email instead.");
    } catch {
      setError("Sign-in isn't available here right now. Try again in a minute.");
    } finally {
      setBusy(false);
    }
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const result =
        mode === "sign-in"
          ? await authClient().signIn.email({ email: form.email, password: form.password })
          : await authClient().signUp.email({
              email: form.email,
              password: form.password,
              name: form.name || form.email.split("@")[0],
            });
      if (result.error) setError(result.error.message || "That didn't work. Check your email and password.");
      else done();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't reach the sign-in service. Try again.");
    } finally {
      setBusy(false);
    }
  };

  if (mode === "reset")
    return (
      <ResetPasswordForm
        initialEmail={form.email}
        onBack={() => {
          setMode("sign-in");
          setError("");
        }}
        onDone={async (email, password) => {
          // signed straight in with the new password; if that fails, they can sign in by hand
          const result = await authClient().signIn.email({ email, password });
          if (result.error) {
            setForm({ ...form, email, password: "" });
            setMode("sign-in");
            setError("Password changed. Sign in with your new password.");
          } else done();
        }}
      />
    );

  return (
    <div className="mx-auto max-w-sm space-y-6 py-10">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">{mode === "sign-in" ? "Sign in" : "Create your account"}</h1>
        <p className="text-sm text-zinc-500">
          Track jobs, get matches ranked to your resume, and draft LinkedIn notes and emails. Your tracking is yours
          alone.
        </p>
      </div>
      <button
        onClick={google}
        disabled={busy}
        className="w-full rounded-md border border-zinc-300 px-3 py-2 text-sm font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
      >
        Continue with Google
      </button>
      <div className="flex items-center gap-3 text-xs text-zinc-400">
        <span className="h-px flex-1 bg-zinc-200 dark:bg-zinc-800" /> or with email{" "}
        <span className="h-px flex-1 bg-zinc-200 dark:bg-zinc-800" />
      </div>
      <form onSubmit={submit} className="space-y-3">
        {mode === "sign-up" && (
          <label className="block space-y-1 text-sm">
            <span>Name</span>
            <input
              className={field}
              value={form.name}
              autoComplete="name"
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          </label>
        )}
        <label className="block space-y-1 text-sm">
          <span>Email</span>
          <input
            className={field}
            type="email"
            required
            autoComplete="email"
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
          />
        </label>
        <div className="space-y-1 text-sm">
          <div className="flex justify-between">
            <label htmlFor="password">Password</label>
            {mode === "sign-in" && (
              <button
                type="button"
                className="text-xs text-blue-700 underline dark:text-blue-400"
                onClick={() => {
                  setMode("reset");
                  setError("");
                }}
              >
                Forgot password?
              </button>
            )}
          </div>
          <input
            id="password"
            className={field}
            type="password"
            required
            minLength={8}
            autoComplete={mode === "sign-in" ? "current-password" : "new-password"}
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
          />
        </div>
        {error && (
          <p role="alert" className="rounded-md bg-red-100 px-3 py-2 text-sm dark:bg-red-950/40">
            {error}
          </p>
        )}
        <button
          type="submit"
          disabled={busy}
          className="w-full rounded-md bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
        >
          {busy ? "One moment…" : mode === "sign-in" ? "Sign in" : "Create account"}
        </button>
      </form>
      <p className="text-center text-sm text-zinc-500">
        {mode === "sign-in" ? "New here? " : "Have an account? "}
        <button
          className="font-medium text-blue-700 underline dark:text-blue-400"
          onClick={() => {
            setMode(mode === "sign-in" ? "sign-up" : "sign-in");
            setError("");
          }}
        >
          {mode === "sign-in" ? "Create an account" : "Sign in"}
        </button>
      </p>
    </div>
  );
}
