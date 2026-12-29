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

/** The token from the session itself when it carries one (a JWT), else asked for on its own. Signed in but no token
 * at all is an error, not "signed out": quietly asking as a visitor showed your email over the public board. */
async function fetchToken(): Promise<string | null> {
  cached = null;
  let session: Awaited<ReturnType<ReturnType<typeof authClient>["getSession"]>>;
  try {
    session = await authClient().getSession();
  } catch {
    return null; // the lookup itself failed (network): asked again on the next call
  }
  if (!session.data?.user) {
    // only a clear "no one is signed in" is remembered; a failed lookup (API waking up, network) is asked again
    if (!session.error) signedOutUntil = Date.now() + SIGNED_OUT_RECHECK_MS;
    return null;
  }
  const carried = session.data.session?.token;
  const token = jwtExpiry(carried) ? carried : await separateToken();
  if (!token) throw new Error("You're signed in, but the board couldn't get your sign-in token. Refresh the page.");
  cached = { token, expires: jwtExpiry(token) ?? 0 };
  return token;
}

/** Ask this site's /api/auth/token for the token directly. Not through authClient().token(): Neon's client routes
 * /token through its get-session cache and hands back the cached session (no token) whenever the session came from
 * the sign-in cookie cache, which is every page load after the first. */
async function separateToken(): Promise<string | null> {
  try {
    const res = await fetch("/api/auth/token", { credentials: "same-origin", cache: "no-store" });
    if (!res.ok) return null;
    const body = (await res.json()) as { token?: unknown };
    return typeof body.token === "string" && jwtExpiry(body.token) ? body.token : null;
  } catch {
    return null;
  }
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
