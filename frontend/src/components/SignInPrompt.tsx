import Link from "next/link";

/** Shown on pages about you (Profile, Applied companies) to someone who isn't signed in. */
export default function SignInPrompt({ what }: { what: string }) {
  return (
    <div className="mx-auto max-w-md space-y-3 rounded-xl border border-zinc-200 p-6 text-center dark:border-zinc-800">
      <h1 className="text-lg font-semibold">Sign in to see {what}</h1>
      <p className="text-sm text-zinc-500">
        Everyone can browse this week&rsquo;s US tech jobs. Signing in gives you your own tracking, matches ranked to your resume,
        and LinkedIn note and email drafts.
      </p>
      <Link
        href="/sign-in"
        className="inline-block rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
      >
        Sign in
      </Link>
    </div>
  );
}
