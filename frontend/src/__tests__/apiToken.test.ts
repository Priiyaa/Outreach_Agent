const getSession = vi.fn();
vi.mock("@neon/auth/next", () => ({ createAuthClient: () => ({ getSession }) }));
const token = vi.fn(); // the site's /api/auth/token, asked directly
vi.stubGlobal("fetch", (url: string) => token(url));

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

it("a session that loads after the first call still gets your token (no 5 minutes as a visitor)", async () => {
  const t = jwt(Date.now() / 1000 + 900);
  getSession.mockResolvedValueOnce({ data: null }); // first call: session not there yet
  const { apiToken, noteSignedIn } = await client();
  expect(await apiToken()).toBeNull();
  getSession.mockResolvedValue({ data: { user: { id: "u" }, session: { token: t } } });
  noteSignedIn(); // the page's session hook now shows you signed in
  expect(await apiToken()).toBe(t);
});

it("a failed session lookup is not remembered as signed out", async () => {
  const t = jwt(Date.now() / 1000 + 900);
  getSession.mockResolvedValueOnce({ data: null, error: { status: 503 } });
  const { apiToken } = await client();
  expect(await apiToken()).toBeNull();
  getSession.mockResolvedValue({ data: { user: { id: "u" }, session: { token: t } } });
  expect(await apiToken()).toBe(t); // asked again straight away
});

it("a session from the sign-in cookie cache (no JWT on it): asks /api/auth/token directly", async () => {
  const t = jwt(Date.now() / 1000 + 900);
  getSession.mockResolvedValue({ data: { user: { id: "u" }, session: { token: "opaque-session-id" } } });
  token.mockResolvedValue(new Response(JSON.stringify({ token: t })));
  const { apiToken } = await client();
  expect(await apiToken()).toBe(t);
  expect(token).toHaveBeenCalledWith("/api/auth/token");
  expect(await apiToken()).toBe(t); // reused
  expect(token).toHaveBeenCalledTimes(1);
});

it("signed in but no token to be had: an error, not a quiet visit as signed out", async () => {
  getSession.mockResolvedValue({ data: { user: { id: "u" }, session: { token: "opaque-session-id" } } });
  token.mockResolvedValue(new Response("{}", { status: 401 }));
  const { apiToken } = await client();
  await expect(apiToken()).rejects.toMatchObject({ reason: "no_token", message: expect.stringMatching(/couldn't get your sign-in token/) });
  const t = jwt(Date.now() / 1000 + 900);
  token.mockResolvedValue(new Response(JSON.stringify({ token: t })));
  expect(await apiToken()).toBe(t); // nothing remembered: the next call tries again
});

describe("signed in, a request never goes out as a visitor", () => {
  const user = (t: string) => ({ data: { user: { id: "u" }, session: { token: t } } });
  let logged: ReturnType<typeof vi.spyOn>;
  beforeEach(() => {
    logged = vi.spyOn(console, "error").mockImplementation(() => {});
  });
  afterEach(() => logged.mockRestore());

  it("the session lookup fails twice: an error saying why, not the public board", async () => {
    getSession.mockRejectedValue(new TypeError("network"));
    const { apiToken, noteSignedIn } = await client();
    noteSignedIn(); // the header shows your email
    await expect(apiToken()).rejects.toMatchObject({ reason: "lookup_failed", message: expect.stringMatching(/couldn't get your sign-in token/) });
    expect(getSession).toHaveBeenCalledTimes(2); // tried once more first
  });

  it("a lookup error (not a clear 'signed out') counts as a failure too", async () => {
    getSession.mockResolvedValue({ data: null, error: { status: 503 } });
    const { apiToken, noteSignedIn } = await client();
    noteSignedIn();
    await expect(apiToken()).rejects.toMatchObject({ reason: "lookup_error" });
  });

  it("one failed lookup, then it works: your token, no error", async () => {
    const t = jwt(Date.now() / 1000 + 900);
    getSession.mockRejectedValueOnce(new TypeError("network")).mockResolvedValue(user(t));
    const { apiToken, noteSignedIn } = await client();
    noteSignedIn();
    expect(await apiToken()).toBe(t);
    expect(logged).not.toHaveBeenCalled();
  });

  it("the session really ended: a visitor from then on, no error", async () => {
    getSession.mockResolvedValue({ data: null });
    const { apiToken, noteSignedIn } = await client();
    noteSignedIn(); // the page still showed you signed in
    expect(await apiToken()).toBeNull();
    expect(logged).not.toHaveBeenCalled();
  });

  it("after signing out: a visitor, no error", async () => {
    const t = jwt(Date.now() / 1000 + 900);
    getSession.mockResolvedValueOnce(user(t));
    const { apiToken, clearApiToken } = await client();
    expect(await apiToken()).toBe(t);
    clearApiToken(); // signed out
    getSession.mockRejectedValue(new TypeError("network"));
    expect(await apiToken()).toBeNull();
  });

  it("the API turns the token down and no new one comes: the retry is stopped, not sent without a token", async () => {
    const t = jwt(Date.now() / 1000 + 900);
    getSession.mockResolvedValueOnce(user(t)).mockRejectedValue(new TypeError("network"));
    const calls: string[] = [];
    token.mockImplementation(async (url: string) => {
      calls.push(url);
      if (url.endsWith("/api/meta")) return new Response(JSON.stringify({ auth_mode: "neon" }));
      return new Response(JSON.stringify({ detail: "expired" }), { status: 401 });
    });
    await client();
    const { api } = await import("@/lib/api");
    await expect(api.profile()).rejects.toThrow(/couldn't get your sign-in token/);
    expect(calls.filter((u) => u.endsWith("/api/profile"))).toHaveLength(1); // only the try that carried a token
  });

  it("a stopped request is logged every time and reported to the API once per page load, without anything personal", async () => {
    getSession.mockRejectedValue(new TypeError("network"));
    const sent: { url: string; init?: RequestInit }[] = [];
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      sent.push({ url, init });
      if (url.endsWith("/api/meta")) return new Response(JSON.stringify({ auth_mode: "neon" }));
      return new Response(null, { status: 204 });
    });
    const { noteSignedIn } = await client();
    noteSignedIn();
    const { api } = await import("@/lib/api");
    const { DEFAULT_FILTERS } = await import("@/lib/filters");
    await expect(api.jobs({ ...DEFAULT_FILTERS, search: "my secret search" }, 100, 0)).rejects.toMatchObject({ reason: "lookup_failed" });
    await expect(api.profile()).rejects.toMatchObject({ reason: "lookup_failed" });

    expect(sent.filter((s) => /\/api\/(jobs|profile)/.test(s.url))).toHaveLength(0); // nothing went out as a visitor
    const reports = sent.filter((s) => s.url.endsWith("/api/client-events"));
    expect(reports).toHaveLength(1); // once per page load
    expect(JSON.parse(String(reports[0].init?.body))).toEqual({ event: "signin_no_token", reason: "lookup_failed", path: "/api/jobs" });
    expect(reports[0].init?.credentials).toBe("omit");
    expect(JSON.stringify(reports[0].init)).not.toMatch(/secret|Authorization/);
    expect(logged).toHaveBeenCalledTimes(2); // but logged both times
    expect(logged.mock.calls.map((c: unknown[]) => c[0])).toEqual([
      "[sign-in] stopped /api/jobs: signed in, but no sign-in token (lookup_failed)",
      "[sign-in] stopped /api/profile: signed in, but no sign-in token (lookup_failed)",
    ]);
    vi.stubGlobal("fetch", (url: string) => token(url));
  });
});
