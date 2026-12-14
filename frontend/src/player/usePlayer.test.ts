import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { createApiClient } from "../api/client";
import { AudioEngineError } from "../audio/engine";
import { TRACK_NAMES } from "../audio/gains";
import { type PlayerEngine, type PlayerOptions, playerErrorKey, songIdFromUrl, usePlayer } from "./usePlayer";

/** A fake engine with the same surface as AudioEngine. Only `play`/`pause` change the play state. */
function fakeEngine(overrides: Partial<{
  durationSec: number;
}> = {}) {
  let playing = false;
  let songTime = 0;
  const duration = overrides.durationSec ?? 60;

  const clockCallbacks = new Set<(event: { playing: boolean; songTime: number }) => void>();
  const endedCallbacks = new Set<() => void>();

  return {
    load: vi.fn((): Promise<void> => Promise.resolve()),
    play: vi.fn((): Promise<void> => {
      playing = true;
      return Promise.resolve();
    }),
    pause: vi.fn(() => {
      playing = false;
    }),
    seek: vi.fn((seconds: number) => {
      songTime = seconds;
    }),
    setSpeed: vi.fn(),
    setTrack: vi.fn(),
    setLatencyOffset: vi.fn(),
    songTime: vi.fn(() => songTime),
    onClock: vi.fn((cb: (event: { playing: boolean; songTime: number }) => void) => {
      clockCallbacks.add(cb);
      return () => clockCallbacks.delete(cb);
    }),
    onEnded: vi.fn((cb: () => void) => {
      endedCallbacks.add(cb);
      return () => endedCallbacks.delete(cb);
    }),
    dispose: vi.fn(),
    get durationSec() {
      return duration;
    },
    get isPlaying() {
      return playing;
    },
    // Test helpers
    _triggerClock: (event: { playing: boolean; songTime: number }) => {
      clockCallbacks.forEach((cb) => {
        cb(event);
      });
    },
    _triggerEnded: () => {
      endedCallbacks.forEach((cb) => {
        cb();
      });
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
  let engine: ReturnType<typeof fakeEngine>;
  let createEngine: () => PlayerEngine;

  beforeEach(() => {
    engine = fakeEngine();
    createEngine = (): PlayerEngine => engine;
  });

  afterEach(() => {
    vi.clearAllMocks();
    vi.useRealTimers();
  });

  function makeOptions(overrides: Partial<PlayerOptions> = {}): PlayerOptions {
    const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
    // Mock patchSong to avoid network calls in tests
    client.patchSong = vi.fn(() => Promise.resolve({}));
    return {
      client,
      fetchFn: fakeFetch(),
      createEngine,
      ...overrides,
    };
  }

  it("is idle and loads nothing without a song", () => {
    const { result } = renderHook(() => usePlayer(null, makeOptions()));
    expect(result.current.status).toBe("idle");
    expect(result.current.playback).toBeNull();
  });

  it("loads the stems and the beat map, then reports ready", async () => {
    const options = makeOptions();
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
    const options = makeOptions();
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
    const options = makeOptions();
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
    const options = makeOptions();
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
    const options = makeOptions({ fetchFn: fakeFetch(404) });
    const { result } = renderHook(() => usePlayer("song-4", options));
    await waitFor(() => {
      expect(result.current.status).toBe("error");
    });
    expect(result.current.error).toBe("player.error.generic");
    expect(result.current.playback).toBeNull();
  });

  describe("position and speed restoration", () => {
    it("restores last_position_sec and last_speed on open", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      client.listSongs = vi.fn(() =>
        Promise.resolve([
          { id: "song-restore", title: "Test", artist: "A", duration_sec: 60, created_at: "", tuning: "standard", last_position_sec: 30.5, last_speed: 0.75 },
        ]),
      );
      client.patchSong = vi.fn(() => Promise.resolve({}));
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-restore", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      // Wait for the restoration async logic (microtask)
      await act(async () => {
        await Promise.resolve();
      });

      expect(engine.seek).toHaveBeenCalledWith(30.5);
      expect(engine.setSpeed).toHaveBeenCalledWith(0.75);
      expect(result.current.speed).toBe(0.75);
      expect(result.current.position).toBe(30.5);
    });

    it("clamps position beyond duration to duration", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      client.listSongs = vi.fn(() =>
        Promise.resolve([
          { id: "song-clamp", title: "Test", artist: "A", duration_sec: 60, created_at: "", tuning: "standard", last_position_sec: 100, last_speed: 1 },
        ]),
      );
      client.patchSong = vi.fn(() => Promise.resolve({}));
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-clamp", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      await act(async () => {
        await Promise.resolve();
      });

      expect(engine.seek).toHaveBeenCalledWith(60);
      expect(result.current.position).toBe(60);
    });

    it("falls back to 1x for unsupported last_speed", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      client.listSongs = vi.fn(() =>
        Promise.resolve([
          { id: "song-speed-fallback", title: "Test", artist: "A", duration_sec: 60, created_at: "", tuning: "standard", last_position_sec: 10, last_speed: 2 },
        ]),
      );
      client.patchSong = vi.fn(() => Promise.resolve({}));
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-speed-fallback", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      await act(async () => {
        await Promise.resolve();
      });

      expect(engine.setSpeed).toHaveBeenCalledWith(1);
      expect(result.current.speed).toBe(1);
    });

    it("does not break playback when listSongs fails", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      client.listSongs = vi.fn(() => Promise.reject(new Error("network error")));
      client.patchSong = vi.fn(() => Promise.resolve({}));
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-fail", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      await act(async () => {
        await Promise.resolve();
      });

      // Should still be ready, position at 0, speed at 1
      expect(result.current.status).toBe("ready");
      expect(result.current.position).toBe(0);
      expect(result.current.speed).toBe(1);
    });

    it("does not break playback when song entry is missing from listSongs", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      client.listSongs = vi.fn(() =>
        Promise.resolve([
          { id: "other", title: "Other", artist: "B", duration_sec: 60, created_at: "", tuning: "standard", last_position_sec: 0, last_speed: 1 },
        ]),
      );
      client.patchSong = vi.fn(() => Promise.resolve({}));
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("missing", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      await act(async () => {
        await Promise.resolve();
      });

      expect(result.current.status).toBe("ready");
      expect(result.current.position).toBe(0);
      expect(result.current.speed).toBe(1);
    });
  });

  describe("save on pause", () => {
    it("patches song with position and speed when playback goes from playing to paused", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      const patchSong = vi.fn(() => Promise.resolve({}));
      client.patchSong = patchSong;
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-pause-save", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      // Start playing
      act(() => {
        result.current.toggle();
      });
      expect(engine.play).toHaveBeenCalledTimes(1);

      // Simulate clock report with playing=true
      act(() => {
        engine._triggerClock({ playing: true, songTime: 15.5 });
      });
      await waitFor(() => {
        expect(result.current.playing).toBe(true);
      });
      expect(result.current.position).toBe(15.5);

      // Pause
      act(() => {
        result.current.toggle();
      });
      expect(engine.pause).toHaveBeenCalledTimes(1);

      // Should have called patchSong with rounded position and current speed
      await waitFor(() => {
        expect(patchSong).toHaveBeenCalledWith("song-pause-save", { last_position_sec: 15.5, last_speed: 1 });
      });
    });

    it("saves on unmount even if never played", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      const patchSong = vi.fn(() => Promise.resolve({}));
      client.patchSong = patchSong;
      const options = makeOptions({ client });
      const { result, unmount } = renderHook(() => usePlayer("song-unmount-save", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      unmount();

      await waitFor(() => {
        expect(patchSong).toHaveBeenCalledWith("song-unmount-save", { last_position_sec: 0, last_speed: 1 });
      });
    });

    it("does NOT call patchSong on clock ticks while playing (no network spam)", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      const patchSong = vi.fn(() => Promise.resolve({}));
      client.patchSong = patchSong;
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-no-spam", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      // Start playing
      act(() => {
        result.current.toggle();
      });
      expect(engine.play).toHaveBeenCalledTimes(1);

      // Advance clock several times while playing
      // Mock performance.now to advance for throttle
      let perfNow = 1000;
      vi.spyOn(performance, "now").mockImplementation(() => {
        perfNow += 150; // Advance by more than CLOCK_THROTTLE_MS (100)
        return perfNow;
      });

      for (let i = 1; i <= 5; i++) {
        act(() => {
          engine._triggerClock({ playing: true, songTime: i * 10 });
        });
        await waitFor(() => {
          expect(result.current.playing).toBe(true);
        });
      }

      vi.spyOn(performance, "now").mockRestore();

      // Should NOT have called patchSong during playback
      expect(patchSong).not.toHaveBeenCalled();

      // Pause - should now call patchSong once
      act(() => {
        result.current.toggle();
      });
      expect(engine.pause).toHaveBeenCalledTimes(1);

      await waitFor(() => {
        expect(patchSong).toHaveBeenCalledTimes(1);
      });
      // Position should be the last clock event's songTime (50)
      expect(patchSong).toHaveBeenCalledWith("song-no-spam", { last_position_sec: 50, last_speed: 1 });
    });
  });

  describe("save on speed change (debounced)", () => {
    it("triggers a PATCH after speed change (debounced)", async () => {
      // Enable fake timers before render so all timeouts use fake timers
      vi.useFakeTimers();
      try {
        const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
        const patchSong = vi.fn(() => Promise.resolve({}));
        client.patchSong = patchSong;
        const options = makeOptions({ client });
        const { result } = renderHook(() => usePlayer("song-speed-save", options));

        // Wait for player to be ready by flushing microtasks
        await act(async () => {
          await Promise.resolve();
        });
        await act(async () => {
          await Promise.resolve();
        });
        expect(result.current.status).toBe("ready");

        // Change speed
        act(() => {
          result.current.setSpeed(0.5);
        });
        expect(result.current.speed).toBe(0.5);

        // Advance past debounce - should save now
        await act(async () => {
          await vi.advanceTimersByTimeAsync(1500);
        });
        // Flush microtasks
        await act(async () => {
          await Promise.resolve();
        });
        // Should have saved with the new speed
        expect(patchSong).toHaveBeenCalledWith("song-speed-save", { last_position_sec: 0, last_speed: 0.5 });
      } finally {
        vi.useRealTimers();
      }
    });

    it("does NOT call patchSong on mount (no auto-save after restore)", { timeout: 10000 }, async () => {
      vi.useFakeTimers();
      try {
        const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
        client.listSongs = vi.fn(() =>
          Promise.resolve([
            { id: "song-speed-restore", title: "Test", artist: "A", duration_sec: 60, created_at: "", tuning: "standard", last_position_sec: 30.5, last_speed: 0.75 },
          ]),
        );
        const patchSong = vi.fn(() => Promise.resolve({}));
        client.patchSong = patchSong;
        const options = makeOptions({ client });
        const { result } = renderHook(() => usePlayer("song-speed-restore", options));

        // Wait for player to be ready by flushing microtasks
        await act(async () => {
          await Promise.resolve();
        });
        await act(async () => {
          await Promise.resolve();
        });
        expect(result.current.status).toBe("ready");

        // Wait for restoration
        await act(async () => {
          await Promise.resolve();
        });

        // Advance timers past debounce window - should NOT save because speed hasn't changed from committed value
        await act(async () => {
          await vi.advanceTimersByTimeAsync(1500);
        });
        await act(async () => {
          await Promise.resolve();
        });

        // patchSong should NOT have been called (no speed change from committed value)
        expect(patchSong).not.toHaveBeenCalled();

        // Now change speed - should schedule a save
        act(() => {
          result.current.setSpeed(0.5);
        });
        expect(result.current.speed).toBe(0.5);

        // Advance past debounce - should save now
        await act(async () => {
          await vi.advanceTimersByTimeAsync(1500);
        });
        await act(async () => {
          await Promise.resolve();
        });

        expect(patchSong).toHaveBeenCalledWith("song-speed-restore", { last_position_sec: 30.5, last_speed: 0.5 });
      } finally {
        vi.useRealTimers();
      }
    });
  });

  describe("save on visibility change and unmount", () => {
    it("patches on visibilitychange to hidden", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      const patchSong = vi.fn(() => Promise.resolve({}));
      client.patchSong = patchSong;
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-vis-hidden", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      // Simulate clock report to set position
      act(() => {
        engine._triggerClock({ playing: true, songTime: 22.75 });
      });
      await waitFor(() => {
        expect(result.current.position).toBe(22.75);
      });

      // Trigger visibilitychange to hidden
      act(() => {
        Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
        document.dispatchEvent(new Event("visibilitychange"));
      });

      await waitFor(() => {
        expect(patchSong).toHaveBeenCalledWith("song-vis-hidden", { last_position_sec: 22.75, last_speed: 1 });
      });
    });

    it("patches on pagehide exactly once", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      const patchSong = vi.fn(() => Promise.resolve({}));
      client.patchSong = patchSong;
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-pagehide", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      act(() => {
        engine._triggerClock({ playing: true, songTime: 33.333 });
      });
      await waitFor(() => {
        expect(result.current.position).toBe(33.333);
      });

      act(() => {
        window.dispatchEvent(new Event("pagehide"));
      });

      await waitFor(() => {
        expect(patchSong).toHaveBeenCalledWith("song-pagehide", { last_position_sec: 33.333, last_speed: 1 });
      });

      // Should only be called once
      expect(patchSong).toHaveBeenCalledTimes(1);
    });

    it("does NOT call patchSong on visibilitychange to visible", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      const patchSong = vi.fn(() => Promise.resolve({}));
      client.patchSong = patchSong;
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-vis-visible", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      // Set position
      act(() => {
        engine._triggerClock({ playing: true, songTime: 10 });
      });
      await waitFor(() => {
        expect(result.current.position).toBe(10);
      });

      // Trigger visibilitychange to visible (should NOT save)
      act(() => {
        Object.defineProperty(document, "visibilityState", { value: "visible", configurable: true });
        document.dispatchEvent(new Event("visibilitychange"));
      });

      // Wait a bit
      await act(async () => {
        await Promise.resolve();
      });

      expect(patchSong).not.toHaveBeenCalled();
    });

    it("patches on unmount (song change) exactly once", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      const patchSong = vi.fn(() => Promise.resolve({}));
      client.patchSong = patchSong;
      const options = makeOptions({ client });
      const { result, unmount } = renderHook(() => usePlayer("song-unmount", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      act(() => {
        engine._triggerClock({ playing: true, songTime: 44.444 });
      });
      await waitFor(() => {
        expect(result.current.position).toBe(44.444);
      });

      unmount();

      await waitFor(() => {
        expect(patchSong).toHaveBeenCalledWith("song-unmount", { last_position_sec: 44.444, last_speed: 1 });
      });

      expect(patchSong).toHaveBeenCalledTimes(1);
    });

    it("does not put player in error state when patchSong fails", async () => {
      const consoleWarnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      client.patchSong = vi.fn(() => Promise.reject(new Error("network error")));
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-patch-fail", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      // Trigger a save (via pause)
      act(() => {
        result.current.toggle();
      });
      act(() => {
        engine._triggerClock({ playing: true, songTime: 10 });
      });
      await waitFor(() => {
        expect(result.current.playing).toBe(true);
      });

      act(() => {
        result.current.toggle();
      });

      // Wait for the failed patch
      await act(async () => {
        await Promise.resolve();
      });

      // Player should still be ready, not error
      expect(result.current.status).toBe("ready");
      consoleWarnSpy.mockRestore();
    });

    it("does not put player in error state when listSongs fails during restore", async () => {
      const client = createApiClient({ token: "t", fetchFn: fakeFetch() });
      client.listSongs = vi.fn(() => Promise.reject(new Error("network error")));
      client.patchSong = vi.fn(() => Promise.resolve({}));
      const options = makeOptions({ client });
      const { result } = renderHook(() => usePlayer("song-list-fail", options));

      await waitFor(() => {
        expect(result.current.status).toBe("ready");
      });

      await act(async () => {
        await Promise.resolve();
      });

      expect(result.current.status).toBe("ready");
    });
  });
});