/// AudioWorklet: tracks -> gains -> sum -> ONE stretcher (Signalsmith or SoundTouch).
/// Spike code (plan.md §0.3: G4/G7 relaxed).
import { SoundTouch } from "@soundtouchjs/core";

declare const sampleRate: number;
declare const currentTime: number;
declare class AudioWorkletProcessor {
  readonly port: MessagePort;
  constructor();
}
declare function registerProcessor(name: string, ctor: new () => AudioWorkletProcessor): void;

const BLOCK = 128;
const REPORT_EVERY_BLOCKS = 7; // ~20 ms at 44.1 kHz

/** Signalsmith WASM exports we use (names from the emscripten module, package v1.3.2). */
interface SignalsmithModule {
  HEAP8: Int8Array;
  _setBuffers(channels: number, length: number): number;
  _presetDefault(channels: number, sampleRate: number): void;
  _presetCheaper(channels: number, sampleRate: number): void;
  _inputLatency(): number;
  _outputLatency(): number;
  _reset(): void;
  _seek(inputSamples: number, rate: number): void;
  _process(inputSamples: number, outputSamples: number): void;
  _main(): void;
}

type StretcherKind = "signalsmith" | "soundtouch";

/** Latency constants K (source frames), measured offline by bench.ts, see ADR-0004. */
const SIGNALSMITH_K_BIAS = { a: 0, b: 2680 };
/** SoundTouch: K(s) = 309 + 1120/s frames (fit of the offline bench at 0.5/0.75/1x; residual jitter stays). */
const soundtouchK = (s: number): number => 309 + 1120 / s;

class EngineProcessor extends AudioWorkletProcessor {
  private tracks: Float32Array[][] = []; // [track][channel]
  private length = 0;
  private gains: number[] = [];
  private smoothGains: number[] = [];
  private playing = false;
  private speed = 1;
  private bypassAtUnity = true;
  private kind: StretcherKind = "signalsmith";
  private srcPos = 0; // source frame corresponding to the start of the next output block (audible)
  private blockCounter = 0;

  // Signalsmith state
  private sm: SignalsmithModule | null = null;
  private smInLat = 0;
  private smOutLat = 0;
  private smBufLen = 0;
  private smIn: Float32Array[] = [];
  private smOut: number[] = [];
  private smPtr = 0;

  // SoundTouch state
  private st: SoundTouch | null = null;
  private stFeedPos = 0; // next source frame to feed
  private stScratch = new Float32Array(2 * 1024);
  private stOut = new Float32Array(2 * BLOCK);
  private stPrimed = false;

  private lastReport = { srcPosAudible: 0, speed: 1 };

  constructor() {
    super();
    this.port.onmessage = (e: MessageEvent) => void this.onMessage(e.data);
  }

  private async onMessage(m: Record<string, unknown>): Promise<void> {
    switch (m.type) {
      case "init-signalsmith": {
        const src = m.source as string;
        const start = src.indexOf("var SignalsmithStretch = ") + "var SignalsmithStretch = ".length;
        const end = src.indexOf("if (typeof exports === 'object'");
        const expr = src.slice(start, end).trim().replace(/;$/, "");
        const factory = new Function(`return ${expr}`)() as () => Promise<SignalsmithModule>;
        this.sm = await factory();
        this.sm._main();
        this.sm._presetDefault(2, sampleRate);
        this.smInLat = this.sm._inputLatency();
        this.smOutLat = this.sm._outputLatency();
        this.smBufLen = this.smInLat + this.smOutLat;
        this.smPtr = this.sm._setBuffers(2, this.smBufLen);
        this.st = new SoundTouch({ sampleRate });
        this.port.postMessage({
          type: "ready",
          latency: { signalsmith: { input: this.smInLat, output: this.smOutLat }, bufferLength: this.smBufLen },
        });
        break;
      }
      case "tracks": {
        this.tracks = m.tracks as Float32Array[][];
        this.length = this.tracks[0]?.[0]?.length ?? 0;
        this.gains = this.tracks.map(() => 1);
        this.smoothGains = this.gains.slice();
        break;
      }
      case "play":
        this.playing = true;
        this.resetStretcher();
        break;
      case "pause":
        this.playing = false;
        this.postReport(true);
        break;
      case "seek":
        this.srcPos = Math.max(0, Math.min(this.length, m.frame as number));
        this.resetStretcher();
        this.postReport(true);
        break;
      case "speed":
        this.speed = m.speed as number;
        break;
      case "gains":
        this.gains = m.gains as number[];
        break;
      case "stretcher":
        this.kind = m.kind as StretcherKind;
        this.resetStretcher();
        break;
      case "bypass":
        this.bypassAtUnity = m.on as boolean;
        this.resetStretcher();
        break;
    }
  }

  /** Seek / mode change: clear stretcher state so old audio does not leak into the new position. */
  private resetStretcher(): void {
    this.sm?._reset();
    if (this.st) {
      this.st.clear();
      this.stFeedPos = this.srcPos;
      this.stPrimed = false;
    }
  }

  private mixFrame(frame: number, ch: number): number {
    let acc = 0;
    for (let t = 0; t < this.tracks.length; t++) {
      const g = this.smoothGains[t] ?? 0;
      if (g === 0) continue;
      const data = this.tracks[t]![ch]!;
      acc += (data[frame] ?? 0) * g;
    }
    return acc;
  }

