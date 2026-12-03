import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AppliedCompaniesView from "@/components/AppliedCompaniesView";

const companies = [
  {
    company_key: "zed",
    company: "Zed",
    boards: ["greenhouse:zed"],
    added_at: "2026-11-15T00:00:00",
    open_matches: 5,
    fresh_matches: 2,
    recent_matches: 3,
  },
  {
    company_key: "homegrown",
    company: "Homegrown",
    boards: [],
    added_at: "2026-11-16T00:00:00",
    open_matches: 0,
    fresh_matches: 0,
    recent_matches: 0,
  },
];
const job = {
  id: "j1",
  company: "Zed",
  title: "Software Engineer, New Grad",
  location: "Austin, TX",
  cs_role_evidence: "",
  role_family: "software",
  experience: "New grad",
  sponsorship: "Unknown",
  sponsorship_note: "",
  status: "skipped",
  url: "https://boards.greenhouse.io/zed/jobs/1",
  first_seen: "2026-11-30T00:00:00+00:00",
  posted_at: "2026-11-30",
  match_score: 88,
  match_reasons: "",
  watched: true,
  yc_batch: "",
  match_label: null,
  also_in: "",
  applied_elsewhere: 1,
};
const meta = {
  writes_locked: false,
  fetch_enabled: true,
  fetch_mode: "local",
  auth_mode: "single",
  experience: ["New grad"],
  sponsorship: ["Unknown"],
  status: { new: "New", saved: "Saved", applied: "Applied", skipped: "Skipped" },
};

afterEach(() => vi.unstubAllGlobals());

it("lists applied companies, opens a company's roles this week as a full job table, and can stop checking one", async () => {
  const calls: { url: string; method?: string; body?: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
      const url = input instanceof Request ? input.url : String(input);
      calls.push({ url, method: init?.method, body: init?.body as string });
      const body =
        init?.method === "DELETE" || init?.method === "PATCH"
          ? { saved: 1 }
          : url.includes("/api/jobs?")
            ? { rows: [job], stats: { total: 1, new_grad: 1, sponsor_yes: 0, not_applied: 0 } }
            : url.includes("/api/meta")
              ? meta
              : companies;
      return { ok: true, status: 200, json: async () => body };
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <AppliedCompaniesView />
    </QueryClientProvider>,
  );
  expect(await screen.findByText("2 new matching postings this week at companies you applied to.")).toBeInTheDocument();
  expect(screen.getByText("Greenhouse")).toBeInTheDocument();
  expect(screen.getByText("Not automatically")).toBeInTheDocument();

  const toggle = screen.getByRole("button", { name: /3 this week/ });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(screen.queryByRole("link", { name: job.title })).toBeNull(); // collapsed: no clutter
  await userEvent.click(toggle);
  expect(await screen.findByRole("link", { name: job.title })).toHaveAttribute("href", job.url);
  const list = calls.find((c) => c.url.includes("/api/jobs?"))!.url;
  expect(list).toContain("company=zed");
  expect(list).toContain("since_days=7");
  expect(list).not.toContain("status="); // applied and skipped roles stay listed, to track
  // the same features as the Jobs page: tracking and drafting
  await userEvent.selectOptions(screen.getByLabelText(/Status for/), "applied");
  expect(calls.find((c) => c.method === "PATCH")?.body).toBe(JSON.stringify({ j1: { status: "applied" } }));
  expect(screen.getByRole("button", { name: `Draft a LinkedIn note for ${job.title}` })).toBeInTheDocument();
  await userEvent.click(toggle);
  expect(screen.queryByRole("link", { name: job.title })).toBeNull();

  await userEvent.click(screen.getAllByRole("button", { name: "Stop checking" })[0]);
  expect(await screen.findByText("Stopped checking that company.")).toBeInTheDocument();
  expect(calls.find((c) => c.method === "DELETE")?.url).toMatch(/\/api\/watched\/zed$/);
});
