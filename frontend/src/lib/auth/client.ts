"use client";

import { createAuthClient } from "@neon/auth/next";

/** Whether this board uses sign-in (Neon Auth). Off: one person's board with an access code, as before. */
export const SIGN_IN_ENABLED = process.env.NEXT_PUBLIC_SIGN_IN === "true";

let client: ReturnType<typeof createAuthClient> | null = null;

/** The browser's sign-in client, created on first use. It talks to this site's /api/auth, which proxies to Neon
 * Auth. */
export function authClient(): ReturnType<typeof createAuthClient> {
  client ??= createAuthClient();
  return client;
}

let cached: { token: string; expires: number } | null = null;

/** A short-lived sign-in token for the API (Neon Auth issues 15-minute tokens), or null when signed out. Reused
 * until a minute before it expires. */
export async function apiToken(): Promise<string | null> {
  if (!SIGN_IN_ENABLED) return null;
  if (cached && cached.expires - Date.now() > 60_000) return cached.token;
  try {
    const { data } = await authClient().token();
    const token = data?.token ?? null;
    if (!token) {
      cached = null;
      return null;
    }
    const payload = JSON.parse(atob(token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
    cached = { token, expires: (payload.exp ?? 0) * 1000 };
    return token;
  } catch {
    cached = null;
    return null;
  }
}

/** Forget the cached token (after signing in or out). */
export function clearApiToken(): void {
  cached = null;
}
