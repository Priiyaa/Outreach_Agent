import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ResumeTextEditor from "@/components/ResumeTextEditor";
import { getResumeSections, getResumeText, joinSections, setResumeSections } from "@/lib/browserStore";

const sections = [
  { title: "Name and contact", text: "Priya Example\npriya@example.com" },
  { title: "Experience", text: "• Built a RAG service that cut tickets by 30%." },
];

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

function renderEditor(uploadId: number | null) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <ResumeTextEditor uploadId={uploadId} autoOpen />
    </QueryClientProvider>,
  );
}

it("shows the owner's stored resume as sections, and saves fixes and new sections to the server", async () => {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
      const url = input instanceof Request ? input.url : String(input);
      calls.push({ url, init });
      const body = init?.method === "PUT" ? JSON.parse(init.body as string) : { sections };
      return { ok: true, status: 200, json: async () => body };
    }),
  );
  renderEditor(7);
  const experience = await screen.findByLabelText("Text of Experience");
  expect(screen.getByText(/2 sections/)).toBeInTheDocument();
  await userEvent.clear(experience);
  await userEvent.type(experience, "• Built a RAG service that cut tickets by 35%.");
  await userEvent.click(screen.getByRole("button", { name: "+ Add section" }));
  await userEvent.clear(screen.getByLabelText("Heading of section 3"));
  await userEvent.type(screen.getByLabelText("Heading of section 3"), "Hackathons");
  await userEvent.type(screen.getByLabelText("Text of Hackathons"), "Won HackTX 2024.");
  await userEvent.click(screen.getByRole("button", { name: "Save text" }));
  expect(await screen.findByText(/New drafts are written from this text/)).toBeInTheDocument();
  const put = calls.find((c) => c.init?.method === "PUT")!;
  expect(put.url).toMatch(/\/api\/resumes\/7\/sections$/);
  expect(JSON.parse(put.init!.body as string).sections).toEqual([
    sections[0],
    { title: "Experience", text: "• Built a RAG service that cut tickets by 35%." },
    { title: "Hackathons", text: "Won HackTX 2024." },
  ]);
});

it("edits text kept in this browser without sending it anywhere", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  setResumeSections(sections);
  renderEditor(null);
  await userEvent.click(screen.getByRole("button", { name: "Remove section Name and contact" }));
  await userEvent.click(screen.getByRole("button", { name: "Save text" }));
  expect(await screen.findByText(/New drafts are written from this text/)).toBeInTheDocument();
  expect(getResumeSections()).toEqual([sections[1]]);
  expect(getResumeText()).toBe("## Experience\n• Built a RAG service that cut tickets by 35%.".replace("35%", "30%"));
  expect(fetch).not.toHaveBeenCalled();
  expect(
    joinSections([
      { title: "", text: "x" },
      { title: "Empty", text: " " },
    ]),
  ).toBe("## Section\nx"); // same as the server
});
