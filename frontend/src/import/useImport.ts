// Runs one import: starts the job, follows its progress stream and keeps the state for the modal.
import { useCallback, useEffect, useReducer, useRef } from "react";
import { ApiError, type ApiClient, type ImportRequest } from "../api/client";
import { importReducer, initialImportState, isTerminalMessage, parseJobMessage, type ImportState } from "./importReducer";

/** The part of EventSource the hook uses. Tests pass a fake with the same shape. */
export interface EventStream {
  onmessage: ((event: MessageEvent<string>) => void) | null;
  onerror: ((event: Event) => void) | null;
  readonly readyState: number;
  close(): void;
}

export type EventStreamFactory = (url: string) => EventStream;

/** EventSource.CLOSED: the browser gave up on the stream (it retries on its own otherwise). */
export const EVENT_STREAM_CLOSED = 2;

export const browserEventStream: EventStreamFactory = (url) => new EventSource(url);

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

/** The error code for a failed request: the server's code, or `network` when no answer came. */
function errorCodeOf(error: unknown): string {
  return error instanceof ApiError ? error.code : "network";
}

export function useImport({ client, createStream = browserEventStream }: UseImportOptions): ImportController {
  const [state, dispatch] = useReducer(importReducer, initialImportState);
  const streamRef = useRef<EventStream | null>(null);
  const jobIdRef = useRef<string | null>(null);
  const mountedRef = useRef(true);

  const closeStream = useCallback(() => {
    streamRef.current?.close();
    streamRef.current = null;
  }, []);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      closeStream();
    };
  }, [closeStream]);

  const start = useCallback(
    (request: ImportRequest) => {
      closeStream();
      jobIdRef.current = null;
      dispatch({ type: "starting" });
      client.startImport(request).then(
        (started) => {
          if (!mountedRef.current) {
            return;
          }
          jobIdRef.current = started.job_id;
          const stream = createStream(client.jobEventsUrl(started.job_id));
          streamRef.current = stream;
          stream.onmessage = (event) => {
            const message = parseJobMessage(event.data);
            if (message === null) {
              return;
            }
            dispatch({ type: "message", message });
            if (isTerminalMessage(message)) {
              // The stream ends after the terminal message: closing it here is not an error.
              closeStream();
            }
          };
          stream.onerror = () => {
            if (stream.readyState === EVENT_STREAM_CLOSED) {
              closeStream();
              dispatch({ type: "failed", code: "connection_lost" });
            }
          };
          dispatch({ type: "running" });
        },
        (error: unknown) => {
          if (mountedRef.current) {
            dispatch({ type: "failed", code: errorCodeOf(error) });
          }
        },
      );
    },
    [client, createStream, closeStream],
  );

  const cancel = useCallback(() => {
    const jobId = jobIdRef.current;
    if (jobId === null) {
      return;
    }
    dispatch({ type: "cancelRequested" });
    void client.cancelJob(jobId).catch(() => {
      dispatch({ type: "cancelFailed" });
    });
  }, [client]);

  return { state, start, cancel };
}
