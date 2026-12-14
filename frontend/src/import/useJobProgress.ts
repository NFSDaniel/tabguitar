// Follows the progress stream of an already-started job (import or reprocess).
import { useCallback, useEffect, useReducer, useRef } from "react";
import { type ApiClient } from "../api/client";
import { importReducer, initialImportState, isTerminalMessage, parseJobMessage, type ImportState, type JobMessage } from "./importReducer";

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

export interface JobProgressController {
  readonly state: ImportState;
  readonly cancel: () => void;
  readonly close: () => void;
  /** Connect to the job's progress stream. Called after the job is started. */
  connect: () => void;
}

/** Terminal job messages that end the stream. */
export type TerminalJobMessage = JobMessage & ({ readonly type: "done" } | { readonly type: "error" } | { readonly type: "cancelled" });

/** Valid initial statuses for a new job (must match reducer action types). */
type InitialJobStatus = "starting" | "running";

export interface UseJobProgressOptions {
  client: ApiClient;
  /** The job ID to follow. When null, the hook waits until it becomes available. When it changes, the stream is restarted. */
  jobId: string | null;
  /** Creates the progress stream; defaults to EventSource. */
  createStream?: EventStreamFactory;
  /** Called when the job finishes (done, error, or cancelled) with the terminal message. */
  onFinish?: (message: TerminalJobMessage) => void;
  /** Initial status to use when jobId transitions from null to a value. Defaults to "running". */
  initialStatus?: InitialJobStatus;
}

export function useJobProgress({
  client,
  jobId,
  createStream = browserEventStream,
  onFinish,
  initialStatus = "running",
}: UseJobProgressOptions): JobProgressController {
  const [state, dispatch] = useReducer(importReducer, initialImportState);
  const initialStatusRef = useRef(initialStatus);
  const onFinishRef = useRef(onFinish);
  const streamRef = useRef<EventStream | null>(null);
  const mountedRef = useRef(true);
  const currentJobIdRef = useRef(jobId);
  const stateRef = useRef<ImportState>(initialImportState);

  useEffect(() => {
    initialStatusRef.current = initialStatus;
  }, [initialStatus]);

  useEffect(() => {
    onFinishRef.current = onFinish;
  }, [onFinish]);

  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  const closeStream = useCallback(() => {
    streamRef.current?.close();
    streamRef.current = null;
  }, []);

  const connect = useCallback(() => {
    if (jobId === null) return;
    // Already connected? Don't create a new stream (handles React 18 strict mode double-invoke).
    if (streamRef.current !== null) return;
    mountedRef.current = true;
    const stream = createStream(client.jobEventsUrl(jobId));
    streamRef.current = stream;
    stream.onmessage = (event) => {
      const message = parseJobMessage(event.data);
      if (message === null) {
        return;
      }
      dispatch({ type: "message", message });
      if (isTerminalMessage(message)) {
        closeStream();
        if (mountedRef.current && onFinishRef.current) {
          // isTerminalMessage narrows the type to TerminalJobMessage
          onFinishRef.current(message as TerminalJobMessage);
        }
      }
    };
    stream.onerror = () => {
      if (stream.readyState === EVENT_STREAM_CLOSED) {
        closeStream();
        dispatch({ type: "failed", code: "connection_lost" });
        // Do not call onFinish for stream errors - they are transient and don't end the job.
        // The state is updated via dispatch and will be reflected in the returned state.
      }
    };
  }, [client, jobId, createStream, closeStream]);

  useEffect(() => {
    // Reset state when jobId changes.
    // When jobId goes from null -> value, start with initialStatus.
    // When jobId goes from value -> null, reset to idle.
    // When jobId goes from value -> value, full reset.
    const prevJobId = currentJobIdRef.current;
    if (jobId !== prevJobId) {
      currentJobIdRef.current = jobId;
      if (prevJobId !== null && jobId !== null) {
        // Non-null -> non-null: full reset
        dispatch({ type: "reset" });
      } else if (jobId === null) {
        // Value -> null: reset to idle
        dispatch({ type: "reset" });
      } else {
        // null -> value: start with initialStatus (always "starting" or "running")
        dispatch({ type: initialStatusRef.current });
      }
      closeStream();
    }
  }, [jobId, closeStream]);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      closeStream();
    };
  }, [closeStream]);

  const cancel = useCallback(() => {
    if (jobId === null) return;
    dispatch({ type: "cancelRequested" });
    void client.cancelJob(jobId).catch(() => {
      dispatch({ type: "cancelFailed" });
    });
  }, [client, jobId]);

  const close = useCallback(() => {
    closeStream();
  }, [closeStream]);

  return { state, cancel, close, connect };
}