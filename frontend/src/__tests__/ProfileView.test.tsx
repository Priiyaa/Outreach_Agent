import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ProfileView from "@/components/ProfileView";

const state = {
  source: "file",
  known_skills: ["go", "python", "react"],
  role_families: ["ai", "software"],
  profile: {
    years_experience: 2,
    max_years_required: 3,
    needs_sponsorship: true,
    has_phd: false,
    preferred_locations: ["chicago", "remote"],
    role_weights: { ai: 1, software: 0.5 },
    skills: { python: 3 },
  },
};
const draft = {
  profile: { ...state.profile, years_experience: 4, skills: { react: 3, go: 1 }, resume_id: 7 },
  resume: {
    id: 7,
    filename: "resume.pdf",
    size_bytes: 52000,
    pages: 1,
    sha256: "abc",
    skills: 2,
    years_experience: 4,
    uploaded_at: "2026-12-02T10:00:00+00:00",
  },
  same_file_as: null,
};

function setup() {
  const calls: { url: string; init?: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
      const url = input instanceof Request ? input.url : String(input);
      calls.push({ url, init });
      const body = url.includes("/api/profile/resume")
        ? draft
        : init?.method === "PUT"
          ? { scored: 120, strong: 9, ineligible: 5 }
          : state;
      return { ok: true, status: 200, json: async () => body };
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <ProfileView />
    </QueryClientProvider>,
  );
  return calls;
}

afterEach(() => vi.unstubAllGlobals());

describe("ProfileView", () => {
  it("fills the form from an uploaded resume and saves the reviewed profile", async () => {
    const calls = setup();
    expect(await screen.findByText("python")).toBeInTheDocument();

    const pdf = new File(["%PDF"], "resume.pdf", { type: "application/pdf" });
    await userEvent.upload(screen.getByLabelText("Resume PDF"), pdf);
    expect(await screen.findByText(/Read resume.pdf: 2 skills, 4 year\(s\)/)).toBeInTheDocument();
    expect(screen.getByText("Not saved yet")).toBeInTheDocument();
    const upload = calls.find((c) => c.url.includes("/api/profile/resume"))!;
    expect(upload.url).toContain("filename=resume.pdf");
    expect(upload.init?.body).toBe(pdf);
    expect((upload.init?.headers as Record<string, string>)["Content-Type"]).toBe("application/pdf");

    await userEvent.click(screen.getByRole("button", { name: "Remove go" }));
    await userEvent.click(screen.getByRole("button", { name: "Save and re-rank" }));
    expect(await screen.findByText(/120 jobs fit your profile, 9 of them/)).toBeInTheDocument();
    const saved = JSON.parse(calls.find((c) => c.init?.method === "PUT")!.init!.body as string);
    expect(saved.skills).toEqual({ react: 3 });
    expect(saved.years_experience).toBe(4);
    expect(saved.resume_id).toBe(7); // the profile remembers which upload it came from
  });

  it("shows the resume in use and the upload history", async () => {
    const older = {
      id: 3,
      filename: "Resume_Oct.pdf",
      size_bytes: 48000,
      pages: 1,
      sha256: "aaa",
      skills: 18,
      years_experience: 1,
      uploaded_at: "2026-10-02T10:00:00+00:00",
    };
    const current = {
      ...older,
      id: 5,
      filename: "Resume_Nov.pdf",
      sha256: "bbb",
      skills: 22,
      uploaded_at: "2026-11-20T10:00:00+00:00",
    };
    const again = { ...older, id: 6, filename: "Resume_Oct_copy.pdf", uploaded_at: "2026-11-21T10:00:00+00:00" };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        status: 200,
        json: async () => ({
          ...state,
          source: "board",
          profile: { ...state.profile, resume_id: 5 },
          resume: current,
          resumes: [again, current, older],
        }),
      })),
    );
    render(
      <QueryClientProvider client={new QueryClient()}>
        <ProfileView />
      </QueryClientProvider>,
    );
    expect(await screen.findByText("In use")).toBeInTheDocument();
    expect(screen.getAllByText("Resume_Nov.pdf").length).toBeGreaterThan(0);
    expect(screen.getByText("Upload history (3)")).toBeInTheDocument();
    expect(screen.getByText(/same file as/)).toBeInTheDocument(); // the copy is the October file again
    expect(screen.getByRole("button", { name: "Save and re-rank" })).toBeDisabled(); // nothing changed yet
  });
});
