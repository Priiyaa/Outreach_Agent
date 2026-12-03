import { createNeonAuth } from "@neon/auth/next/server";

type NeonAuth = ReturnType<typeof createNeonAuth>;
let instance: NeonAuth | null | undefined;

/** Neon Auth on the server (it proxies the browser's sign-in calls), or null when sign-in isn't set up here:
 * NEON_AUTH_BASE_URL and NEON_AUTH_COOKIE_SECRET (32+ characters) are both needed. Created on first use. */
export function getAuth(): NeonAuth | null {
  if (instance === undefined) {
    const baseUrl = process.env.NEON_AUTH_BASE_URL;
    const secret = process.env.NEON_AUTH_COOKIE_SECRET;
    instance = baseUrl && secret && secret.length >= 32 ? createNeonAuth({ baseUrl, cookies: { secret } }) : null;
  }
  return instance;
}
