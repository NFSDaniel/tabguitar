/// Offline measurement of the engine: latency bias K per stretcher/speed, drift, CPU (render time).
import { Engine, SAMPLE_RATE, loadTrack } from "./engine";
import type { StretcherKind } from "./engine";

export interface BenchOptions {
  stretcher: StretcherKind;
  speed: number;
  outSeconds: number;
  /** false -> guitar+drums mixed (CPU run); true -> drums only (timing run) */
  drumsOnly?: boolean;
  bypass?: boolean;
}

interface Stats {
  n: number;
  meanMs: number;
  stdMs: number;
  minMs: number;
  maxMs: number;
  slopeMsPerMin: number;
}

let master: Float32Array[][] | null = null;
let beats: { t: number }[] = [];

async function ensureFixture(): Promise<void> {
  if (master) return;
  const tmp = new OfflineAudioContext(2, 44100, SAMPLE_RATE);
  const guitar = await loadTrack(tmp, "/fixture/guitar.flac");
  const drums = await loadTrack(tmp, "/fixture/drums.flac");
  master = [guitar, drums];
  beats = (await (await fetch("/fixture/beats.json")).json()).beats;
}

/** Energy centroid (seconds) of |x|^2 inside [t0, t1]. */
function centroid(x: Float32Array, t0: number, t1: number): number {
  const a = Math.max(0, Math.floor(t0 * SAMPLE_RATE));
  const b = Math.min(x.length, Math.floor(t1 * SAMPLE_RATE));
  let sw = 0;
  let swt = 0;
  for (let i = a; i < b; i++) {
    const e = x[i]! * x[i]!;
    sw += e;
    swt += e * i;
  }
  return sw > 0 ? swt / sw / SAMPLE_RATE : NaN;
}

function stats(points: { x: number; err: number }[]): Stats {
  const n = points.length;
  const mean = points.reduce((s, p) => s + p.err, 0) / n;
  const std = Math.sqrt(points.reduce((s, p) => s + (p.err - mean) ** 2, 0) / n);
  const mx = points.reduce((s, p) => s + p.x, 0) / n;
  const sxx = points.reduce((s, p) => s + (p.x - mx) ** 2, 0);
  const sxy = points.reduce((s, p) => s + (p.x - mx) * (p.err - mean), 0);
  return {
    n,
    meanMs: mean,
    stdMs: std,
    minMs: Math.min(...points.map((p) => p.err)),
    maxMs: Math.max(...points.map((p) => p.err)),
    slopeMsPerMin: sxx > 0 ? (sxy / sxx) * 60 : 0,
  };
}

export async function run(opts: BenchOptions) {
  await ensureFixture();
  const { speed, stretcher, outSeconds } = opts;
  const frames = Math.round(outSeconds * SAMPLE_RATE);
  const ctx = new OfflineAudioContext(2, frames, SAMPLE_RATE);
  const engine = await Engine.create(ctx);
  engine.keepReports = true;
  const clone = master!.map((t) => t.map((c) => new Float32Array(c)));
  engine.setTracks(clone);
  engine.setGains(opts.drumsOnly === false ? [1, 0.8] : [0, 1]);
  engine.setSpeed(speed);
  engine.setStretcher(stretcher);
  engine.setBypassAtUnity(opts.bypass ?? false);
  engine.play();
  await new Promise((r) => setTimeout(r, 300)); // let the worklet thread apply the messages
  const t0 = performance.now();
  const rendered = await ctx.startRendering();
  const wallMs = performance.now() - t0;
  await new Promise((r) => setTimeout(r, 200));

  const out = rendered.getChannelData(0);
  const src = master![1]![0]!;
  const reps = engine.reports.filter((r) => r.playing).sort((a, b) => a.contextTime - b.contextTime);
  const predict = (srcSec: number): number => {
    for (let i = 0; i < reps.length - 1; i++) {
      const a = reps[i]!.srcPosAudible / SAMPLE_RATE;
      const b = reps[i + 1]!.srcPosAudible / SAMPLE_RATE;
      if (a <= srcSec && srcSec < b) {
        const f = (srcSec - a) / (b - a);
        return reps[i]!.contextTime + f * (reps[i + 1]!.contextTime - reps[i]!.contextTime);
      }
    }
    return NaN;
  };

  const errs: { x: number; err: number }[] = [];
  const fixtureOffsets: number[] = [];
  const firstS = 2;
  const lastS = outSeconds * speed - 2;
  for (const b of beats) {
    if (b.t < firstS || b.t > lastS) continue;
    const cs = centroid(src, b.t - 0.02, b.t + 0.05);
    fixtureOffsets.push((cs - b.t) * 1000);
    const pred = predict(cs);
    if (!Number.isFinite(pred)) continue;
    const w = 0.04 / Math.min(1, speed) + 0.03;
    const co = centroid(out, pred - w, pred + w + 0.05 / speed);
    errs.push({ x: pred, err: (co - pred) * 1000 });
  }
  const result = {
    opts,
    stats: stats(errs),
    fixtureClickOffsetMs: fixtureOffsets.reduce((s, v) => s + v, 0) / fixtureOffsets.length,
    wallMs: Math.round(wallMs),
    realtimeFactor: +(wallMs / 1000 / outSeconds).toFixed(4),
    reports: reps.length,
    kFramesSuggested: (stats(errs).meanMs * speed * SAMPLE_RATE) / 1000,
  };
  return result;
}

(window as unknown as { __bench: unknown }).__bench = { run };
document.getElementById("out")!.textContent = "ready";
