import { describe, expect, it, vi } from "vitest";
import { ApiError, TOKEN_HEADER, createApiClient, tokenFromUrl } from "./client";
import type { ReprocessRequest } from "./client";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockFetch(response: Response) {
  return vi.fn<typeof fetch>().mockResolvedValue(response);
}

describe("tokenFromUrl", () => {
  it("reads the t query parameter", () => {
    expect(tokenFromUrl("http://127.0.0.1:52341/?t=abc_DEF-123")).toBe("abc_DEF-123");
  });

  it("returns null when the token is missing or empty", () => {
    expect(tokenFromUrl("http://127.0.0.1:52341/")).toBeNull();
    expect(tokenFromUrl("http://127.0.0.1:52341/?t=")).toBeNull();
  });
});

describe("createApiClient", () => {
  it("sends the token in the X-TabStudio-Token header", async () => {
    const fetchFn = mockFetch(jsonResponse({ ok: true, version: "1.0.0" }));
    const client = createApiClient({ token: "tok", fetchFn });

    await expect(client.getHealth()).resolves.toEqual({ ok: true, version: "1.0.0" });

    const [url, init] = fetchFn.mock.calls[0] ?? [];
    expect(url).toBe("/api/health");
    expect(init?.method).toBe("GET");
    expect(new Headers(init?.headers).get(TOKEN_HEADER)).toBe("tok");
  });

  it("sends no token header when the page had no token", async () => {
    const fetchFn = mockFetch(jsonResponse({ ok: true, version: "1.0.0" }));
    const client = createApiClient({ token: null, fetchFn });

    await client.getHealth();

    const [, init] = fetchFn.mock.calls[0] ?? [];
    expect(new Headers(init?.headers).has(TOKEN_HEADER)).toBe(false);
  });

  it("encodes the search query and sends JSON bodies", async () => {
    const fetchFn = mockFetch(jsonResponse({ latency_offset_ms: 0, default_tuning: "standard" }));
    const client = createApiClient({ token: "tok", fetchFn });

    await client.putSettings({ latency_offset_ms: 12, default_tuning: "eb" });
    const [putUrl, putInit] = fetchFn.mock.calls[0] ?? [];
    expect(putUrl).toBe("/api/settings");
    expect(putInit?.body).toBe('{"latency_offset_ms":12,"default_tuning":"eb"}');

    fetchFn.mockResolvedValueOnce(jsonResponse([]));
    await client.listSongs("a&b c");
    expect(fetchFn.mock.calls[1]?.[0]).toBe("/api/songs?q=a%26b%20c");
  });

  it("returns undefined for 204 responses", async () => {
    const fetchFn = mockFetch(new Response(null, { status: 204 }));
    const client = createApiClient({ token: "tok", fetchFn });

    await expect(client.deleteSong("song1")).resolves.toBeUndefined();
    expect(fetchFn.mock.calls[0]?.[1]?.method).toBe("DELETE");
  });

  it("throws ApiError with the status and the server's error code", async () => {
    const fetchFn = mockFetch(jsonResponse({ error: "forbidden", message: "bad token" }, 403));
    const client = createApiClient({ token: "wrong", fetchFn });

    const failure: unknown = await client.getHealth().catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 403, code: "forbidden", message: "bad token" });
  });

  it("falls back to a generic error when the body is not JSON", async () => {
    const fetchFn = mockFetch(new Response("<html>", { status: 500 }));
    const client = createApiClient({ token: "tok", fetchFn });

    const failure: unknown = await client.getHealth().catch((error: unknown) => error);
    expect(failure).toMatchObject({ status: 500, code: "http_error", message: "HTTP 500" });
  });

  it("builds tokenized media URLs that keep the folder structure", () => {
    const client = createApiClient({ token: "tok+/=", fetchFn: mockFetch(jsonResponse({})) });

    expect(client.mediaUrl("song1", "stems/guitar.flac")).toBe(
      "/media/song1/stems/guitar.flac?t=tok%2B%2F%3D",
    );
  });

  it("reads the guitar-presence check from the song folder and defaults missing source_used to guitar", async () => {
    const body = { guitar_rms: 0.02, mix_rms: 0.3, ratio: 0.07, weak: true };
    const fetchFn = mockFetch(jsonResponse(body));
    const client = createApiClient({ token: "tok", fetchFn });

    await expect(client.getGuitarPresence("song1")).resolves.toEqual({ ...body, source_used: "guitar" });
    expect(fetchFn).toHaveBeenCalledWith("/media/song1/analysis/guitar_presence.json?t=tok");
  });

  it("accepts melodic and guitar+other as source_used and rejects invalid values", async () => {
    const base = { guitar_rms: 0.02, mix_rms: 0.3, ratio: 0.07, weak: true };

    const melodic = createApiClient({
      token: "tok",
      fetchFn: mockFetch(jsonResponse({ ...base, source_used: "melodic" })),
    });
    await expect(melodic.getGuitarPresence("s")).resolves.toEqual({ ...base, source_used: "melodic" });

    const guitarOther = createApiClient({
      token: "tok",
      fetchFn: mockFetch(jsonResponse({ ...base, source_used: "guitar+other" })),
    });
    await expect(guitarOther.getGuitarPresence("s")).resolves.toEqual({ ...base, source_used: "guitar+other" });

    const invalid = createApiClient({
      token: "tok",
      fetchFn: mockFetch(jsonResponse({ ...base, source_used: "auto" })),
    });
    await expect(invalid.getGuitarPresence("s")).resolves.toBeNull();
  });

  it("treats a missing, malformed or unreachable guitar-presence check as null", async () => {
    const missing = createApiClient({ token: "tok", fetchFn: mockFetch(new Response("", { status: 404 })) });
    await expect(missing.getGuitarPresence("s")).resolves.toBeNull();

    const malformed = createApiClient({ token: "tok", fetchFn: mockFetch(jsonResponse({ weak: "yes" })) });
    await expect(malformed.getGuitarPresence("s")).resolves.toBeNull();

    const offline = createApiClient({
      token: "tok",
      fetchFn: vi.fn<typeof fetch>(() => Promise.reject(new TypeError("Failed to fetch"))),
    });
    await expect(offline.getGuitarPresence("s")).resolves.toBeNull();
  });

  it("builds tokenized SSE URLs", () => {
    const client = createApiClient({ token: "tok", fetchFn: mockFetch(jsonResponse({})) });

    expect(client.jobEventsUrl("job1")).toBe("/api/jobs/job1/events?t=tok");
  });

  it("builds media URLs without a token parameter when there is no token", () => {
    const client = createApiClient({ token: null, fetchFn: mockFetch(jsonResponse({})) });

    expect(client.mediaUrl("song1", "song.alphatex")).toBe("/media/song1/song.alphatex");
  });

  it("rejects empty, dot and dot-dot path segments", () => {
    const client = createApiClient({ token: "tok", fetchFn: mockFetch(jsonResponse({})) });

    expect(() => client.mediaUrl("s", "../x")).toThrow(/Invalid path segment/);
    expect(() => client.mediaUrl("s", "a//b")).toThrow(/Invalid path segment/);
    expect(() => client.mediaUrl("..", "f")).toThrow(/Invalid path segment/);
    expect(() => client.getSong("")).toThrow(/Invalid path segment/);
    expect(() => client.jobEventsUrl(".")).toThrow(/Invalid path segment/);
  });

  it("encodes a slash in a song id so it stays one segment", () => {
    const client = createApiClient({ token: null, fetchFn: mockFetch(jsonResponse({})) });

    expect(client.mediaUrl("a/b", "f")).toBe("/media/a%2Fb/f");
  });

  it("encodes ids containing ?, # and spaces in every URL builder", async () => {
    const fetchFn = mockFetch(jsonResponse({}));
    const client = createApiClient({ token: "tok", fetchFn });

    await client.getSong("a?b #c");
    expect(fetchFn.mock.calls[0]?.[0]).toBe("/api/songs/a%3Fb%20%23c");
    expect(client.mediaUrl("a b#?", "f.flac")).toBe("/media/a%20b%23%3F/f.flac?t=tok");
    expect(client.jobEventsUrl("j?#")).toBe("/api/jobs/j%3F%23/events?t=tok");
  });

  it("puts the token in the only query string of a tokenized URL", () => {
    const client = createApiClient({ token: "tok", fetchFn: mockFetch(jsonResponse({})) });

    const url = client.mediaUrl("a?b", "c.flac");
    expect(url).toBe("/media/a%3Fb/c.flac?t=tok");
    expect(url.split("?")).toHaveLength(2);
  });

  it("prefixes every request and URL with baseUrl", async () => {
    const fetchFn = mockFetch(jsonResponse([]));
    const client = createApiClient({ token: "tok", baseUrl: "http://127.0.0.1:9", fetchFn });

    await client.listSongs();
    expect(fetchFn.mock.calls[0]?.[0]).toBe("http://127.0.0.1:9/api/songs?q=");
    expect(client.mediaUrl("s", "song.json")).toBe("http://127.0.0.1:9/media/s/song.json?t=tok");
  });
});

