// Main-thread handle on the audio engine (plan §4.7): decodes the stems, owns the AudioContext and the
// engine AudioWorklet, and keeps the song clock. All environment access (AudioContext, worklet node,
// fetch, wall clock) comes in through `EngineDeps`, so the state machine is tested with mocks.
import { ClockEstimator, ContextTimeSmoother, SAMPLE_RATE, isSupportedSpeed } from "./clock";
import type { ClockReport, LatencyInfo } from "./clock";
import { TRACK_NAMES, clampVolume, defaultTrackState, effectiveGains, isTrackName } from "./gains";
import type { TrackName, TrackState } from "./gains";
import type { FromWorklet, ToWorklet } from "./messages";

export type EngineState = "idle" | "loading" | "ready" | "disposed";

export type EngineErrorCode =
  | "disposed" // the engine was disposed
  | "busy" // load() while another load() is running
  | "not_ready" // play/seek/... before a successful load()
  | "invalid_speed"
  | "invalid_track"
  | "empty" // load() without stems
  | "unsupported_sample_rate" // the context does not run at 44.1 kHz
  | "fetch_failed" // a stem could not be downloaded
  | "decode_failed" // a stem is not a decodable audio file
  | "worklet_failed"; // the worklet or the WASM stretcher did not start

/** Every failure of the engine is an `AudioEngineError`; the UI picks its message from `code`. */
export class AudioEngineError extends Error {
  readonly code: EngineErrorCode;
  /** The stem the error is about, for fetch_failed / decode_failed. */
  readonly track: TrackName | null;

  constructor(code: EngineErrorCode, message: string, options?: { track?: TrackName; cause?: unknown }) {
    super(message, options?.cause === undefined ? undefined : { cause: options.cause });
    this.name = "AudioEngineError";
    this.code = code;
    this.track = options?.track ?? null;
  }
}

export interface StemSource {
  name: TrackName;
  url: string;
}

export interface ClockEvent {
  /** Song time in seconds, including the latency offset. */
  songTime: number;
  playing: boolean;
  speed: number;
}

export interface AudioBufferLike {
  readonly numberOfChannels: number;
  getChannelData(channel: number): Float32Array;
}

/** The part of an AudioContext / OfflineAudioContext the engine uses. */
export interface EngineContext {
  readonly sampleRate: number;
  readonly currentTime: number;
  readonly state: string;
  readonly outputLatency?: number;
  readonly baseLatency?: number;
  readonly audioWorklet: { addModule(url: string): Promise<void> };
  decodeAudioData(data: ArrayBuffer): Promise<AudioBufferLike>;
  resume?(): Promise<void>;
  close?(): Promise<void>;
}

export interface EngineNode {
  readonly port: {
    onmessage: ((event: { data: unknown }) => void) | null;
    postMessage(message: ToWorklet, transfer?: Transferable[]): void;
  };
  /** Connect the node output to the context destination. */
  connectOutput(): void;
  disconnect(): void;
}

export interface EngineDeps {
  createContext(): EngineContext;
  createNode(context: EngineContext): EngineNode;
  /** URL of the bundled worklet module (same origin). */
  workletUrl: string;
  fetchFn?: typeof fetch;
  /** Wall clock in milliseconds, `performance.now` by default. */
  wallClockMs?: () => number;
  /** Call `context.resume()` on play (false for an OfflineAudioContext). Default true. */
  resumeOnPlay?: boolean;
  /** Every report from the worklet, before the stale check. For the offline bench only. */
  onRawReport?: (report: ClockReport) => void;
}

type ClockListener = (event: ClockEvent) => void;

interface Waiter {
  resolve: (message: FromWorklet) => void;
  reject: (error: unknown) => void;
}

