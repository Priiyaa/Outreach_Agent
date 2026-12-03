import { getAuth } from "@/lib/auth/server";

/** Sign-in calls from the browser, proxied to Neon Auth on the same origin. 404 when sign-in isn't set up. */
type Context = { params: Promise<{ path: string[] }> };
type Handler = (request: Request, context: Context) => Promise<Response>;

function route(method: "GET" | "POST" | "PUT" | "DELETE" | "PATCH"): Handler {
  return async (request, context) => {
    const auth = getAuth();
    if (!auth) return Response.json({ error: "Sign-in isn't set up on this board." }, { status: 404 });
    const handlers = auth.handler() as unknown as Record<string, Handler>;
    return handlers[method](request, context);
  };
}

export const GET = route("GET");
export const POST = route("POST");
export const PUT = route("PUT");
export const DELETE = route("DELETE");
export const PATCH = route("PATCH");