describe("import, dialog, export and diagnostics", () => {
  it("returns the path chosen in the native dialog, or null when cancelled", async () => {
    const fetchFn = mockFetch(jsonResponse({ path: "C:\\music\\song.mp3" }));
    const client = createApiClient({ token: "tok", fetchFn });

    await expect(client.openAudioDialog()).resolves.toBe("C:\\music\\song.mp3");
    expect(fetchFn.mock.calls[0]?.[1]?.method).toBe("POST");
    expect(fetchFn.mock.calls[0]?.[0]).toBe("/api/dialog/open-audio");

    fetchFn.mockResolvedValueOnce(jsonResponse({ path: null }));
    await expect(client.openAudioDialog()).resolves.toBeNull();
  });

  it("posts the import request as JSON and returns the job id", async () => {
    const fetchFn = mockFetch(jsonResponse({ job_id: "job1" }, 202));
    const client = createApiClient({ token: "tok", fetchFn });
    const request = { path: "/x/a.mp3", tuning: "eb", guitar_source: "guitar+other", title: "A" } as const;

    await expect(client.startImport(request)).resolves.toEqual({ job_id: "job1" });

    const [url, init] = fetchFn.mock.calls[0] ?? [];
    expect(url).toBe("/api/import");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
    const sent = init?.body;
    expect(typeof sent === "string" ? (JSON.parse(sent) as unknown) : null).toEqual(request);
  });

  it("throws ApiError with code busy when an import is already running", async () => {
    const fetchFn = mockFetch(jsonResponse({ error: "busy", message: "busy" }, 409));
    const client = createApiClient({ token: "tok", fetchFn });

    const failure: unknown = await client
      .startImport({ path: "a.mp3", tuning: "standard", guitar_source: "guitar" })
      .catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 409, code: "busy" });
  });

  it("posts a cancel request for a job and accepts 204", async () => {
    const fetchFn = mockFetch(new Response(null, { status: 204 }));
    const client = createApiClient({ token: "tok", fetchFn });

    await expect(client.cancelJob("job1")).resolves.toBeUndefined();
    expect(fetchFn.mock.calls[0]?.[0]).toBe("/api/jobs/job1/cancel");
    expect(fetchFn.mock.calls[0]?.[1]?.method).toBe("POST");
  });

  it("reads the diagnostics", async () => {
    const body = { version: "1.0.0", os: "Windows 11", log_tail: ["line 1"] };
    const fetchFn = mockFetch(jsonResponse(body));
    const client = createApiClient({ token: "tok", fetchFn });

    await expect(client.getDiagnostics()).resolves.toEqual(body);
    expect(fetchFn.mock.calls[0]?.[0]).toBe("/api/diagnostics");
  });

  it("sends the export bytes as octet-stream with the encoded file name", async () => {
    const fetchFn = mockFetch(jsonResponse({ saved_path: "C:\\out\\My song.gp" }));
    const client = createApiClient({ token: "tok", fetchFn });
    const bytes = new Uint8Array([1, 2, 3]);

    await expect(client.exportFile("My song & more.gp", bytes)).resolves.toEqual({
      saved_path: "C:\\out\\My song.gp",
    });

    const [url, init] = fetchFn.mock.calls[0] ?? [];
    expect(url).toBe("/api/export?name=My%20song%20%26%20more.gp");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/octet-stream");
    expect(new Headers(init?.headers).get(TOKEN_HEADER)).toBe("tok");
    expect(init?.body).toBe(bytes);
  });

  it("returns null as saved_path when the user cancelled the save dialog", async () => {
    const fetchFn = mockFetch(jsonResponse({ saved_path: null }));
    const client = createApiClient({ token: "tok", fetchFn });

    await expect(client.exportFile("a.gp", new Uint8Array())).resolves.toEqual({ saved_path: null });
  });
});

