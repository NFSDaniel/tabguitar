import { vi } from "vitest";
import { type ApiClient, createApiClient } from "../api/client";

/** Answers one request. Receives the request init, so tests can check the body or the headers. */
export type Route = (init: RequestInit | undefined) => Response | Promise<Response>;

/** The URL of a fetch input, as text. */
export function urlOf(input: RequestInfo | URL): string {
  if (typeof input === "string") {
    return input;
  }
  if (input instanceof URL) {
    return input.href;
  }
  return input.url;
}

/** A JSON response with the given status. */
export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

/**
 * An API client whose fetch answers from `routes`, keyed by "METHOD /path" (no query string).
 * Unknown routes answer 404, so a test fails visibly when it calls something it did not expect.
 */
export function fakeClient(routes: Record<string, Route>): { client: ApiClient; fetchFn: ReturnType<typeof vi.fn<typeof fetch>> } {
  const fetchFn = vi.fn<typeof fetch>((input, init) => {
    const path = urlOf(input).split("?")[0] ?? "";
    const route = routes[`${init?.method ?? "GET"} ${path}`];
    if (route === undefined) {
      return Promise.resolve(new Response("not found", { status: 404 }));
    }
    return Promise.resolve(route(init));
  });
  return { client: createApiClient({ token: "test-token", fetchFn }), fetchFn };
}
