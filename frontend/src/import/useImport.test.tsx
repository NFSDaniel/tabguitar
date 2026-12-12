import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeClient, jsonResponse, urlOf } from "../test/fakeApi";
import { type EventStream, EVENT_STREAM_CLOSED, useImport } from "./useImport";

/** A stream the test drives: it records what the hook did with it. */
class FakeStream implements EventStream {
  onmessage: ((event: MessageEvent<string>) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  readyState = 1;
  closed = false;

  constructor(readonly url: string) {}

  close(): void {
    this.closed = true;
    this.readyState = EVENT_STREAM_CLOSED;
  }

  send(message: unknown): void {
    this.onmessage?.(new MessageEvent("message", { data: JSON.stringify(message) }));
  }

  breakConnection(): void {
    this.readyState = EVENT_STREAM_CLOSED;
    this.onerror?.(new Event("error"));
  }
}

const request = { path: "C:\\a.mp3", tuning: "standard", guitar_source: "guitar" } as const;

function setup(startResponse: () => Response = () => jsonResponse({ job_id: "job-1" }, 202)) {
  const streams: FakeStream[] = [];
  const { client, fetchFn } = fakeClient({
    "POST /api/import": startResponse,
    "POST /api/jobs/job-1/cancel": () => new Response(null, { status: 204 }),
  });
  const hook = renderHook(() =>
    useImport({
      client,
      createStream: (url) => {
        const stream = new FakeStream(url);
        streams.push(stream);
        return stream;
      },
    }),
  );
  return { hook, streams, fetchFn };
}

describe("useImport", () => {
  it("starts the job and follows its progress stream", async () => {
    const { hook, streams } = setup();

    act(() => {
      hook.result.current.start(request);
    });
    expect(hook.result.current.state.status).toBe("starting");

    await waitFor(() => {
      expect(hook.result.current.state.status).toBe("running");
    });
    expect(streams[0]?.url).toBe("/api/jobs/job-1/events?t=test-token");

    act(() => {
      streams[0]?.send({ type: "stage", stage: "decode", state: "start" });
      streams[0]?.send({ type: "progress", stage: "decode", fraction: 0.5, overall: 0.25 });
    });
    expect(hook.result.current.state).toMatchObject({ stage: "decode", overall: 0.25 });
  });

  it("ends with the song id on done and closes the stream", async () => {
    const { hook, streams } = setup();
    act(() => {
      hook.result.current.start(request);
    });
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    act(() => {
      streams[0]?.send({ type: "done", song_id: "song-7" });
    });

    expect(hook.result.current.state).toMatchObject({ status: "done", songId: "song-7" });
    expect(streams[0]?.closed).toBe(true);
  });

  it("closes the stream on a cancelled or error message", async () => {
    const { hook, streams } = setup();
    act(() => {
      hook.result.current.start(request);
    });
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    act(() => {
      streams[0]?.send({ type: "error", code: "decode_failed", message: "x", log: null });
    });
    expect(hook.result.current.state).toMatchObject({ status: "error", errorCode: "decode_failed" });
    expect(streams[0]?.closed).toBe(true);
  });

  it("reports busy when another import is running and opens no stream", async () => {
    const { hook, streams } = setup(() => jsonResponse({ error: "busy", message: "busy" }, 409));

    act(() => {
      hook.result.current.start(request);
    });

    await waitFor(() => {
      expect(hook.result.current.state).toMatchObject({ status: "error", errorCode: "busy" });
    });
    expect(streams).toHaveLength(0);
  });

  it("reports a network failure as the network code", async () => {
    const { client } = fakeClient({});
    const failing = { ...client, startImport: () => Promise.reject(new TypeError("fetch failed")) };
    const { result } = renderHook(() => useImport({ client: failing, createStream: () => new FakeStream("x") }));

    act(() => {
      result.current.start(request);
    });

    await waitFor(() => {
      expect(result.current.state).toMatchObject({ status: "error", errorCode: "network" });
    });
  });

  it("treats a dropped stream as a lost connection, but a retrying one as still running", async () => {
    const { hook, streams } = setup();
    act(() => {
      hook.result.current.start(request);
    });
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    act(() => {
      streams[0]?.onerror?.(new Event("error"));
    });
    expect(hook.result.current.state.status).toBe("running");

    act(() => {
      streams[0]?.breakConnection();
    });
    expect(hook.result.current.state).toMatchObject({ status: "error", errorCode: "connection_lost" });
  });

  it("sends the cancel request for the running job and marks it as cancelling", async () => {
    const { hook, streams, fetchFn } = setup();
    act(() => {
      hook.result.current.start(request);
    });
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    act(() => {
      hook.result.current.cancel();
    });
    expect(hook.result.current.state.cancelling).toBe(true);
    await waitFor(() => {
      expect(fetchFn.mock.calls.some(([input]) => urlOf(input) === "/api/jobs/job-1/cancel")).toBe(true);
    });

    act(() => {
      streams[0]?.send({ type: "cancelled" });
    });
    expect(hook.result.current.state.status).toBe("cancelled");
  });

  it("closes the stream when the component unmounts", async () => {
    const { hook, streams } = setup();
    act(() => {
      hook.result.current.start(request);
    });
    await waitFor(() => {
      expect(streams).toHaveLength(1);
    });

    hook.unmount();
    expect(streams[0]?.closed).toBe(true);
  });
});
