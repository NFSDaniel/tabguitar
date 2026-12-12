import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { createApiClient } from "../api/client";
import { AudioEngineError } from "../audio/engine";
import { TRACK_NAMES } from "../audio/gains";
import { type PlayerEngine, type PlayerOptions, playerErrorKey, songIdFromUrl, usePlayer } from "./usePlayer";

/** A fake engine with the same surface as AudioEngine. Only `play`/`pause` change the play state. */
function fakeEngine() {
  let playing = false;
  return {
    load: vi.fn((): Promise<void> => Promise.resolve()),
    play: vi.fn((): Promise<void> => {
      playing = true;
      return Promise.resolve();
    }),
    pause: vi.fn(() => {
      playing = false;
    }),
    seek: vi.fn(),
    setSpeed: vi.fn(),
    setTrack: vi.fn(),
    setLatencyOffset: vi.fn(),
    songTime: vi.fn(() => 0),
    onClock: vi.fn(() => () => undefined),
    onEnded: vi.fn(() => () => undefined),
    dispose: vi.fn(),
    get durationSec() {
      return 60;
    },
    get isPlaying() {
      return playing;
    },
  };
}

const SONG = { beat_map: { beats: [{ t: 0 }, { t: 0.5 }, { t: 1 }] } };

/** Serves song.json and the settings; everything else is a 404. */
function fakeFetch(songStatus = 200) {
  return vi.fn((input: RequestInfo | URL) => {
    const url = input instanceof Request ? input.url : input instanceof URL ? input.href : input;
    if (url.includes("song.json")) {
      return Promise.resolve(new Response(JSON.stringify(SONG), { status: songStatus }));
    }
    if (url.includes("/api/settings")) {
      return Promise.resolve(new Response(JSON.stringify({ latency_offset_ms: 0, default_tuning: "standard" })));
    }
    return Promise.resolve(new Response("", { status: 404 }));
  });
}

describe("songIdFromUrl", () => {
  it("reads the song parameter of the page address", () => {
    expect(songIdFromUrl("http://127.0.0.1:1/?t=abc&song=2024-01-01_x")).toBe("2024-01-01_x");
  });

  it("returns null when the parameter is missing or empty", () => {
    expect(songIdFromUrl("http://127.0.0.1:1/?t=abc")).toBeNull();
    expect(songIdFromUrl("http://127.0.0.1:1/?song=")).toBeNull();
  });
});

describe("playerErrorKey", () => {
  it.each([
    ["fetch_failed", "player.error.fetch"],
    ["decode_failed", "player.error.decode"],
    ["worklet_failed", "player.error.worklet"],
    ["unsupported_sample_rate", "player.error.unsupported"],
    ["busy", "player.error.generic"],
  ] as const)("maps the engine error %s to a message", (code, key) => {
    expect(playerErrorKey(new AudioEngineError(code, "x"))).toBe(key);
  });

  it("uses the generic message for any other error", () => {
    expect(playerErrorKey(new Error("boom"))).toBe("player.error.generic");
  });
});

describe("usePlayer", () => {
  const engine = fakeEngine();
  const createEngine = (): PlayerEngine => engine;

  it("is idle and loads nothing without a song", () => {
    const fetchFn = fakeFetch();
    const { result } = renderHook(() => usePlayer(null, { createEngine, fetchFn }));
    expect(result.current.status).toBe("idle");
    expect(result.current.playback).toBeNull();
    expect(fetchFn).not.toHaveBeenCalled();
  });

  it("loads the stems and the beat map, then reports ready", async () => {
    const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
    const options: PlayerOptions = { client, fetchFn: fakeFetch(), createEngine };
    const { result } = renderHook(() => usePlayer("song-1", options));

    await waitFor(() => {
      expect(result.current.status).toBe("ready");
    });
    expect(engine.load).toHaveBeenCalledWith(expect.arrayContaining([expect.objectContaining({ name: "guitar" })]));
    expect(result.current.duration).toBe(60);
    expect(result.current.playback?.beatMap.beats).toHaveLength(3);
    expect(engine.setLatencyOffset).toHaveBeenCalledWith(0);
  });

  it("applies the mixer and the speed to the engine once it is ready", async () => {
    const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
    const options: PlayerOptions = { client, fetchFn: fakeFetch(), createEngine };
    const { result } = renderHook(() => usePlayer("song-2", options));
    await waitFor(() => {
      expect(result.current.status).toBe("ready");
    });

    expect(engine.setSpeed).toHaveBeenLastCalledWith(1);
    for (const track of TRACK_NAMES) {
      expect(engine.setTrack).toHaveBeenCalledWith(track, expect.objectContaining({ vol: 1 }));
    }

    act(() => {
      result.current.dispatchMixer({ type: "toggleMute", track: "guitar" });
    });
    expect(engine.setTrack).toHaveBeenLastCalledWith("click", expect.objectContaining({ mute: true }));
    expect(engine.setTrack).toHaveBeenCalledWith("guitar", expect.objectContaining({ mute: true }));
  });

  it("toggles play and pause through the engine", async () => {
    const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
    const options: PlayerOptions = { client, fetchFn: fakeFetch(), createEngine };
    const { result } = renderHook(() => usePlayer("song-3", options));
    await waitFor(() => {
      expect(result.current.status).toBe("ready");
    });

    act(() => {
      result.current.toggle();
    });
    expect(engine.play).toHaveBeenCalledTimes(1);
    expect(result.current.playing).toBe(true);

    act(() => {
      result.current.toggle();
    });
    expect(engine.pause).toHaveBeenCalledTimes(1);
    expect(result.current.playing).toBe(false);
  });

  it("applies a new latency offset to the engine of the open song", async () => {
    const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
    const options: PlayerOptions = { client, fetchFn: fakeFetch(), createEngine };
    const { result } = renderHook(() => usePlayer("song-5", options));
    await waitFor(() => {
      expect(result.current.status).toBe("ready");
    });

    act(() => {
      result.current.setLatencyOffset(42);
    });
    expect(engine.setLatencyOffset).toHaveBeenLastCalledWith(42);
  });

  it("reports a song that cannot be loaded as an error instead of throwing", async () => {
    const client = createApiClient({ token: "t", fetchFn: fakeFetch(404) });
    const options: PlayerOptions = { client, fetchFn: fakeFetch(404), createEngine };
    const { result } = renderHook(() => usePlayer("song-4", options));

    await waitFor(() => {
      expect(result.current.status).toBe("error");
    });
    expect(result.current.error).toBe("player.error.generic");
    expect(result.current.playback).toBeNull();
  });
});
