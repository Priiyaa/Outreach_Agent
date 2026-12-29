"use client";

import { createAuthClient } from "@neon/auth/next";

/** Sign-in switched on in this build (NEXT_PUBLIC_SIGN_IN). The API saying so is enough too: see signInEnabled. */
export const SIGN_IN_ENABLED = process.env.NEXT_PUBLIC_SIGN_IN === "true";

let apiUsesSignIn = false;

/** Record what the API reports (/api/meta auth_mode), so the board follows the API even when the build flag is
 * missing: the two can't disagree and leave the header with neither "Sign in" nor "Unlock editing". */
export function noteAuthMode(mode: string | undefined): void {
  apiUsesSignIn = mode === "neon";
}

/** Whether this board uses sign-in (Neon Auth). Off: one person's board with an access code, as before. */
export function signInEnabled(): boolean {
  return SIGN_IN_ENABLED || apiUsesSignIn;
}

let client: ReturnType<typeof createAuthClient> | null = null;

/** The browser's sign-in client, created on first use. It talks to this site's /api/auth, which proxies to Neon
 * Auth. */
export function authClient(): ReturnType<typeof createAuthClient> {
  client ??= createAuthClient();
  return client;
}

let cached: { token: string; expires: number } | null = null;
let signedOutUntil = 0; // when we last found no one signed in, so a signed-out visitor isn't asked again on every call
let inFlight: Promise<string | null> | null = null; // calls made together share one lookup
const SIGNED_OUT_RECHECK_MS = 5 * 60_000;

/** A short-lived sign-in token for the API (Neon Auth issues 15-minute tokens), or null when signed out. Reused
 * until a minute before it expires. Asks for a token only when there is a session: asking while signed out answers
 * 401, which filled a visitor's console with errors on every call. */
export async function apiToken(): Promise<string | null> {
  if (!signInEnabled()) return null;
  if (cached && cached.expires - Date.now() > 60_000) return cached.token;
  if (Date.now() < signedOutUntil) return null;
  inFlight ??= fetchToken().finally(() => {
    inFlight = null;
  });
  return inFlight;
}

async function fetchToken(): Promise<string | null> {
  cached = null;
  try {
    const session = await authClient().getSession();
    if (!session.data?.user) {
      signedOutUntil = Date.now() + SIGNED_OUT_RECHECK_MS;
      return null;
    }
    const { data } = await authClient().token();
    const token = data?.token ?? null;
    if (!token) return null;
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    cached = { token, expires: (payload.exp ?? 0) * 1000 };
    return token;
  } catch {
    return null;
  }
}

/** Forget the cached token (after signing in or out). */
export function clearApiToken(): void {
  cached = null;
  signedOutUntil = 0;
}
