"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { SIGN_IN_ENABLED, authClient, noteSignedIn } from "./client";

export type SignedIn = {
  /** This board uses sign-in at all. */
  enabled: boolean;
  /** Someone is signed in (always true on a one-person board: it is theirs). */
  signedIn: boolean;
  /** Still finding out (whether the board uses sign-in, or who is signed in). */
  pending: boolean;
  email: string;
};

/** Who is using the board. Sign-in is on when this build says so or when the API does (its /api/meta auth_mode), so
 * the two never disagree. The session hook always runs, keeping the order of hooks the same on every render. */
export function useSignedIn(): SignedIn {
  const meta = useQuery({ queryKey: ["meta"], queryFn: api.meta, staleTime: Infinity });
  const session = authClient().useSession();
  const enabled = SIGN_IN_ENABLED || meta.data?.auth_mode === "neon";
  if (!SIGN_IN_ENABLED && meta.isPending) return { enabled: false, signedIn: false, pending: true, email: "" };
  if (!enabled) return { enabled: false, signedIn: true, pending: false, email: "" };
  const user = session.data?.user;
  if (user) noteSignedIn(); // before the queries keyed on your email ask again with your token
  return { enabled: true, signedIn: Boolean(user), pending: session.isPending, email: user?.email ?? "" };
}
