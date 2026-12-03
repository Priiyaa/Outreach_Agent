import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import OutreachPanel, { gmailLink, mailtoLink } from "@/components/OutreachPanel";
import type { Job } from "@/lib/api";
import { setLLM, setResumeText } from "@/lib/browserStore";

const job = {
  id: "j1",
  company: "Zed",
  title: "Software Engineer, New Grad",
  location: "Chicago, IL",
  cs_role_evidence: "",
  role_family: "",
  experience: "New grad",
  sponsorship: "Unknown",
  sponsorship_note: "",
  status: "new",
  url: "https://x/1",
  first_seen: "2026-12-01T00:00:00+00:00",
  match_score: 88,
  match_reasons: "",
  watched: false,
  yc_batch: "",
  match_label: null,
  also_in: "",
} as Job;
const note = "Hi Sam, I'm applying for the New Grad role at Zed. I built a RAG search service in Python. Happy to connect!";
const email = { subject: "New Grad Software Engineer at Zed", body: "Hi,\n\nI'm applying for the role.\n\nPriya" };

function setup(kind: "linkedin" | "email", saved: object | null = null) {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
      const url = input instanceof Request ? input.url : String(input);
      calls.push({ url, init });
      const body =
        init?.method === "POST"
          ? {
              id: 1,
              job_id: "j1",
              kind,
              subject: kind === "email" ? email.subject : "",
              body: kind === "email" ? email.body : note,
              recipient_name: "Sam Lee",
              recipient_role: "engineer",
              context: "",
              created_at: "2026-12-02T00:00:00+00:00",
            }
          : saved;
      return { ok: true, status: 200, json: async () => body };
    }),
  );
  const onClose = vi.fn();
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <OutreachPanel job={job} kind={kind} onKind={() => {}} onClose={onClose} />
    </QueryClientProvider>,
  );
  return { calls, onClose };
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

it("writes a LinkedIn note from what you fill in and shows its length against the limit", async () => {
  const { calls, onClose } = setup("linkedin");
  await userEvent.type(screen.getByLabelText("Their name (optional)"), "Sam Lee");
  await userEvent.selectOptions(screen.getByLabelText("Who they are"), "engineer");
  await userEvent.click(screen.getByRole("button", { name: "Write linkedin note" }));
  expect(await screen.findByLabelText("LinkedIn note")).toHaveValue(note);
  expect(screen.getByText(`${note.length}/300`)).toBeInTheDocument();
  const post = calls.find((c) => c.init?.method === "POST")!;
  expect(post.url).toMatch(/\/api\/jobs\/j1\/draft$/);
  expect(JSON.parse(post.init!.body as string)).toEqual({
    kind: "linkedin",
    recipient_name: "Sam Lee",
    recipient_role: "engineer",
    context: "",
    resume_text: "",
  }); // no key or resume in this browser: the board's own are used
  expect(screen.getByRole("button", { name: "Regenerate" })).toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  expect(onClose).toHaveBeenCalled();
});

it("shows a saved email with a Gmail link that fills in the subject and text", async () => {
  setup("email", {
    id: 3,
    job_id: "j1",
    kind: "email",
    ...email,
    recipient_name: "",
    recipient_role: "",
    context: "",
    created_at: "2026-12-01T00:00:00+00:00",
  });
  expect(await screen.findByDisplayValue(email.subject)).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "Open in Gmail" })).toHaveAttribute("href", gmailLink(email.subject, email.body));
  expect(screen.getByRole("link", { name: "Open in mail app" })).toHaveAttribute("href", mailtoLink(email.subject, email.body));
  // Gmail's mailto handler: the inbox opens with a filled-in compose window, line breaks kept
  const link = new URL(gmailLink("A & B", "Hi,\n\nThanks"));
  expect(link.origin + link.pathname).toBe("https://mail.google.com/mail/");
  expect(link.searchParams.get("extsrc")).toBe("mailto");
  expect(link.searchParams.get("url")).toBe("mailto:?subject=A%20%26%20B&body=Hi%2C%0A%0AThanks");
});

it("sends the key and resume kept in this browser with the draft request", async () => {
  setLLM({ provider: "anthropic", api_key: "sk-ant-mine-123456", model: "", base_url: "" });
  setResumeText("My resume text");
  const { calls } = setup("linkedin");
  await userEvent.click(await screen.findByRole("button", { name: "Write linkedin note" }));
  await screen.findByLabelText("LinkedIn note");
  const body = JSON.parse(calls.find((c) => c.init?.method === "POST")!.init!.body as string);
  expect(body.llm).toEqual({ provider: "anthropic", api_key: "sk-ant-mine-123456", model: "", base_url: "" });
  expect(body.resume_text).toBe("My resume text");
});
