// State of one import job, built from the messages of its progress stream (plan §4.6).
// Pure: the SSE wiring lives in useImport.ts.

export const IMPORT_STAGES = ["decode", "separate", "transcribe_raw", "beats", "build_song"] as const;
export type ImportStage = (typeof IMPORT_STAGES)[number];

/** One message of GET /api/jobs/{id}/events, already checked. */
export type JobMessage =
  | { readonly type: "stage"; readonly stage: ImportStage; readonly state: "start" | "done" | "skipped" }
  | { readonly type: "progress"; readonly stage: ImportStage; readonly fraction: number; readonly overall: number }
  | { readonly type: "done"; readonly songId: string }
  | { readonly type: "error"; readonly code: string }
  | { readonly type: "cancelled" };

export type ImportStatus = "idle" | "starting" | "running" | "done" | "error" | "cancelled";

export interface ImportState {
  readonly status: ImportStatus;
  /** The stage the job is in, or null before the first stage message. */
  readonly stage: ImportStage | null;
  /** Overall progress from 0 to 1. */
  readonly overall: number;
  /** Set when the job is done. */
  readonly songId: string | null;
  /** Error code when the job failed (server code or a client code such as `busy`). */
  readonly errorCode: string | null;
  /** True between a press of Cancel and the answer of the server. */
  readonly cancelling: boolean;
}

export const initialImportState: ImportState = {
  status: "idle",
  stage: null,
  overall: 0,
  songId: null,
  errorCode: null,
  cancelling: false,
};

export type ImportAction =
  | { readonly type: "starting" }
  | { readonly type: "running" }
  | { readonly type: "message"; readonly message: JobMessage }
  | { readonly type: "failed"; readonly code: string }
  | { readonly type: "cancelRequested" }
  | { readonly type: "cancelFailed" }
  | { readonly type: "reset" };

const TERMINAL: readonly ImportStatus[] = ["done", "error", "cancelled"];

/** True for the messages that end the stream. */
export function isTerminalMessage(message: JobMessage): boolean {
  return message.type === "done" || message.type === "error" || message.type === "cancelled";
}

function isStage(value: unknown): value is ImportStage {
  return typeof value === "string" && (IMPORT_STAGES as readonly string[]).includes(value);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/**
 * Parse one `data:` line of the progress stream. Returns null for anything that is not a known message,
 * so a malformed line is ignored instead of breaking the import view.
 */
export function parseJobMessage(data: string): JobMessage | null {
  let value: unknown;
  try {
    value = JSON.parse(data);
  } catch {
    return null;
  }
  if (!isRecord(value)) {
    return null;
  }
  switch (value.type) {
    case "stage": {
      const { stage, state } = value;
      if (!isStage(stage) || (state !== "start" && state !== "done" && state !== "skipped")) {
        return null;
      }
      return { type: "stage", stage, state };
    }
    case "progress": {
      const { stage, fraction, overall } = value;
      if (!isStage(stage) || typeof fraction !== "number" || typeof overall !== "number") {
        return null;
      }
      return { type: "progress", stage, fraction, overall };
    }
    case "done":
      return typeof value.song_id === "string" && value.song_id !== "" ? { type: "done", songId: value.song_id } : null;
    case "error":
      return typeof value.code === "string" ? { type: "error", code: value.code } : null;
    case "cancelled":
      return { type: "cancelled" };
    default:
      return null;
  }
}

/** Keep a fraction within 0 and 1. Non-finite values count as 0. */
function clampFraction(value: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }
  return Math.min(1, Math.max(0, value));
}

export function importReducer(state: ImportState, action: ImportAction): ImportState {
  switch (action.type) {
    case "starting":
      return { ...initialImportState, status: "starting" };
    case "running":
      return state.status === "starting" || state.status === "idle"
        ? { ...state, status: "running" }
        : state;
    case "failed":
      return { ...state, status: "error", errorCode: action.code, cancelling: false };
    case "cancelRequested":
      return state.status === "starting" || state.status === "running" ? { ...state, cancelling: true } : state;
    case "cancelFailed":
      return { ...state, cancelling: false };
    case "reset":
      return initialImportState;
    case "message": {
      if (TERMINAL.includes(state.status)) {
        return state;
      }
      const { message } = action;
      switch (message.type) {
        case "stage":
          return { ...state, status: "running", stage: message.stage };
        case "progress":
          return { ...state, status: "running", stage: message.stage, overall: clampFraction(message.overall) };
        case "done":
          return { ...state, status: "done", songId: message.songId, overall: 1, cancelling: false };
        case "error":
          return { ...state, status: "error", errorCode: message.code, cancelling: false };
        case "cancelled":
          return { ...state, status: "cancelled", cancelling: false };
      }
    }
  }
}
