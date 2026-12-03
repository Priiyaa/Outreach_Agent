import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import YourDataCard from "@/components/YourDataCard";
import { getLLM, setLLM, setResumeText, getResumeText } from "@/lib/browserStore";

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

it("says what is kept and deletes it all after a confirmation on the page", async () => {
  const calls: { url: string; method?: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
      const url = input instanceof Request ? input.url : String(input);
      if (!url.endsWith("/api/meta")) calls.push({ url, method: init?.method }); // the one-time sign-in mode check
      return { ok: true, status: 200, json: async () => ({ deleted: 12, tables: { user_job_state: 9 } }) };
    }),
  );
  setLLM({ provider: "gemini", api_key: "key-123456789", model: "", base_url: "" });
  setResumeText("my resume");
  render(
    <QueryClientProvider client={new QueryClient()}>
      <YourDataCard />
    </QueryClientProvider>,
  );
  expect(screen.getByText(/Never kept:/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Delete my data" }));
  expect(calls).toEqual([]); // nothing happens until you confirm
  await userEvent.click(screen.getByRole("button", { name: "Yes, delete my data" }));
  expect(await screen.findByText(/Deleted 12 records/)).toBeInTheDocument();
  expect(calls).toEqual([{ url: expect.stringMatching(/\/api\/me$/), method: "DELETE" }]);
  expect(getLLM()).toBeNull(); // this browser's copy goes too
  expect(getResumeText()).toBe("");
});
