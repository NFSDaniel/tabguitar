// AudioWorklet: all tracks -> per-track gains -> sum -> ONE Signalsmith Stretch (bypassed at exactly 1.0x).
// Ported from Spike B (ADR-0003, ADR-0004). The Signalsmith WASM factory is a vendored file (vendor/),
// bundled into this worklet by Vite: no eval, no `new Function`, no request for a separate .wasm.
import { REPORT_EVERY_BLOCKS, audibleSrcPos, isBypass } from "./clock";
import type { FromWorklet, ToWorklet } from "./messages";
import { WORKLET_PROCESSOR_NAME } from "./messages";
import SignalsmithStretch from "./vendor/signalsmith-stretch/SignalsmithStretch.js";
import type { SignalsmithModule } from "./vendor/signalsmith-stretch/SignalsmithStretch.js";

// The AudioWorkletGlobalScope is not part of lib.dom.
declare const sampleRate: number;
declare const currentTime: number;
declare class AudioWorkletProcessor {
  readonly port: MessagePort;
  constructor();
}
declare function registerProcessor(name: string, ctor: new () => AudioWorkletProcessor): void;

const BLOCK = 128;
/** One-pole smoothing of gain changes per block (avoids clicks on Mute/Solo). */
const GAIN_SMOOTHING = 0.2;

class EngineProcessor extends AudioWorkletProcessor {
  private tracks: Float32Array[][] = []; // [track][channel]
  private length = 0;
  private gains: number[] = [];
  private smoothGains: number[] = [];
  private playing = false;
  private speed = 1;
  private epoch = 0;
  /** Source frame at the stretcher input for the start of the next output block. */
  private srcPos = 0;
  private blockCounter = 0;
  private lastAudible = 0;
  private lastBlockSpeed = 1;
  private wasBypass = true;

  private sm: SignalsmithModule | null = null;
  private inputLatency = 0;
  private bufLen = 0;
  private bufPtr = 0;

  constructor() {
    super();
    this.port.onmessage = (e: MessageEvent<ToWorklet>) => {
      this.onMessage(e.data);
    };
    void this.initStretcher();
  }

  private send(message: FromWorklet): void {
    this.port.postMessage(message);
  }

  private async initStretcher(): Promise<void> {
    try {
      const sm = await SignalsmithStretch();
      sm._main();
      sm._presetDefault(2, sampleRate); // default preset: block 120 ms (ADR-0003)
      this.inputLatency = sm._inputLatency();
      this.bufLen = this.inputLatency + sm._outputLatency();
      this.bufPtr = sm._setBuffers(2, this.bufLen);
      this.sm = sm;
      this.send({ type: "ready", inputLatency: this.inputLatency, outputLatency: sm._outputLatency() });
    } catch (error) {
      this.send({ type: "failed", message: error instanceof Error ? error.message : String(error) });
    }
  }

  private onMessage(m: ToWorklet): void {
    switch (m.type) {
      case "tracks":
        this.tracks = m.tracks;
        this.length = m.tracks.reduce((longest, t) => Math.max(longest, t[0]?.length ?? 0), 0);
        this.gains = m.tracks.map(() => 0);
        this.smoothGains = this.gains.slice();
        this.playing = false;
        this.srcPos = 0;
        this.sm?._reset();
        this.send({ type: "tracks-loaded", length: this.length });
        break;
      case "gains":
        this.gains = m.gains;
        break;
      case "play":
        this.epoch = m.epoch;
        this.playing = true;
        this.sm?._reset();
        break;
      case "pause":
        this.epoch = m.epoch;
        if (this.playing) {
          // Output stops at once, so the last audible position is where playback resumes from: the
          // clock does not jump forward by ~60 ms * speed at pause and no audio is skipped on resume
          // (a refinement of ADR-0004, which reported srcPos here).
          this.srcPos = Math.max(0, audibleSrcPos(this.srcPos, this.lastBlockSpeed));
          this.lastAudible = this.srcPos;
        }
        this.playing = false;
        this.report();
        break;
      case "seek":
        this.epoch = m.epoch;
        this.srcPos = Math.max(0, Math.min(this.length, m.frame));
        this.lastAudible = this.srcPos;
        this.sm?._reset(); // seek = stretcher reset (ADR-0003)
        this.report();
        break;
      case "speed":
        this.speed = m.speed;
        break;
    }
  }

