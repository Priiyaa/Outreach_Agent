"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { ApiError } from "@/lib/api";

export default function Providers({ children }: { children: React.ReactNode }) {
  const [client] = useState(() => new QueryClient({
      defaultOptions: {
        queries: {
          refetchOnWindowFocus: false,
          // The API's free server sleeps when idle and takes up to a minute to wake: keep retrying for about that
          // long instead of showing an empty board. Answers like "not found" or "sign in first" aren't retried.
          retry: (failures, error) =>
            failures < 6 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
          retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 15_000),
        },
      },
    }));
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
