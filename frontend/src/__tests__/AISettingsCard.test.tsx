import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import AISettingsCard from "@/components/AISettingsCard";
import { getLLM, setResumeText } from "@/lib/browserStore";

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

it("keeps your own key in this browser only, never sending it anywhere", async () => {
  const fetch = vi.fn();
  vi.stubGlobal("fetch", fetch);
  setResumeText("resume");
  render(<AISettingsCard />);
  expect(screen.getByText(/Drafts use this board's own key/)).toBeInTheDocument();
  expect(screen.getByText(/kept in this browser for drafts/)).toBeInTheDocument();

  await userEvent.selectOptions(screen.getByLabelText("Provider"), "openai_compatible");
  await userEvent.type(screen.getByLabelText("API key"), "gsk-mine-987654");
  await userEvent.type(screen.getByLabelText("Model"), "llama-3.3-70b");
  await userEvent.type(screen.getByLabelText("Base URL"), "https://api.groq.com/openai/v1");
  await userEvent.click(screen.getByRole("button", { name: "Save in this browser" }));
  expect(getLLM()).toEqual({
    provider: "openai_compatible",
    api_key: "gsk-mine-987654",
    model: "llama-3.3-70b",
    base_url: "https://api.groq.com/openai/v1",
  });
  expect(await screen.findByText(/Drafts use Other \(OpenAI-compatible/)).toBeInTheDocument();
  expect(screen.getByLabelText("API key")).toHaveAttribute("placeholder", expect.stringContaining("ends in 7654")); // never shown in full

  await userEvent.click(screen.getByRole("button", { name: "Remove my key" }));
  expect(getLLM()).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Forget it" }));
  expect(window.localStorage.getItem("outreach.resumeText")).toBeNull();
  expect(fetch).not.toHaveBeenCalled(); // settings never leave the browser
});
