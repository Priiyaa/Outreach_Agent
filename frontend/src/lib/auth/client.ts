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

/** The token from the session itself: Neon Auth puts the API token (a JWT) on the session, and its client caches and
 * shares the session lookup, so this is one request at most (none when the page already looked). */
async function fetchToken(): Promise<string | null> {
  cached = null;
  try {
    const session = await authClient().getSession();
    if (!session.data?.user) {
      // only a clear "no one is signed in" is remembered; a failed lookup (API waking up, network) is asked again
      if (!session.error) signedOutUntil = Date.now() + SIGNED_OUT_RECHECK_MS;
      return null;
    }
    const token = jwtExpiry(session.data.session?.token) ? session.data.session.token : await separateToken();
    if (!token) return null;
    cached = { token, expires: jwtExpiry(token) ?? 0 };
    return token;
  } catch {
    return null;
  }
}

/** Ask for the token on its own: only if the session didn't carry one. */
async function separateToken(): Promise<string | null> {
  const { data } = await authClient().token();
  return data?.token ?? null;
}

/** When a JWT expires (ms), or null when the text isn't a JWT. */
function jwtExpiry(token: string | undefined | null): number | null {
  try {
    const payload = JSON.parse(atob((token ?? "").split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    return typeof payload.exp === "number" ? payload.exp * 1000 : null;
  } catch {
    return null;
  }
}

/** The page's session shows someone signed in: drop a "signed out" answer remembered from before the session loaded,
 * or the board kept asking the API as a visitor for 5 minutes (no scores, the public list) while the header showed
 * your email. */
export function noteSignedIn(): void {
  signedOutUntil = 0;
}

/** Forget the cached token (after signing in or out). */
export function clearApiToken(): void {
  cached = null;
  signedOutUntil = 0;
}
