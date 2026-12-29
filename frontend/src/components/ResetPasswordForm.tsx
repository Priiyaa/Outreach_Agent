"use client";

import { useState } from "react";
import { authClient } from "@/lib/auth/client";

const field = "w-full rounded-md border border-zinc-300 bg-transparent px-3 py-2 text-sm dark:border-zinc-700";

/** Forgot your password: Neon Auth emails a one-time code, then you choose a new password with it. A code (not a
 * link) works with Neon Auth's built-in email sender, so no mail setup is needed. Signs you in when it's done. */
export default function ResetPasswordForm({
  initialEmail,
  onDone,
  onBack,
}: {
  initialEmail: string;
  onDone: (email: string, password: string) => Promise<void>;
  onBack: () => void;
}) {
  const [step, setStep] = useState<"email" | "code">("email");
  const [form, setForm] = useState({ email: initialEmail, otp: "", password: "" });
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const run = async (action: () => Promise<{ error?: { message?: string } | null }>, after: () => Promise<void> | void) => {
    setError("");
    setBusy(true);
    try {
      const result = await action();
      if (result.error) setError(result.error.message || "That didn't work. Try again.");
      else await after();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Couldn't reach the sign-in service. Try again.");
    } finally {
      setBusy(false);
    }
  };

  const sendCode = (e: React.FormEvent) => {
    e.preventDefault();
    void run(
      () => authClient().forgetPassword.emailOtp({ email: form.email }),
      () => {
        setStep("code");
        // the same answer whether or not the account exists, so the form can't be used to find out who has one
        setNotice(`If there's an account for ${form.email}, a code is on its way. It can take a minute; check spam too.`);
      },
    );
  };

  const reset = (e: React.FormEvent) => {
    e.preventDefault();
    void run(
      () => authClient().emailOtp.resetPassword({ email: form.email, otp: form.otp.trim(), password: form.password }),
      () => onDone(form.email, form.password),
    );
  };

  return (
    <div className="mx-auto max-w-sm space-y-6 py-10">
      <div className="space-y-1">
        <h1 className="text-2xl font-semibold">Reset your password</h1>
        <p className="text-sm text-zinc-500">
          {step === "email"
            ? "Enter your account's email and we'll send you a code."
            : "Enter the code from the email and choose a new password."}
        </p>
      </div>
      {step === "email" ? (
        <form onSubmit={sendCode} className="space-y-3">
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
          {error && <Alert text={error} />}
          <Submit busy={busy} label="Send code" />
        </form>
      ) : (
        <form onSubmit={reset} className="space-y-3">
          {notice && <p className="rounded-md bg-blue-50 px-3 py-2 text-sm dark:bg-blue-950/40">{notice}</p>}
          <label className="block space-y-1 text-sm">
            <span>Code</span>
            <input
              className={field}
              required
              inputMode="numeric"
              autoComplete="one-time-code"
              value={form.otp}
              onChange={(e) => setForm({ ...form, otp: e.target.value })}
            />
          </label>
          <label className="block space-y-1 text-sm">
            <span>New password</span>
            <input
              className={field}
              type="password"
              required
              minLength={8}
              autoComplete="new-password"
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
            />
          </label>
          {error && <Alert text={error} />}
          <Submit busy={busy} label="Set new password" />
          <button
            type="button"
            className="text-sm text-blue-700 underline dark:text-blue-400"
            onClick={() => {
              setStep("email");
              setError("");
            }}
          >
            Send a new code
          </button>
        </form>
      )}
      <p className="text-center text-sm text-zinc-500">
        <button className="font-medium text-blue-700 underline dark:text-blue-400" onClick={onBack}>
          Back to sign in
        </button>
      </p>
    </div>
  );
}

function Alert({ text }: { text: string }) {
  return (
    <p role="alert" className="rounded-md bg-red-100 px-3 py-2 text-sm dark:bg-red-950/40">
      {text}
    </p>
  );
}

function Submit({ busy, label }: { busy: boolean; label: string }) {
  return (
    <button
      type="submit"
      disabled={busy}
      className="w-full rounded-md bg-blue-600 px-3 py-2 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
    >
      {busy ? "One moment…" : label}
    </button>
  );
}
