import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

const calls: { name: string; body: unknown }[] = [];
const ok = (name: string) => async (body: unknown) => {
  calls.push({ name, body });
  return { data: {}, error: null };
};
const client = {
  forgetPassword: { emailOtp: ok("send code") },
  emailOtp: { resetPassword: ok("reset") },
  signIn: { email: ok("sign in"), social: ok("google") },
  signUp: { email: ok("sign up") },
};
vi.mock("@/lib/auth/client", () => ({ authClient: () => client, clearApiToken: () => undefined }));
const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push, refresh: () => undefined }) }));

import SignInForm from "@/components/SignInForm";

it("resets a forgotten password with an emailed code, then signs you in", async () => {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <SignInForm />
    </QueryClientProvider>,
  );
  await userEvent.click(screen.getByRole("button", { name: "Forgot password?" }));
  await userEvent.type(screen.getByLabelText("Email"), "alex@example.com");
  await userEvent.click(screen.getByRole("button", { name: "Send code" }));
  expect(await screen.findByText(/a code is on its way/)).toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("Code"), " 123456 ");
  await userEvent.type(screen.getByLabelText("New password"), "a-new-password");
  await userEvent.click(screen.getByRole("button", { name: "Set new password" }));

  await vi.waitFor(() => expect(push).toHaveBeenCalledWith("/"));
  expect(calls).toEqual([
    { name: "send code", body: { email: "alex@example.com" } },
    { name: "reset", body: { email: "alex@example.com", otp: "123456", password: "a-new-password" } },
    { name: "sign in", body: { email: "alex@example.com", password: "a-new-password" } },
  ]);
});