export class AudioEngine {
  private readonly deps: EngineDeps;
  private currentState: EngineState = "idle";
  private context: EngineContext | null = null;
  private node: EngineNode | null = null;
  private readonly estimator = new ClockEstimator();
  private readonly smoother = new ContextTimeSmoother();
  private readonly clockListeners = new Set<ClockListener>();
  private readonly endedListeners = new Set<() => void>();
  private readonly waiters = new Map<FromWorklet["type"], Waiter>();
  private readonly trackStates = new Map<TrackName, TrackState>(
    TRACK_NAMES.map((name) => [name, defaultTrackState(name)]),
  );
  private loadedNames: TrackName[] = [];
  private lengthFrames = 0;
  private playing = false;
  private currentSpeed = 1;
  private offsetMs = 0;

  constructor(deps: EngineDeps) {
    this.deps = deps;
  }

  get state(): EngineState {
    return this.currentState;
  }

  /** Length of the longest loaded stem, in seconds. 0 before load(). */
  get durationSec(): number {
    return this.lengthFrames / SAMPLE_RATE;
  }

  get speed(): number {
    return this.currentSpeed;
  }

  get isPlaying(): boolean {
    return this.playing;
  }

  /** Decode the stems and hand them to the worklet. Resolves when the engine is ready to play. */
  async load(stems: readonly StemSource[]): Promise<void> {
    this.assertNotDisposed();
    if (this.currentState === "loading") {
      throw new AudioEngineError("busy", "Another load() is still running");
    }
    if (stems.length === 0) {
      throw new AudioEngineError("empty", "No stems to load");
    }
    const names = stems.map((s) => s.name);
    for (const name of names) {
      if (!isTrackName(name) || names.indexOf(name) !== names.lastIndexOf(name)) {
        throw new AudioEngineError("invalid_track", `Unknown or duplicate track: ${name}`);
      }
    }
    this.currentState = "loading";
    try {
      const context = this.ensureContext();
      const node = await this.ensureNode(context);
      const decoded = await Promise.all(stems.map((stem) => this.decodeStem(context, stem)));
      this.assertNotDisposed();
      this.stopPlaying();
      const loaded = this.expect("tracks-loaded");
      node.port.postMessage(
        { type: "tracks", names, tracks: decoded },
        decoded.flatMap((channels) => channels.map((c) => c.buffer)),
      );
      const ack = await loaded;
      this.loadedNames = [...names];
      this.lengthFrames = ack.type === "tracks-loaded" ? ack.length : 0;
      this.postGains();
      this.estimator.jumpTo(0, context.currentTime);
      this.currentState = "ready";
      this.emitClock();
    } catch (error) {
      if (this.currentState === "loading") {
        this.currentState = "idle";
      }
      throw error instanceof AudioEngineError
        ? error
        : new AudioEngineError("worklet_failed", "The audio engine failed", { cause: error });
    }
  }

  async play(): Promise<void> {
    const node = this.assertReady();
    const context = this.requireContext();
    if (!this.playing) {
      this.estimator.holdAt(this.songTime());
    }
    this.playing = true;
    const epoch = this.estimator.beginCommand();
    node.port.postMessage({ type: "play", epoch });
    if (this.deps.resumeOnPlay !== false && context.state === "suspended") {
      await context.resume?.();
    }
  }

  pause(): void {
    const node = this.assertReady();
    this.estimator.freeze(this.now());
    this.playing = false;
    const epoch = this.estimator.beginCommand();
    node.port.postMessage({ type: "pause", epoch });
    this.emitClock();
  }

  /** Move to `sec` (clamped to the song). Resets the stretcher, so the first ~60 ms fade in. */
  seek(sec: number): void {
    const node = this.assertReady();
    const context = this.requireContext();
    const clamped = Number.isFinite(sec) ? Math.min(Math.max(0, sec), this.durationSec) : 0;
    const frame = Math.round(clamped * SAMPLE_RATE);
    const epoch = this.estimator.beginCommand();
    this.estimator.jumpTo(frame, context.currentTime);
    node.port.postMessage({ type: "seek", epoch, frame });
    this.emitClock();
  }

