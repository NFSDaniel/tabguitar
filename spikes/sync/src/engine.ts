import workletUrl from "./engine.worklet.ts?worker&url";
import signalsmithSource from "../node_modules/signalsmith-stretch/SignalsmithStretch.mjs?raw";
import { type ClockReport, songTimeFrom } from "./sync";

export type StretcherKind = "signalsmith" | "soundtouch";
export const SAMPLE_RATE = 44100;

/** Decode an audio file and copy each channel into its own transferable Float32Array. */
export async function loadTrack(ctx: BaseAudioContext, url: string): Promise<Float32Array[]> {
  const bytes = await (await fetch(url)).arrayBuffer();
  const buf = await ctx.decodeAudioData(bytes);
  const chans: Float32Array[] = [];
  for (let c = 0; c < 2; c++) {
    const src = buf.getChannelData(Math.min(c, buf.numberOfChannels - 1));
    chans.push(new Float32Array(src)); // own copy; the AudioBuffer can then be collected
  }
  return chans;
}

/** Main-thread handle on the engine AudioWorklet. */
export class Engine {
  readonly node: AudioWorkletNode;
  report: ClockReport = { srcPosAudible: 0, contextTime: 0, speed: 1, playing: false };
  readonly reports: ClockReport[] = [];
  keepReports = false;
  latency = { input: 0, output: 0, bufferLength: 0 };
  onEnded: (() => void) | null = null;
  private lastCtxTime = 0;
  private lastCtxPerf = 0;
  private ready!: () => void;
  readonly whenReady = new Promise<void>((r) => (this.ready = r));

  private constructor(readonly ctx: BaseAudioContext) {
    this.node = new AudioWorkletNode(ctx, "tabstudio-engine", {
      numberOfInputs: 0,
      numberOfOutputs: 1,
      outputChannelCount: [2],
    });
    this.node.port.onmessage = (e: MessageEvent) => {
      const m = e.data;
      if (m.type === "ready") {
        this.latency = { input: m.latency.signalsmith.input, output: m.latency.signalsmith.output, bufferLength: m.latency.bufferLength };
        this.ready();
      } else if (m.type === "pos") {
        this.report = { srcPosAudible: m.srcPosAudible, contextTime: m.contextTime, speed: m.speed, playing: m.playing };
        if (this.keepReports) this.reports.push(this.report);
      } else if (m.type === "ended") {
        this.onEnded?.();
      }
    };
    this.node.connect(ctx.destination);
    this.node.port.postMessage({ type: "init-signalsmith", source: signalsmithSource });
  }

  static async create(ctx: BaseAudioContext): Promise<Engine> {
    await ctx.audioWorklet.addModule(workletUrl);
    const e = new Engine(ctx);
    await e.whenReady;
    return e;
  }

  setTracks(tracks: Float32Array[][]): void {
    this.node.port.postMessage({ type: "tracks", tracks }, tracks.flatMap((t) => t.map((c) => c.buffer)));
  }
  play(): void {
    this.node.port.postMessage({ type: "play" });
  }
  pause(): void {
    this.node.port.postMessage({ type: "pause" });
  }
  seek(frame: number): void {
    this.node.port.postMessage({ type: "seek", frame });
    this.report = { ...this.report, srcPosAudible: frame, contextTime: this.ctx.currentTime };
  }
  setSpeed(speed: number): void {
    this.node.port.postMessage({ type: "speed", speed });
  }
  setGains(gains: number[]): void {
    this.node.port.postMessage({ type: "gains", gains });
  }
  setStretcher(kind: StretcherKind): void {
    this.node.port.postMessage({ type: "stretcher", kind });
  }
  setBypassAtUnity(on: boolean): void {
    this.node.port.postMessage({ type: "bypass", on });
  }

  /** currentTime only advances in render-quantum jumps; interpolate with performance.now(). */
  smoothContextTime(): number {
    const ac = this.ctx as AudioContext;
    const t = this.ctx.currentTime;
    const p = performance.now();
    if (t !== this.lastCtxTime) {
      this.lastCtxTime = t;
      this.lastCtxPerf = p;
    }
    return ac.state === "running" ? t + Math.min(0.05, (p - this.lastCtxPerf) / 1000) : t;
  }

  /** Song time in seconds (plan.md §4.7 formula). */
  songTime(latencyOffsetMs: number): number {
    const ac = this.ctx as AudioContext;
    return songTimeFrom(
      this.report,
      this.smoothContextTime(),
      SAMPLE_RATE,
      ac.outputLatency ?? 0,
      ac.baseLatency ?? 0,
      latencyOffsetMs,
    );
  }
}
