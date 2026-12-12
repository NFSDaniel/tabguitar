import { describe, expect, it } from "vitest";
import {
  type ImportState,
  importReducer,
  initialImportState,
  isTerminalMessage,
  parseJobMessage,
} from "./importReducer";

function started(): ImportState {
  return importReducer(initialImportState, { type: "starting" });
}

describe("parseJobMessage", () => {
  it("parses each message type", () => {
    expect(parseJobMessage('{"type":"stage","stage":"separate","state":"start"}')).toEqual({
      type: "stage",
      stage: "separate",
      state: "start",
    });
    expect(parseJobMessage('{"type":"progress","stage":"decode","fraction":0.5,"overall":0.1}')).toEqual({
      type: "progress",
      stage: "decode",
      fraction: 0.5,
      overall: 0.1,
    });
    expect(parseJobMessage('{"type":"done","song_id":"s1"}')).toEqual({ type: "done", songId: "s1" });
    expect(parseJobMessage('{"type":"error","code":"too_long","message":"x","log":null}')).toEqual({
      type: "error",
      code: "too_long",
    });
    expect(parseJobMessage('{"type":"cancelled"}')).toEqual({ type: "cancelled" });
  });

  it("returns null for text that is not JSON, not an object, or not a known message", () => {
    expect(parseJobMessage("not json")).toBeNull();
    expect(parseJobMessage("[1,2]")).toBeNull();
    expect(parseJobMessage("null")).toBeNull();
    expect(parseJobMessage('{"type":"unknown"}')).toBeNull();
    expect(parseJobMessage('{"type":"stage","stage":"nope","state":"start"}')).toBeNull();
    expect(parseJobMessage('{"type":"stage","stage":"beats","state":"weird"}')).toBeNull();
    expect(parseJobMessage('{"type":"progress","stage":"beats","fraction":"x","overall":0}')).toBeNull();
    expect(parseJobMessage('{"type":"done","song_id":""}')).toBeNull();
    expect(parseJobMessage('{"type":"error"}')).toBeNull();
  });

  it("knows which messages end the stream", () => {
    expect(isTerminalMessage({ type: "done", songId: "s" })).toBe(true);
    expect(isTerminalMessage({ type: "error", code: "x" })).toBe(true);
    expect(isTerminalMessage({ type: "cancelled" })).toBe(true);
    expect(isTerminalMessage({ type: "stage", stage: "beats", state: "start" })).toBe(false);
  });
});

describe("importReducer", () => {
  it("moves from starting to running and tracks the stage and overall progress", () => {
    let state = started();
    expect(state.status).toBe("starting");

    state = importReducer(state, { type: "running" });
    expect(state.status).toBe("running");

    state = importReducer(state, {
      type: "message",
      message: { type: "progress", stage: "separate", fraction: 0.4, overall: 0.3 },
    });
    expect(state).toMatchObject({ status: "running", stage: "separate", overall: 0.3 });
  });

  it("keeps the overall progress within 0 and 1", () => {
    const state = importReducer(started(), {
      type: "message",
      message: { type: "progress", stage: "beats", fraction: 2, overall: 1.7 },
    });
    expect(state.overall).toBe(1);

    const low = importReducer(started(), {
      type: "message",
      message: { type: "progress", stage: "beats", fraction: -1, overall: Number.NaN },
    });
    expect(low.overall).toBe(0);
  });

  it("records the stage on a stage message", () => {
    const state = importReducer(started(), {
      type: "message",
      message: { type: "stage", stage: "transcribe_raw", state: "start" },
    });
    expect(state).toMatchObject({ status: "running", stage: "transcribe_raw" });
  });

  it("finishes with the song id and full progress on done", () => {
    const state = importReducer(started(), { type: "message", message: { type: "done", songId: "song-9" } });
    expect(state).toMatchObject({ status: "done", songId: "song-9", overall: 1 });
  });

  it("records the error code on error and the cancelled status on cancelled", () => {
    const failed = importReducer(started(), { type: "message", message: { type: "error", code: "model_missing" } });
    expect(failed).toMatchObject({ status: "error", errorCode: "model_missing" });

    const cancelled = importReducer(started(), { type: "message", message: { type: "cancelled" } });
    expect(cancelled.status).toBe("cancelled");
  });

  it("ignores messages after a terminal state", () => {
    const done = importReducer(started(), { type: "message", message: { type: "done", songId: "a" } });
    const after = importReducer(done, { type: "message", message: { type: "error", code: "internal" } });
    expect(after).toBe(done);
  });

  it("marks a failure from the request or the stream with its code", () => {
    expect(importReducer(started(), { type: "failed", code: "busy" })).toMatchObject({
      status: "error",
      errorCode: "busy",
    });
  });

  it("tracks a cancel request until the server answers or fails", () => {
    const running = importReducer(started(), { type: "running" });
    const requested = importReducer(running, { type: "cancelRequested" });
    expect(requested.cancelling).toBe(true);

    expect(importReducer(requested, { type: "cancelFailed" }).cancelling).toBe(false);
  });

  it("does not mark a cancel request on a finished job", () => {
    const done = importReducer(started(), { type: "message", message: { type: "done", songId: "a" } });
    expect(importReducer(done, { type: "cancelRequested" })).toBe(done);
  });

  it("resets to the initial state", () => {
    const failed = importReducer(started(), { type: "failed", code: "x" });
    expect(importReducer(failed, { type: "reset" })).toEqual(initialImportState);
  });
});