  /** Mix source frames [start, start+count) into dest (may start before 0 / run past the end). */
  private mixRange(start: number, count: number, dest: (ch: number, i: number, v: number) => void): void {
    for (let ch = 0; ch < 2; ch++) {
      for (let i = 0; i < count; i++) {
        const f = start + i;
        dest(ch, i, f < 0 || f >= this.length ? 0 : this.mixFrame(f, ch));
      }
    }
  }

  private postReport(force = false): void {
    if (!force && ++this.blockCounter % REPORT_EVERY_BLOCKS !== 0) return;
    this.port.postMessage({
      type: "pos",
      srcPosAudible: this.lastReport.srcPosAudible,
      contextTime: currentTime,
      speed: this.speed,
      playing: this.playing,
    });
  }

  process(_inputs: Float32Array[][], outputs: Float32Array[][]): boolean {
    const out = outputs[0]!;
    const left = out[0]!;
    const right = out[1] ?? out[0]!;
    if (!this.sm || !this.st || this.tracks.length === 0) {
      left.fill(0);
      right.fill(0);
      return true;
    }
    for (let t = 0; t < this.smoothGains.length; t++) {
      const target = this.gains[t] ?? 0;
      this.smoothGains[t] = (this.smoothGains[t] ?? 0) + 0.2 * (target - (this.smoothGains[t] ?? 0));
      if (Math.abs(target - this.smoothGains[t]!) < 1e-4) this.smoothGains[t] = target;
    }
    if (!this.playing) {
      left.fill(0);
      right.fill(0);
      this.lastReport = { srcPosAudible: this.srcPos, speed: this.speed };
      this.postReport();
      return true;
    }

    const s = this.speed;
    const bypass = this.bypassAtUnity && s === 1;
    let audible: number;
    if (bypass) {
      this.mixRange(Math.round(this.srcPos), BLOCK, (ch, i, v) => (ch === 0 ? (left[i] = v) : (right[i] = v)));
      audible = this.srcPos;
      this.stPrimed = false;
    } else if (this.kind === "signalsmith") {
      audible = this.processSignalsmith(left, right, s);
    } else {
      audible = this.processSoundTouch(left, right, s);
    }
    this.lastReport = { srcPosAudible: audible, speed: s };
    this.postReport();
    this.srcPos += s * BLOCK;
    if (this.srcPos >= this.length) {
      this.playing = false;
      this.srcPos = this.length;
      this.port.postMessage({ type: "ended" });
      this.postReport(true);
    }
    return true;
  }

  private processSignalsmith(left: Float32Array, right: Float32Array, s: number): number {
    const sm = this.sm!;
    const end = Math.round(this.srcPos) + this.smInLat;
    const start = end - this.smBufLen;
    const mem = sm.HEAP8.buffer;
    const bytes = this.smBufLen * 4;
    const inL = new Float32Array(mem, this.smPtr, this.smBufLen);
    const inR = new Float32Array(mem, this.smPtr + bytes, this.smBufLen);
    this.mixRange(start, this.smBufLen, (ch, i, v) => (ch === 0 ? (inL[i] = v) : (inR[i] = v)));
    sm._seek(this.smBufLen, s);
    sm._process(0, BLOCK);
    const mem2 = sm.HEAP8.buffer;
    left.set(new Float32Array(mem2, this.smPtr + bytes * 2, BLOCK));
    right.set(new Float32Array(mem2, this.smPtr + bytes * 3, BLOCK));
    // The stretcher output at this block corresponds to source `end - K`.
    return end - (SIGNALSMITH_K_BIAS.a + SIGNALSMITH_K_BIAS.b * s) - this.smInLat;
  }

  private processSoundTouch(left: Float32Array, right: Float32Array, s: number): number {
    const st = this.st!;
    if (!this.stPrimed) {
      this.stFeedPos = Math.round(this.srcPos);
      st.clear();
      st.stretch.tempo = s;
      this.stPrimed = true;
    }
    st.stretch.tempo = s;
    let guard = 0;
    while (st.outputBuffer.frameCount < BLOCK && guard++ < 64) {
      const n = Math.max(16, Math.ceil(BLOCK * s));
      if (this.stScratch.length < 2 * n) this.stScratch = new Float32Array(2 * n);
      const sc = this.stScratch;
      this.mixRange(this.stFeedPos, n, (ch, i, v) => (sc[2 * i + ch] = v));
      st.inputBuffer.putSamples(sc, 0, n);
      st.process();
      this.stFeedPos += n;
    }
    const have = Math.min(BLOCK, st.outputBuffer.frameCount);
    this.stOut.fill(0);
    st.outputBuffer.extract(this.stOut, 0, have);
    st.outputBuffer.receive(have);
    for (let i = 0; i < BLOCK; i++) {
      left[i] = this.stOut[2 * i]!;
      right[i] = this.stOut[2 * i + 1]!;
    }
    const pendingIn = st.stretch.inputBuffer?.frameCount ?? 0;
    const pendingOut = st.outputBuffer.frameCount;
    // source position of the first sample of this block
    return (
      this.stFeedPos -
      pendingIn -
      pendingOut * s -
      BLOCK * s -
      soundtouchK(s)
    );
  }
}

registerProcessor("tabstudio-engine", EngineProcessor);
