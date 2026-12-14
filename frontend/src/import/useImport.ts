// Runs one import: starts the job, then delegates to useJobProgress to follow the stream.
import { useCallback, useEffect, useReducer, useState } from "react";
import { ApiError, type ApiClient, type ImportRequest } from "../api/client";
import { importReducer, initialImportState, type ImportState } from "./importReducer";
import { useJobProgress, type EventStreamFactory, browserEventStream } from "./useJobProgress";

export interface ImportController {
  readonly state: ImportState;
  readonly start: (request: ImportRequest) => void;
  readonly cancel: () => void;
}

export interface UseImportOptions {
  client: ApiClient;
  /** Creates the progress stream; defaults to EventSource. */
  createStream?: EventStreamFactory;
}

/** Re-export types from useJobProgress for consumers that need them. */
export type { EventStream, EventStreamFactory } from "./useJobProgress";
export { EVENT_STREAM_CLOSED, browserEventStream } from "./useJobProgress";

/** The error code for a failed request: the server's code, or `network` when no answer came. */
function errorCodeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : "network";
}

export function useImport({ client, createStream = browserEventStream }: UseImportOptions): ImportController {
  const [jobId, setJobId] = useState<string | null>(null);
  const [localState, dispatch] = useReducer(importReducer, initialImportState);

  const jobProgress = useJobProgress({
    client,
    jobId,
    createStream,
    onFinish: (message) => {
      // Dispatch the terminal message to local reducer and clear jobId
      dispatch({ type: "message", message });
      setJobId(null);
    },
    initialStatus: "running",
  });

  const start = useCallback(
    (request: ImportRequest) => {
      dispatch({ type: "starting" });
      setJobId(null); // Will trigger reset in useJobProgress
      client.startImport(request).then(
        (started) => {
          setJobId(started.job_id);
        },
        (error: unknown) => {
          const code = errorCodeOf(error);
          dispatch({ type: "failed", code });
        },
      );
    },
    [client],
  );

  // Connect to the stream when jobId becomes available
  useEffect(() => {
    if (jobId !== null) {
      jobProgress.connect();
    }
  }, [jobId, jobProgress]);

  // Use local state when no job is active (jobId is null).
  // Once a job is started (jobId is set), use jobProgress state which follows the stream.
  const state = jobId === null ? localState : jobProgress.state;

  return { state, start, cancel: jobProgress.cancel };
}
