import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import JobsView from "@/components/JobsView";

const meta = {
  writes_locked: false,
  fetch_enabled: false,
  fetch_mode: "off",
  auth_mode: "single",
  experience: ["New grad"],
  sponsorship: ["Yes", "No", "Unknown"],
  status: { new: "New", saved: "Saved", applied: "Applied", skipped: "Skipped" },
};

afterEach(() => vi.unstubAllGlobals());

function board(scope?: "company" | "public") {
  const sectors: (string | null)[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request) => {
      const url = input instanceof Request ? input.url : String(input);
      if (url.includes("/api/jobs?")) sectors.push(new URL(url).searchParams.get("sector"));
      const body = url.includes("/api/meta")
        ? meta
        : { stats: { total: 0, new_grad: 0, sponsor_yes: 0, not_applied: 0 }, limit: 100, offset: 0, rows: [] };
      return { ok: true, status: 200, json: async () => body };
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <JobsView scope={scope} />
    </QueryClientProvider>,
  );
  return sectors;
}

it("keeps universities and government out of the Jobs tab", async () => {
  const sectors = board();
  await vi.waitFor(() => expect(sectors).toContain("company"));
  expect(screen.queryByRole("group", { name: "Kind of employer" })).toBeNull();
});

it("shows only universities and government on their own tab, with a switch between the two", async () => {
  const sectors = board("public");
  await vi.waitFor(() => expect(sectors).toContain("public"));
  expect(screen.getByText(/exempt from the H-1B cap/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Universities" }));
  await vi.waitFor(() => expect(sectors).toContain("university"));
  expect(screen.getByRole("button", { name: "Universities" })).toHaveAttribute("aria-pressed", "true");
});
