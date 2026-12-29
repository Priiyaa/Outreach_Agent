import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import JobsTable from "@/components/JobsTable";
import type { Job, Meta } from "@/lib/api";

const meta: Meta = {
  writes_locked: false,
  fetch_enabled: true,
  fetch_mode: "local",
  auth_mode: "single",
  experience: ["New grad", "Experienced", "Unclear"],
  sponsorship: ["Yes", "No", "Unknown"],
  status: { new: "New", saved: "Saved", applied: "Applied", skipped: "Skipped" },
};

const job: Job = {
  id: "j1",
  company: "Acme",
  title: "Software Engineer, New Grad",
  location: "Chicago, IL",
  cs_role_evidence: "title: Software",
  role_family: "",
  experience: "New grad",
  sponsorship: "Unknown",
  sponsorship_note: "",
  status: "new",
  url: "https://example.com/1",
  first_seen: "2026-10-15T18:34:49+00:00",
  match_score: null,
  match_reasons: "",
  watched: false,
  yc_batch: "",
  sector: "",
  match_label: null,
  also_in: "",
  applied_elsewhere: 0,
};

describe("JobsTable", () => {
  it("shows the job with a link that opens safely in a new tab", () => {
    render(<JobsTable rows={[job]} meta={meta} edits={{}} onSave={() => {}} onDraft={() => {}} />);
    const link = screen.getByRole("link", { name: job.title });
    expect(link).toHaveAttribute("href", job.url);
    expect(link).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(screen.getByText("Acme")).toBeInTheDocument();
    expect(screen.getByText("2026-10-15")).toHaveAttribute("title", "Tracker first saw it on 2026-10-15");
  });

  it("shows a role posted in other cities as one row with a count", () => {
    render(
      <JobsTable
        rows={[{ ...job, also_in: "Austin, TX; Seattle, WA" }]}
        meta={meta}
        edits={{}}
        onSave={() => {}}
        onDraft={() => {}}
      />,
    );
    expect(screen.getByText("+2 more locations")).toHaveAttribute("title", "Same role, also posted in: Austin, TX; Seattle, WA");
  });

  it("says when you applied to a different role at the company, not this one", () => {
    const { rerender } = render(
      <JobsTable
        rows={[{ ...job, watched: true, applied_elsewhere: 1 }]}
        meta={meta}
        edits={{}}
        onSave={() => {}}
        onDraft={() => {}}
      />,
    );
    expect(screen.getByText("You applied to 1 other role here")).toBeInTheDocument();
    expect(screen.queryByText(/Applied here/)).toBeNull();
    rerender(
      <JobsTable
        rows={[{ ...job, watched: true, applied_elsewhere: 1, status: "applied" }]}
        meta={meta}
        edits={{}}
        onSave={() => {}}
        onDraft={() => {}}
      />,
    );
    expect(screen.queryByText(/other role/)).toBeNull(); // this one is applied: the status says so
  });

  it("opens the outreach panel for a LinkedIn note or an email", async () => {
    const onOutreach = vi.fn();
    render(<JobsTable rows={[job]} meta={meta} edits={{}} onSave={() => {}} onDraft={() => {}} onOutreach={onOutreach} />);
    await userEvent.click(screen.getByRole("button", { name: `Draft a LinkedIn note for ${job.title}` }));
    await userEvent.click(screen.getByRole("button", { name: `Draft an email for ${job.title}` }));
    expect(onOutreach.mock.calls.map((c) => c[1])).toEqual(["linkedin", "email"]);
  });

  it("reports an edit with just the changed field", async () => {
    const onSave = vi.fn();
    render(<JobsTable rows={[job]} meta={meta} edits={{}} onSave={onSave} onDraft={() => {}} />);
    await userEvent.selectOptions(screen.getByLabelText(/Status for/), "applied");
    expect(onSave).toHaveBeenCalledWith("j1", { status: "applied" });
  });

  it("shows pending edits instead of the saved value", () => {
    render(<JobsTable rows={[job]} meta={meta} edits={{ j1: { sponsorship: "Yes" } }} onSave={() => {}} onDraft={() => {}} />);
    expect(screen.getByLabelText(/Sponsors visas for/)).toHaveValue("Yes");
  });

  it("shows the match score with its reasons, and a dash for jobs that are not a fit", () => {
    const scored = { ...job, id: "j2", match_score: 87, match_reasons: "AI/agentic role; skills: python, react" };
    render(<JobsTable rows={[scored, job]} meta={meta} edits={{}} onSave={() => {}} onDraft={() => {}} />);
    expect(screen.getByText("87")).toHaveAttribute("title", scored.match_reasons);
    expect(screen.getByText(scored.match_reasons)).toBeInTheDocument();
    expect(screen.getByTitle(/Not a fit/)).toHaveTextContent("-");
  });

  it("shows the posting date, with the date the tracker first saw it on hover", () => {
    render(
      <JobsTable rows={[{ ...job, posted_at: "2026-09-02" }]} meta={meta} edits={{}} onSave={() => {}} onDraft={() => {}} />,
    );
    expect(screen.getByText("2026-09-02")).toHaveAttribute("title", "Tracker first saw it on 2026-10-15");
  });

  it("colours rows by status: applied green, skipped yellow, saved blue", () => {
    const rows = ["applied", "skipped", "saved", "new"].map((status, i) => ({ ...job, id: `s${i}`, status }));
    const { container } = render(
      <JobsTable rows={rows} meta={meta} edits={{ s3: { status: "applied" } }} onSave={() => {}} onDraft={() => {}} />,
    );
    const cls = (status: string) => [...container.querySelectorAll(`tr[data-status="${status}"]`)].map((r) => r.className);
    expect(cls("applied")).toEqual([expect.stringContaining("bg-green-50"), expect.stringContaining("bg-green-50")]); // s3's pending edit counts
    expect(cls("skipped")[0]).toContain("bg-yellow-50");
    expect(cls("saved")[0]).toContain("bg-sky-50");
  });

  it("saves the note when you leave the box, not on every keystroke", async () => {
    const onSave = vi.fn();
    const onDraft = vi.fn();
    const { rerender } = render(<JobsTable rows={[job]} meta={meta} edits={{}} onSave={onSave} onDraft={onDraft} />);
    await userEvent.type(screen.getByLabelText(/Sponsorship note for/), "E");
    expect(onDraft).toHaveBeenCalledWith("j1", { sponsorship_note: "E" });
    expect(onSave).not.toHaveBeenCalled();
    rerender(
      <JobsTable rows={[job]} meta={meta} edits={{ j1: { sponsorship_note: "E-Verify" } }} onSave={onSave} onDraft={onDraft} />,
    );
    await userEvent.keyboard("{Enter}");
    expect(onSave).toHaveBeenCalledWith("j1", { sponsorship_note: "E-Verify" });
  });

  it("tags a company you're tracking when you haven't applied to any of its other roles", () => {
    render(<JobsTable rows={[{ ...job, watched: true }]} meta={meta} edits={{}} onSave={() => {}} onDraft={() => {}} />);
    expect(screen.getByText("Company you’re tracking")).toHaveAttribute(
      "title",
      expect.stringContaining("checked on every fetch"),
    );
  });

  it("labels Y Combinator companies with their batch", () => {
    render(<JobsTable rows={[{ ...job, yc_batch: "W24" }]} meta={meta} edits={{}} onSave={() => {}} onDraft={() => {}} />);
    expect(screen.getByText("YC W24")).toHaveAttribute("title", "Y Combinator company, batch W24");
  });

  it("marks universities as cap-exempt and government employers as government", () => {
    render(
      <JobsTable
        rows={[
          { ...job, id: "u", sector: "university" },
          { ...job, id: "g", sector: "government" },
        ]}
        meta={meta}
        edits={{}}
        onSave={() => {}}
        onDraft={() => {}}
      />,
    );
    expect(screen.getByText("University · cap-exempt")).toHaveAttribute("title", expect.stringContaining("H-1B cap"));
    expect(screen.getByText("Government")).toBeInTheDocument();
  });

  it("labels a match good or bad, and a second click clears it", async () => {
    const onLabel = vi.fn();
    const scored = { ...job, match_score: 82, match_reasons: "software role" };
    const { rerender } = render(
      <JobsTable rows={[scored]} meta={meta} edits={{}} onSave={() => {}} onDraft={() => {}} onLabel={onLabel} />,
    );
    await userEvent.click(screen.getByRole("button", { name: /Good match/ }));
    expect(onLabel).toHaveBeenLastCalledWith("j1", "good");
    rerender(
      <JobsTable
        rows={[{ ...scored, match_label: "good" }]}
        meta={meta}
        edits={{}}
        onSave={() => {}}
        onDraft={() => {}}
        onLabel={onLabel}
      />,
    );
    expect(screen.getByRole("button", { name: /Good match/ })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: /Good match/ }));
    expect(onLabel).toHaveBeenLastCalledWith("j1", null);
    await userEvent.click(screen.getByRole("button", { name: /Bad match/ }));
    expect(onLabel).toHaveBeenLastCalledWith("j1", "bad");
  });
});
