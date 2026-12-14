// The player hook (plan §4.7, §4.8): owns one audio engine per open song, its beat map, the mixer and
// the transport state. Everything the screen shows about playback comes from here.
import { useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";
import { type ApiClient, getApiClient } from "../api/client";
import { type Speed, isSupportedSpeed } from "../audio/clock";
import { createAudioEngine, stemSources } from "../audio/defaultEngine";
import { type AudioEngine, AudioEngineError } from "../audio/engine";
import { TRACK_NAMES } from "../audio/gains";
import { type MessageKey } from "../i18n/t";
import { type MixerAction, type MixerState, initialMixerState, mixerReducer } from "../mixer/mixerReducer";
import { type CursorClock } from "../sync/cursorLoop";
import { type BeatMap, beatMapFromSong } from "../sync/sync";

/** The part of the audio engine the player uses. Tests pass a fake with the same shape. */
export type PlayerEngine = Pick<
  AudioEngine,
  "load" | "play" | "pause" | "seek" | "setSpeed" | "setTrack" | "setLatencyOffset" | "songTime" | "onClock" | "onEnded" | "dispose" | "durationSec" | "isPlaying"
>;

export interface PlayerOptions {
  /** API client; defaults to the app-wide client. Only read when a song is open. */
  client?: ApiClient;
  /** Fetch for song.json; defaults to the global fetch. */
  fetchFn?: typeof fetch;
  /** Engine factory; defaults to the browser engine. */
  createEngine?: () => PlayerEngine;
}

/** What the cursor needs once the audio is ready: the song clock and the beat map. */
export interface Playback {
  readonly clock: CursorClock;
  readonly beatMap: BeatMap;
}

export interface PlayerApi {
  /** "idle" with no song open, "loading" until the audio and beat map are ready. */
  status: "idle" | "loading" | "ready" | "error";
  /** Message key of the failure to show, or null. */
  error: MessageKey | null;
  playing: boolean;
  /** Song position in seconds. */
  position: number;
  /** Length of the song in seconds, 0 until loaded. */
  duration: number;
  speed: Speed;
  mixer: MixerState;
  /** Null until the audio is ready. */
  playback: Playback | null;
  toggle: () => void;
  seek: (seconds: number) => void;
  setSpeed: (speed: Speed) => void;
  /** Apply a new latency offset (ms) to the open song's engine, e.g. after Settings was saved. */
  setLatencyOffset: (ms: number) => void;
  dispatchMixer: (action: MixerAction) => void;
}

/** State of one song's audio. Replaced as a whole, and ignored when it belongs to another song. */
interface LoadState {
  readonly songId: string;
  readonly status: "loading" | "ready" | "error";
  readonly engine: PlayerEngine | null;
  readonly beatMap: BeatMap | null;
  readonly error: MessageKey | null;
  readonly playing: boolean;
  readonly position: number;
  readonly duration: number;
}

/** Position updates from the engine clock are throttled to this interval while playing, in milliseconds. */
const CLOCK_THROTTLE_MS = 100;

/** Debounce for speed-change saves, in milliseconds. */
const SPEED_SAVE_DEBOUNCE_MS = 1000;

/** Default playback speed (1x). */
const DEFAULT_SPEED: Speed = 1;

/** Round position to 3 decimal places for storage. */
function roundPosition(seconds: number): number {
  return Math.round(seconds * 1000) / 1000;
}

/** Clamp position to [0, duration]. */
function clampPosition(seconds: number, duration: number): number {
  if (duration <= 0) return 0;
  return Math.max(0, Math.min(seconds, duration));
}

/** Best-effort save: logs a warning once per session if the promise rejects. */
let hasLoggedSaveError = false;
function saveBestEffort(promise: Promise<unknown>): void {
  promise.catch((error: unknown) => {
    if (!hasLoggedSaveError) {
      hasLoggedSaveError = true;
      console.warn("[TabStudio] Failed to save playback position:", error);
    }
  });
}

const browserFetch: typeof fetch = (input, init) => fetch(input, init);

/** The song id from the `song` query parameter of the page address, or null. */
export function songIdFromUrl(href: string): string | null {
  const value = new URL(href).searchParams.get("song");
  return value === null || value === "" ? null : value;
}

/** Message key for a failure of the audio. Engine errors are told apart by their code. */
export function playerErrorKey(error: unknown): MessageKey {
  if (error instanceof AudioEngineError) {
    switch (error.code) {
      case "fetch_failed":
        return "player.error.fetch";
      case "decode_failed":
        return "player.error.decode";
      case "worklet_failed":
        return "player.error.worklet";
      case "unsupported_sample_rate":
        return "player.error.unsupported";
      default:
        return "player.error.generic";
    }
  }
  return "player.error.generic";
}

async function loadBeatMap(client: ApiClient, songId: string, fetchFn: typeof fetch): Promise<BeatMap> {
  const response = await fetchFn(client.mediaUrl(songId, "song.json"));
  if (!response.ok) {
    throw new Error(`song.json: HTTP ${String(response.status)}`);
  }
  const song: unknown = await response.json();
  return beatMapFromSong(song);
}

function loadingState(songId: string): LoadState {
  return { songId, status: "loading", engine: null, beatMap: null, error: null, playing: false, position: 0, duration: 0 };
}

/** Playback state for the song with id `songId` (null: no song). */
export function usePlayer(songId: string | null, options: PlayerOptions = {}): PlayerApi {
  const { client: clientOption, fetchFn = browserFetch, createEngine = createAudioEngine } = options;
  const [loaded, setLoaded] = useState<LoadState | null>(null);
  const [speed, setSpeedState] = useState<Speed>(DEFAULT_SPEED);
  const [mixer, dispatchMixer] = useReducer(mixerReducer, undefined, initialMixerState);

  const current = loaded !== null && loaded.songId === songId ? loaded : null;
  const engine = current?.engine ?? null;
  const beatMap = current?.beatMap ?? null;

  // Refs to track latest position, speed, playing for saves, avoiding re-runs on clock ticks.
  const positionRef = useRef(current?.position ?? 0);
  const speedRef = useRef(speed);
  const playingRef = useRef(current?.playing ?? false);
  // Ref to track the last speed that was successfully committed to the server.
  // Initialized to default speed so that restoration to a different speed doesn't trigger a save.
  const committedSpeedRef = useRef<Speed>(DEFAULT_SPEED);

  useEffect(() => {
    positionRef.current = current?.position ?? 0;
  }, [current?.position]);

  useEffect(() => {
    speedRef.current = speed;
  }, [speed]);

  useEffect(() => {
    playingRef.current = current?.playing ?? false;
  }, [current?.playing]);

  // One engine per open song: created when the song opens, disposed when it closes or changes.
  useEffect(() => {
    if (songId === null) {
      return;
    }
    const id = songId;
    const client = clientOption ?? getApiClient();
    const audio = createEngine();
    // An object, so the flag is not narrowed to `true` by control-flow analysis across awaits.
    const life = { active: true };
    // A function, so each check reads the flag again after an await.
    const isActive = (): boolean => life.active;

    void (async () => {
      try {
        const [map] = await Promise.all([loadBeatMap(client, id, fetchFn), audio.load(stemSources(client, id))]);
        if (!isActive()) {
          return;
        }
        const settings = await client.getSettings().catch(() => null);
        if (!isActive()) {
          return;
        }
        if (settings !== null) {
          audio.setLatencyOffset(settings.latency_offset_ms);
        }
        const duration = audio.durationSec;
        setLoaded({
          songId: id,
          status: "ready",
          engine: audio,
          beatMap: map,
          error: null,
          playing: false,
          position: 0,
          duration,
        });

        // Restore saved position and speed for this song (best effort).
        void (async () => {
          try {
            const songs = await client.listSongs();
            const entry = songs.find((s) => s.id === id);
            if (!entry) return;
            const restoredPosition = clampPosition(entry.last_position_sec, duration);
            const restoredSpeed = isSupportedSpeed(entry.last_speed) ? entry.last_speed : DEFAULT_SPEED;
            audio.seek(restoredPosition);
            if (restoredSpeed !== DEFAULT_SPEED) {
              // Update committedSpeedRef BEFORE setSpeedState so the speed-change effect
              // sees the new speed as already committed and doesn't schedule a save.
              committedSpeedRef.current = restoredSpeed;
              audio.setSpeed(restoredSpeed);
              setSpeedState(restoredSpeed);
            }
            // Update the position in state to reflect the restored position.
            setLoaded((previous) =>
              previous?.engine === audio ? { ...previous, position: restoredPosition } : previous,
            );
          } catch {
            // Best effort: ignore errors, playback continues from 0 at 1x.
          }
        })();
      } catch (error: unknown) {
        if (isActive()) {
          setLoaded({ ...loadingState(id), status: "error", error: playerErrorKey(error) });
        }
      }
    })();

    return () => {
      life.active = false;
      audio.dispose();
      setLoaded(null);
    };
  }, [songId, clientOption, createEngine, fetchFn]);

  // Speed and mixer belong to the user, not to the song: they are applied to every engine that is ready.
  useEffect(() => {
    if (engine === null) {
      return;
    }
    engine.setSpeed(speed);
    for (const track of TRACK_NAMES) {
      engine.setTrack(track, mixer[track]);
    }
  }, [engine, mixer, speed]);

  // Position and play state follow the engine clock. Position is throttled while playing.
  useEffect(() => {
    if (engine === null) {
      return;
    }
    let lastUpdate = Number.NEGATIVE_INFINITY;
    const stopClock = engine.onClock((event) => {
      const at = performance.now();
      if (event.playing && at - lastUpdate < CLOCK_THROTTLE_MS) {
        return;
      }
      lastUpdate = at;
      setLoaded((previous) =>
        previous?.engine === engine ? { ...previous, playing: event.playing, position: event.songTime } : previous,
      );
    });
    const stopEnded = engine.onEnded(() => {
      setLoaded((previous) => (previous?.engine === engine ? { ...previous, playing: false } : previous));
    });
    return () => {
      stopClock();
      stopEnded();
    };
  }, [engine]);

  // Save on play -> pause transition.
  const prevPlayingRef = useRef(current?.playing ?? false);
  useEffect(() => {
    if (engine === null || songId === null) return;
    const wasPlaying = prevPlayingRef.current;
    const isPlaying = current?.playing ?? false;
    prevPlayingRef.current = isPlaying;
    if (wasPlaying && !isPlaying) {
      const client = clientOption ?? getApiClient();
      const position = roundPosition(positionRef.current);
      saveBestEffort(client.patchSong(songId, { last_position_sec: position, last_speed: speedRef.current }));
    }
  }, [current?.playing, engine, songId, clientOption]);

  // Save on speed change (debounced) — only when speed actually changes from a previously committed value.
  const speedSaveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (engine === null || songId === null) return;
    if (speed === committedSpeedRef.current) return; // No actual change from last committed value
    if (speedSaveTimerRef.current !== null) {
      clearTimeout(speedSaveTimerRef.current);
    }
    speedSaveTimerRef.current = setTimeout(() => {
      const client = clientOption ?? getApiClient();
      const position = roundPosition(positionRef.current);
      saveBestEffort(client.patchSong(songId, { last_position_sec: position, last_speed: speed }));
      committedSpeedRef.current = speed;
    }, SPEED_SAVE_DEBOUNCE_MS);
    return () => {
      if (speedSaveTimerRef.current !== null) {
        clearTimeout(speedSaveTimerRef.current);
        speedSaveTimerRef.current = null;
      }
    };
  }, [speed, engine, songId, clientOption]);

  // Save on pagehide / visibilitychange (document hidden) and on unmount / song change.
  // Stable dependencies: songId, clientOption only. Latest position/speed read from refs.
  useEffect(() => {
    if (songId === null) return;
    const client = clientOption ?? getApiClient();

    const saveNow = () => {
      const position = roundPosition(positionRef.current);
      saveBestEffort(client.patchSong(songId, { last_position_sec: position, last_speed: speedRef.current }));
    };

    const onVisibilityChange = () => {
      if (document.visibilityState === "hidden") {
        saveNow();
      }
    };
    const onPageHide = () => {
      saveNow();
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("pagehide", onPageHide);

    return () => {
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("pagehide", onPageHide);
      // Save when the song changes or the hook unmounts.
      saveNow();
    };
  }, [songId, clientOption]);

  const toggle = useCallback(() => {
    if (engine === null) {
      return;
    }
    if (engine.isPlaying) {
      engine.pause();
    } else {
      void engine.play().catch((error: unknown) => {
        setLoaded((previous) => (previous?.engine === engine ? { ...previous, error: playerErrorKey(error) } : previous));
      });
    }
    const playing = engine.isPlaying;
    setLoaded((previous) => (previous?.engine === engine ? { ...previous, playing } : previous));
  }, [engine]);

  const seek = useCallback(
    (seconds: number) => {
      engine?.seek(seconds);
    },
    [engine],
  );

  const setSpeed = useCallback((next: Speed) => {
    setSpeedState(next);
  }, []);

  const setLatencyOffset = useCallback(
    (ms: number) => {
      engine?.setLatencyOffset(ms);
    },
    [engine],
  );

  const playback = useMemo<Playback | null>(
    () => (engine !== null && beatMap !== null ? { clock: engine, beatMap } : null),
    [engine, beatMap],
  );

  return {
    status: songId === null ? "idle" : (current?.status ?? "loading"),
    error: current?.error ?? null,
    playing: current?.playing ?? false,
    position: current?.position ?? 0,
    duration: current?.duration ?? 0,
    speed,
    mixer,
    playback,
    toggle,
    seek,
    setSpeed,
    setLatencyOffset,
    dispatchMixer,
  };
}