  private report(): void {
    this.send({
      type: "report",
      srcPosAudible: this.lastAudible,
      contextTime: currentTime,
      speed: this.speed,
      playing: this.playing,
      epoch: this.epoch,
    });
  }

  private mixFrame(frame: number, channel: number): number {
    let acc = 0;
    for (let t = 0; t < this.tracks.length; t++) {
      const g = this.smoothGains[t] ?? 0;
      if (g === 0) {
        continue;
      }
      const track = this.tracks[t];
      const data = track?.[channel];
      acc += (data?.[frame] ?? 0) * g;
    }
    return acc;
  }

  /** Mix source frames [start, start+count) into dest; frames outside the song are silence. */
  private mixRange(start: number, count: number, channel: number, dest: Float32Array): void {
    for (let i = 0; i < count; i++) {
      const f = start + i;
      dest[i] = f < 0 || f >= this.length ? 0 : this.mixFrame(f, channel);
    }
  }

  process(_inputs: Float32Array[][], outputs: Float32Array[][]): boolean {
    const out = outputs[0];
    const left = out?.[0];
    if (!out || !left) {
      return true;
    }
    const right = out[1] ?? left;
    left.fill(0);
    right.fill(0);
    if (!this.sm || this.tracks.length === 0) {
      return true;
    }
    for (let t = 0; t < this.smoothGains.length; t++) {
      const current = this.smoothGains[t] ?? 0;
      const target = this.gains[t] ?? 0;
      const next = current + GAIN_SMOOTHING * (target - current);
      this.smoothGains[t] = Math.abs(target - next) < 1e-4 ? target : next;
    }
    if (!this.playing) {
      this.lastAudible = this.srcPos;
      this.tickReport();
      return true;
    }

    const bypass = isBypass(this.speed);
    if (bypass !== this.wasBypass) {
      this.sm._reset(); // switching between exact copy and the stretcher starts the stretcher clean
      this.wasBypass = bypass;
    }
    if (bypass) {
      this.mixRange(Math.round(this.srcPos), BLOCK, 0, left);
      this.mixRange(Math.round(this.srcPos), BLOCK, 1, right);
    } else {
      this.stretchBlock(left, right, this.speed);
    }
    this.lastAudible = audibleSrcPos(this.srcPos, this.speed);
    this.lastBlockSpeed = this.speed;
    this.tickReport();
    this.srcPos += this.speed * BLOCK;
    if (this.srcPos >= this.length) {
      this.playing = false;
      this.srcPos = this.length;
      this.lastAudible = this.srcPos;
      this.send({ type: "ended", epoch: this.epoch });
      this.report();
    }
    return true;
  }

  /** Feed the window [end - bufLen, end), end = round(srcPos) + inputLatency, then pull one block. */
  private stretchBlock(left: Float32Array, right: Float32Array, speed: number): void {
    const sm = this.sm;
    if (!sm) {
      return;
    }
    const end = Math.round(this.srcPos) + this.inputLatency;
    const start = end - this.bufLen;
    const bytes = this.bufLen * 4;
    const heap = sm.HEAP8.buffer;
    this.mixRange(start, this.bufLen, 0, new Float32Array(heap, this.bufPtr, this.bufLen));
    this.mixRange(start, this.bufLen, 1, new Float32Array(heap, this.bufPtr + bytes, this.bufLen));
    sm._seek(this.bufLen, speed);
    sm._process(0, BLOCK);
    const heapAfter = sm.HEAP8.buffer; // the WASM memory may have been replaced
    left.set(new Float32Array(heapAfter, this.bufPtr + bytes * 2, BLOCK));
    right.set(new Float32Array(heapAfter, this.bufPtr + bytes * 3, BLOCK));
  }

  private tickReport(): void {
    this.blockCounter += 1;
    if (this.blockCounter % REPORT_EVERY_BLOCKS === 0) {
      this.report();
    }
  }
}

registerProcessor(WORKLET_PROCESSOR_NAME, EngineProcessor);