  /** 0.5, 0.75 or 1. At exactly 1 the worklet bypasses the stretcher. */
  setSpeed(speed: number): void {
    if (!isSupportedSpeed(speed)) {
      throw new AudioEngineError("invalid_speed", `Unsupported speed: ${String(speed)}`);
    }
    this.assertNotDisposed();
    this.currentSpeed = speed;
    this.node?.port.postMessage({ type: "speed", speed });
  }

  /** Set volume / mute / solo of one track. Fields left out keep their value. Works before load(). */
  setTrack(name: TrackName, change: Partial<TrackState>): void {
    this.assertNotDisposed();
    const current = this.trackStates.get(name);
    if (!current) {
      throw new AudioEngineError("invalid_track", `Unknown track: ${name}`);
    }
    this.trackStates.set(name, {
      vol: change.vol === undefined ? current.vol : clampVolume(change.vol),
      mute: change.mute ?? current.mute,
      solo: change.solo ?? current.solo,
    });
    this.postGains();
  }

  /** Latency correction in milliseconds (settings `latency_offset_ms`). */
  setLatencyOffset(ms: number): void {
    this.offsetMs = Number.isFinite(ms) ? ms : 0;
  }

  /** Song time in seconds right now (call from requestAnimationFrame). */
  songTime(): number {
    if (!this.context) {
      return 0;
    }
    return this.estimator.songTime(this.now(), this.latency());
  }

  /** Called about every 20 ms while playing, and right after seek / pause. Returns an unsubscribe function. */
  onClock(listener: ClockListener): () => void {
    this.clockListeners.add(listener);
    return () => {
      this.clockListeners.delete(listener);
    };
  }

  /** Called when playback reaches the end of the song. */
  onEnded(listener: () => void): () => void {
    this.endedListeners.add(listener);
    return () => {
      this.endedListeners.delete(listener);
    };
  }

  /** Release the audio context and the worklet. Safe to call more than once. */
  dispose(): void {
    if (this.currentState === "disposed") {
      return;
    }
    this.currentState = "disposed";
    this.playing = false;
    this.clockListeners.clear();
    this.endedListeners.clear();
    for (const waiter of this.waiters.values()) {
      waiter.reject(new AudioEngineError("disposed", "The engine was disposed"));
    }
    this.waiters.clear();
    if (this.node) {
      this.node.port.onmessage = null;
      this.node.disconnect();
      this.node = null;
    }
    const context = this.context;
    this.context = null;
    if (context?.close) {
      context.close().catch(() => undefined);
    }
  }

  // --- internals ---

  private assertNotDisposed(): void {
    if (this.currentState === "disposed") {
      throw new AudioEngineError("disposed", "The engine was disposed");
    }
  }

  private assertReady(): EngineNode {
    this.assertNotDisposed();
    if (this.currentState !== "ready" || !this.node) {
      throw new AudioEngineError("not_ready", "Load the stems first");
    }
    return this.node;
  }

  private requireContext(): EngineContext {
    if (!this.context) {
      throw new AudioEngineError("not_ready", "Load the stems first");
    }
    return this.context;
  }

  private ensureContext(): EngineContext {
    if (this.context) {
      return this.context;
    }
    const context = this.deps.createContext();
    if (context.sampleRate !== SAMPLE_RATE) {
      void context.close?.().catch(() => undefined);
      throw new AudioEngineError(
        "unsupported_sample_rate",
        `The audio context runs at ${String(context.sampleRate)} Hz, expected ${String(SAMPLE_RATE)} Hz`,
      );
    }
    this.context = context;
    return context;
  }

  private async ensureNode(context: EngineContext): Promise<EngineNode> {
    if (this.node) {
      return this.node;
    }
    try {
      await context.audioWorklet.addModule(this.deps.workletUrl);
      const node = this.deps.createNode(context);
      node.port.onmessage = (event) => {
        this.onWorkletMessage(event.data as FromWorklet);
      };
      this.node = node;
      const ready = this.expect("ready");
      node.connectOutput();
      await ready;
      return node;
    } catch (error) {
      this.node?.disconnect();
      this.node = null;
      if (error instanceof AudioEngineError) {
        throw error;
      }
      throw new AudioEngineError("worklet_failed", "The audio worklet could not start", { cause: error });
    }
  }

