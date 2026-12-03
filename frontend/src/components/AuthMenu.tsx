"use client";

import { useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { authClient, clearApiToken } from "@/lib/auth/client";
import { useSignedIn } from "@/lib/auth/useSignedIn";
import UnlockControl from "./UnlockControl";

/** The header's account area: Sign in / your email and Sign out when the board uses sign-in, else the access code. */
export default function AuthMenu() {
  const who = useSignedIn();
  const router = useRouter();
  const queryClient = useQueryClient();
  if (!who.enabled) return <UnlockControl />;
  if (who.pending) return null;
  if (!who.signedIn) {
    return (
      <Link
        href="/sign-in"
        className="rounded-md border border-zinc-300 px-3 py-1.5 text-sm font-medium hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
      >
        Sign in
      </Link>
    );
  }
  return (
    <div className="flex items-center gap-3 text-sm">
      <span className="max-w-48 truncate text-zinc-600 dark:text-zinc-400" title={who.email}>
        {who.email}
      </span>
      <button
        onClick={async () => {
          await authClient().signOut();
          clearApiToken();
          queryClient.clear();
          router.push("/");
          router.refresh();
        }}
        className="rounded-md border border-zinc-300 px-3 py-1.5 hover:bg-zinc-100 dark:border-zinc-700 dark:hover:bg-zinc-900"
      >
        Sign out
      </button>
    </div>
  );
}
