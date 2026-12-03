import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import AuthMenu from "@/components/AuthMenu";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }) }));

afterEach(() => vi.unstubAllGlobals());

function withApi(authMode: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: string | URL | Request) => {
      const url = input instanceof Request ? input.url : String(input);
      const body = url.includes("/api/meta")
        ? {
            writes_locked: authMode === "single",
            fetch_enabled: false,
            fetch_mode: "off",
            auth_mode: authMode,
            experience: [],
            sponsorship: [],
            status: {},
          }
        : url.includes("/api/auth/")
          ? null
          : {};
      return new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
    }),
  );
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthMenu />
    </QueryClientProvider>,
  );
}

it("shows Sign in when the API uses sign-in, even without the build flag", async () => {
  withApi("neon"); // NEXT_PUBLIC_SIGN_IN isn't set in tests
  expect(await screen.findByRole("link", { name: "Sign in" })).toHaveAttribute("href", "/sign-in");
});

it("keeps the access-code button on a one-person board", async () => {
  withApi("single");
  expect(await screen.findByRole("button", { name: "Unlock editing" })).toBeInTheDocument();
});
