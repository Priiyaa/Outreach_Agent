import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import JobsView from "@/components/JobsView";
import ProfileView from "@/components/ProfileView";
import AppliedCompaniesView from "@/components/AppliedCompaniesView";

// a board that uses sign-in, viewed by someone who isn't signed in
vi.mock("@/lib/auth/useSignedIn", () => ({ useSignedIn: () => ({ enabled: true, signedIn: false, pending: false, email: "" }) }));
vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }));

const meta = {
  writes_locked: false,
  fetch_enabled: true,
  fetch_mode: "local",
  auth_mode: "neon",
  experience: ["New grad"],
  sponsorship: ["Yes", "No", "Unknown"],
  status: { new: "New", saved: "Saved", applied: "Applied", skipped: "Skipped" },
};
const job = {
  id: "j1",
  company: "Acme",
  title: "Software Engineer",
  location: "Chicago, IL",
  cs_role_evidence: "",
  role_family: "software",
  experience: "New grad",
  sponsorship: "Yes",
  sponsorship_note: "",
  status: "new",
  url: "https://x/1",
  first_seen: "2026-12-01T00:00:00+00:00",
  posted_at: "2026-12-01",
  match_score: null,
  match_reasons: "",
};

afterEach(() => vi.unstubAllGlobals());

function renderWith(ui: React.ReactNode) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request) => {
      const url = input instanceof Request ? input.url : String(input);
      calls.push(url);
      const body = url.includes("/api/meta")
        ? meta
        : { stats: { total: 1, new_grad: 1, sponsor_yes: 1, not_applied: 1 }, limit: 100, offset: 0, rows: [job] };
      return { ok: true, status: 200, json: async () => body };
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>,
  );
  return calls;
}

it("shows the public board read-only, with a way to sign in", async () => {
  const calls = renderWith(<JobsView />);
  // a card (phones) and a table row (wider screens); CSS picks one
  expect((await screen.findAllByRole("link", { name: "Software Engineer" }))[0]).toBeInTheDocument();
  expect(screen.getByText(/posted in the last 7 days, newest first/)).toBeInTheDocument();
  // what the banner says is what the filters show and what is asked for
  expect(screen.getByLabelText(/Posted in the last N days/)).toHaveValue(7);
  const jobsCall = calls.find((u) => u.includes("/api/jobs?"))!;
  expect(jobsCall).toContain("sort=newest");
  expect(jobsCall).toContain("since_days=7");
  expect(calls.some((u) => u.includes("/token"))).toBe(false); // no sign-in token asked for while signed out
  expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/sign-in");
  expect(screen.queryByLabelText(/Status for/)).toBeNull(); // no tracking, notes, labels or drafts
  expect(screen.queryByLabelText(/Sponsorship note for/)).toBeNull();
  expect(screen.queryByRole("button", { name: /Draft a LinkedIn note/ })).toBeNull();
  expect(screen.queryByRole("button", { name: /Set Sponsors\? for all/ })).toBeNull();
  expect(screen.queryByText("Best match for me")).toBeNull(); // no personal filters
  expect(screen.getByRole("cell", { name: "Yes" })).toBeInTheDocument(); // the job's sponsorship label, as text
});

it("asks to sign in on pages about you, without loading them", async () => {
  const calls = renderWith(
    <>
      <ProfileView />
      <AppliedCompaniesView />
    </>,
  );
  expect(await screen.findByText("Sign in to see your profile")).toBeInTheDocument();
  expect(screen.getByText("Sign in to see companies you applied to")).toBeInTheDocument();
  expect(calls.some((u) => u.includes("/api/profile") || u.includes("/api/watched"))).toBe(false);
});