describe("reprocessSong", () => {
  it("posts the reprocess request with options and returns the job id", async () => {
    const fetchFn = mockFetch(jsonResponse({ job_id: "job1" }, 200));
    const client = createApiClient({ token: "tok", fetchFn });
    const options: ReprocessRequest = { tuning: "eb", guitar_source: "guitar+other" };

    await expect(client.reprocessSong("song1", options)).resolves.toEqual({ job_id: "job1" });

    const [url, init] = fetchFn.mock.calls[0] ?? [];
    expect(url).toBe("/api/songs/song1/reprocess");
    expect(init?.method).toBe("POST");
    expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
    const sent = init?.body;
    expect(typeof sent === "string" ? (JSON.parse(sent) as unknown) : null).toEqual(options);
  });

  it("sends only the provided options (optional fields)", async () => {
    const fetchFn = mockFetch(jsonResponse({ job_id: "job1" }, 200));
    const client = createApiClient({ token: "tok", fetchFn });

    await expect(client.reprocessSong("song1", { tuning: "dropd" })).resolves.toEqual({ job_id: "job1" });

    const [, init] = fetchFn.mock.calls[0] ?? [];
    const sent = init?.body;
    expect(typeof sent === "string" ? (JSON.parse(sent) as unknown) : null).toEqual({ tuning: "dropd" });
  });

  it("throws ApiError with code busy when a job is already running", async () => {
    const fetchFn = mockFetch(jsonResponse({ error: "busy", message: "busy" }, 409));
    const client = createApiClient({ token: "tok", fetchFn });

    const failure: unknown = await client
      .reprocessSong("song1", { guitar_source: "mix" })
      .catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 409, code: "busy" });
  });

  it("throws ApiError with code not_found when the song does not exist", async () => {
    const fetchFn = mockFetch(jsonResponse({ error: "not_found", message: "Not found" }, 404));
    const client = createApiClient({ token: "tok", fetchFn });

    const failure: unknown = await client
      .reprocessSong("unknown", { tuning: "standard" })
      .catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 404, code: "not_found" });
  });

  it("throws ApiError with code invalid_request when the body has unknown fields", async () => {
    const fetchFn = mockFetch(jsonResponse({ error: "invalid_request", message: "Unknown fields: unknown" }, 400));
    const client = createApiClient({ token: "tok", fetchFn });

    const failure: unknown = await client
      .reprocessSong("song1", { unknown: "field" } as unknown as ReprocessRequest)
      .catch((error: unknown) => error);
    expect(failure).toBeInstanceOf(ApiError);
    expect(failure).toMatchObject({ status: 400, code: "invalid_request" });
  });
});
