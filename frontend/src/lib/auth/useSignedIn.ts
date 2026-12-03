"use client";

import { SIGN_IN_ENABLED, authClient } from "./client";

export type SignedIn = {
  /** This board uses sign-in at all. */
  enabled: boolean;
  /** Someone is signed in (always true on a one-person board: it is theirs). */
  signedIn: boolean;
  /** The session is still being checked. */
  pending: boolean;
  email: string;
};

function useNeonSession(): SignedIn {
  const session = authClient().useSession();
  const user = session.data?.user;
  return { enabled: true, signedIn: Boolean(user), pending: session.isPending, email: user?.email ?? "" };
}

function useOnePersonBoard(): SignedIn {
  return { enabled: false, signedIn: true, pending: false, email: "" };
}

/** Who is using the board. Picked once at build time, so the hook order never changes between renders. */
export const useSignedIn: () => SignedIn = SIGN_IN_ENABLED ? useNeonSession : useOnePersonBoard;
