import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import DigestCard from "@/components/DigestCard";

afterEach(() => vi.unstubAllGlobals());

it("turns the daily email on for the address you give, and previews the next one", async () => {
  let state = { enabled: false, email: "", min_score: 70, last_sent_at: null, sending_ready: true };
  const puts: unknown[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
      const url = input instanceof Request ? input.url : String(input);
      if (init?.method === "PUT") {
        const body = JSON.parse(init.body as string);
        puts.push(body);
        state = { ...state, enabled: body.enabled, email: body.email, min_score: body.min_score };
      }
      const body = url.includes("/preview")
        ? { subject: "2 new job matches for you", text: "88  Software Engineer at Zed", jobs: 2 }
        : state;
      return { ok: true, status: 200, json: async () => body };
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient()}>
      <DigestCard />
    </QueryClientProvider>,
  );
  await userEvent.type(await screen.findByLabelText("Email address for the daily email"), "me@example.com");
  await userEvent.selectOptions(screen.getByLabelText("Lowest match score in the daily email"), "80");
  await userEvent.click(screen.getByRole("button", { name: "Turn on the daily email" }));
  expect(await screen.findByText("On, not sent yet.")).toBeInTheDocument();
  expect(puts).toEqual([{ enabled: true, email: "me@example.com", min_score: 80 }]);
  await userEvent.click(screen.getByRole("button", { name: "Preview the next email" }));
  expect(await screen.findByText("2 new job matches for you")).toBeInTheDocument();
});
