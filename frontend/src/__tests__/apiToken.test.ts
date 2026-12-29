const getSession = vi.fn();
const token = vi.fn();
vi.mock("@neon/auth/next", () => ({ createAuthClient: () => ({ getSession, token }) }));

const jwt = (exp: number) => `h.${btoa(JSON.stringify({ exp }))}.s`;

beforeEach(() => {
  vi.resetModules();
  getSession.mockReset();
  token.mockReset();
});

async function client() {
  const mod = await import("@/lib/auth/client");
  mod.noteAuthMode("neon");
  return mod;
}

it("uses the token the session already carries: one lookup, no separate token request", async () => {
  const t = jwt(Date.now() / 1000 + 900);
  getSession.mockResolvedValue({ data: { user: { id: "u" }, session: { token: t } } });
  const { apiToken } = await client();
  expect(await Promise.all([apiToken(), apiToken()])).toEqual([t, t]); // calls made together share one lookup
  expect(await apiToken()).toBe(t); // then reused until it nears expiry
  expect(getSession).toHaveBeenCalledTimes(1);
  expect(token).not.toHaveBeenCalled();
});

it("signed out: no token request, and not asked again on the next call", async () => {
  getSession.mockResolvedValue({ data: null });
  const { apiToken, clearApiToken } = await client();
  expect(await apiToken()).toBeNull();
  expect(await apiToken()).toBeNull();
  expect(getSession).toHaveBeenCalledTimes(1);
  expect(token).not.toHaveBeenCalled();
  clearApiToken(); // after signing in, look again
  await apiToken();
  expect(getSession).toHaveBeenCalledTimes(2);
});
