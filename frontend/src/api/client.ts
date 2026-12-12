// Typed client for the local HTTP API (plan §4.6).
//
// Token handling: the server starts the window at `/?t=<token>`. `tokenFromUrl` reads it once at
// startup and the client keeps it in memory. The address bar is NOT rewritten: a reload must still
// find the token in the URL, and the token only lives as long as this server process. The token
// is also sent as the X-TabStudio-Token header on JSON calls, and as `?t=` on media URLs and SSE
// (EventSource cannot set headers).

export const TOKEN_HEADER = "X-TabStudio-Token";
export const TOKEN_PARAM = "t";

export interface Health {
  ok: boolean;
  version: string;
}

export interface SongSummary {
  id: string;
  title: string;
  artist: string;
  duration_sec: number;
  created_at: string;
  tuning: string;
  last_position_sec: number;
  last_speed: number;
}

/** The full song.json (plan §4.4). Typed in detail when the views need it. */
export type SongDocument = Record<string, unknown>;

export interface SongPatch {
  title?: string;
  artist?: string;
  last_position_sec?: number;
  last_speed?: number;
}

export interface Settings {
  latency_offset_ms: number;
  default_tuning: string;
}

/** An error answer from the server: HTTP status, and the `error` code from the JSON body if any. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

export interface ApiClientOptions {
  /** Session token from the URL, or null when the page was opened without one. */
  token: string | null;
  /** Origin prefix for requests. Empty means same origin (the default, also through the Vite proxy). */
  baseUrl?: string;
  /** Injectable fetch, so tests need no network. */
  fetchFn?: typeof fetch;
}

export interface ApiClient {
  getHealth(): Promise<Health>;
  listSongs(query?: string): Promise<SongSummary[]>;
  getSong(songId: string): Promise<SongDocument>;
  patchSong(songId: string, patch: SongPatch): Promise<SongDocument>;
  deleteSong(songId: string): Promise<void>;
  getSettings(): Promise<Settings>;
  putSettings(settings: Settings): Promise<Settings>;
  /** Tokenized URL of a file in a song folder, e.g. mediaUrl(id, "stems/guitar.flac"). */
  mediaUrl(songId: string, relativePath: string): string;
  /** Tokenized URL of the progress stream of an import job (SSE). */
  jobEventsUrl(jobId: string): string;
}

/** Read the `t` query parameter of a page address. Returns null when it is missing or empty. */
export function tokenFromUrl(href: string): string | null {
  const token = new URL(href).searchParams.get(TOKEN_PARAM);
  return token === null || token === "" ? null : token;
}

/**
 * Encode each path segment, keeping the slashes between segments.
 * Empty, "." and ".." segments are rejected so a value can never climb out of its folder.
 */
function encodePath(segments: string[]): string {
  return segments
    .map((segment) => {
      if (segment === "" || segment === "." || segment === "..") {
        throw new Error(`Invalid path segment: ${JSON.stringify(segment)}`);
      }
      return encodeURIComponent(segment);
    })
    .join("/");
}

/** Build a client. Pure apart from the injected fetch; no global state. */
export function createApiClient(options: ApiClientOptions): ApiClient {
  const baseUrl = options.baseUrl ?? "";
  const fetchFn = options.fetchFn ?? fetch;
  const token = options.token;

  /** Append the token as the only query parameter. `path` must not contain a query string. */
  function withToken(path: string): string {
    if (token === null) {
      return `${baseUrl}${path}`;
    }
    return `${baseUrl}${path}?${TOKEN_PARAM}=${encodeURIComponent(token)}`;
  }

  async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const headers: Record<string, string> = {};
    if (token !== null) {
      headers[TOKEN_HEADER] = token;
    }
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
    }
    const response = await fetchFn(`${baseUrl}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    if (!response.ok) {
      const { code, message } = await readError(response);
      throw new ApiError(response.status, code, message);
    }
    if (response.status === 204) {
      return undefined as T;
    }
    return (await response.json()) as T;
  }

  return {
    getHealth: () => request<Health>("GET", "/api/health"),
    listSongs: (query = "") =>
      request<SongSummary[]>("GET", `/api/songs?q=${encodeURIComponent(query)}`),
    getSong: (songId) => request<SongDocument>("GET", `/api/songs/${encodePath([songId])}`),
    patchSong: (songId, patch) =>
      request<SongDocument>("PATCH", `/api/songs/${encodePath([songId])}`, patch),
    deleteSong: async (songId) => {
      await request<unknown>("DELETE", `/api/songs/${encodePath([songId])}`);
    },
    getSettings: () => request<Settings>("GET", "/api/settings"),
    putSettings: (settings) => request<Settings>("PUT", "/api/settings", settings),
    mediaUrl: (songId, relativePath) =>
      withToken(`/media/${encodePath([songId, ...relativePath.split("/")])}`),
    jobEventsUrl: (jobId) => withToken(`/api/jobs/${encodePath([jobId])}/events`),
  };
}

async function readError(response: Response): Promise<{ code: string; message: string }> {
  const fallback = { code: "http_error", message: `HTTP ${String(response.status)}` };
  try {
    const body: unknown = await response.json();
    if (typeof body === "object" && body !== null) {
      const { error, message } = body as { error?: unknown; message?: unknown };
      return {
        code: typeof error === "string" ? error : fallback.code,
        message: typeof message === "string" ? message : fallback.message,
      };
    }
    return fallback;
  } catch {
    return fallback;
  }
}

let current: ApiClient | null = null;

/** Create the app-wide client from the page address. Called once at startup (main.tsx). */
export function initApiClient(href: string): ApiClient {
  current = createApiClient({ token: tokenFromUrl(href) });
  return current;
}

/** The app-wide client. Throws if `initApiClient` has not run. */
export function getApiClient(): ApiClient {
  if (current === null) {
    throw new Error("API client used before initApiClient()");
  }
  return current;
}