  /** A promise for the next worklet message of this type; a "failed" message rejects it. */
  private expect(type: FromWorklet["type"]): Promise<FromWorklet> {
    return new Promise((resolve, reject) => {
      this.waiters.set(type, { resolve, reject });
    });
  }

  private async decodeStem(context: EngineContext, stem: StemSource): Promise<Float32Array[]> {
    const fetchFn = this.deps.fetchFn ?? fetch;
    let bytes: ArrayBuffer;
    try {
      const response = await fetchFn(stem.url);
      if (!response.ok) {
        throw new Error(`HTTP ${String(response.status)}`);
      }
      bytes = await response.arrayBuffer();
    } catch (error) {
      throw new AudioEngineError("fetch_failed", `Could not download the ${stem.name} stem`, {
        track: stem.name,
        cause: error,
      });
    }
    let buffer: AudioBufferLike;
    try {
      buffer = await context.decodeAudioData(bytes);
    } catch (error) {
      throw new AudioEngineError("decode_failed", `Could not decode the ${stem.name} stem`, {
        track: stem.name,
        cause: error,
      });
    }
    // Always two channels: a mono file is played on both sides. Own copies, so the AudioBuffer can go.
    return [0, 1].map((c) => new Float32Array(buffer.getChannelData(Math.min(c, buffer.numberOfChannels - 1))));
  }

  private onWorkletMessage(message: FromWorklet): void {
    switch (message.type) {
      case "ready":
      case "tracks-loaded":
        this.resolveWaiter(message.type, message);
        break;
      case "failed":
        this.failWaiters(new AudioEngineError("worklet_failed", message.message));
        break;
      case "report":
        this.deps.onRawReport?.(message);
        if (this.estimator.accept(message)) {
          this.playing = message.playing;
          this.emitClock();
        }
        break;
      case "ended":
        if (message.epoch >= this.estimator.epoch) {
          this.playing = false;
          for (const listener of [...this.endedListeners]) {
            listener();
          }
        }
        break;
    }
  }

  private resolveWaiter(type: FromWorklet["type"], message: FromWorklet): void {
    const waiter = this.waiters.get(type);
    if (waiter) {
      this.waiters.delete(type);
      waiter.resolve(message);
    }
  }

  private failWaiters(error: AudioEngineError): void {
    const waiters = [...this.waiters.values()];
    this.waiters.clear();
    for (const waiter of waiters) {
      waiter.reject(error);
    }
  }

  private stopPlaying(): void {
    this.playing = false;
    this.estimator.beginCommand();
  }

  private postGains(): void {
    if (!this.node || this.loadedNames.length === 0) {
      return;
    }
    const states = this.loadedNames.map((name) => this.trackStates.get(name) ?? defaultTrackState(name));
    this.node.port.postMessage({ type: "gains", gains: effectiveGains(states) });
  }

  private now(): number {
    const context = this.requireContext();
    const wall = (this.deps.wallClockMs ?? (() => performance.now()))();
    return this.smoother.now(context.currentTime, wall, context.state === "running");
  }

  private latency(): LatencyInfo {
    const context = this.requireContext();
    return {
      outputLatency: context.outputLatency ?? 0,
      baseLatency: context.baseLatency ?? 0,
      offsetMs: this.offsetMs,
    };
  }

  private emitClock(): void {
    if (this.clockListeners.size === 0 || !this.context) {
      return;
    }
    const event: ClockEvent = { songTime: this.songTime(), playing: this.playing, speed: this.currentSpeed };
    for (const listener of [...this.clockListeners]) {
      listener(event);
    }
  }
}
