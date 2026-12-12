// Offline regression bench for the audio engine (dev only: served by `npm run dev` at /bench.html and
// NOT part of the production build). Method of Spike B (bench.ts): render a click track through the real
// engine in an OfflineAudioContext, predict from the worklet reports when each click must be audible,
// and compare with the energy centroid of the rendered click. The mean error must stay under 1 ms; if
// someone changes the lag constant (2680 frames, ADR-0004) or the stretcher preset, this fails.
import { AudioEngine } from "../engine";
import { createWorkletNode, workletUrl } from "../defaultEngine";
import { SAMPLE_RATE } from "../clock";
import type { ClockReport } from "../clock";
import { centroid, clickTimes, encodeWavFloat32, errorStats, predictContextTime, renderClicks } from "./analysis";
import type { ErrorPoint, ErrorStats } from "./analysis";

/** The regression threshold (plan step 28): mean error under 1 ms. */
export const MAX_MEAN_ERROR_MS = 1;

const SOURCE_SECONDS = 60;
const times = clickTimes(SOURCE_SECONDS);
const clicks = renderClicks(times, SOURCE_SECONDS);

export interface BenchResult {
  speed: number;
  outSeconds: number;
  stats: ErrorStats;
  wallMs: number;
  /** Render time / audio time, the CPU cost of the whole worklet. */
  realtimeFactor: number;
  reports: number;
  pass: boolean;
}

async function render(speed: number, outSeconds: number) {
  const ctx = new OfflineAudioContext(2, Math.round(outSeconds * SAMPLE_RATE), SAMPLE_RATE);
  const reports: ClockReport[] = [];
  const wav = encodeWavFloat32([clicks, clicks]);
  const engine = new AudioEngine({
    createContext: () => ctx,
    createNode: createWorkletNode,
    workletUrl,
    fetchFn: () => Promise.resolve(new Response(wav.slice(0))),
    resumeOnPlay: false,
    onRawReport: (r) => reports.push(r),
  });
  await engine.load([{ name: "drums", url: "memory:drums.wav" }]);
  engine.setSpeed(speed);
  await engine.play();
  await new Promise((r) => setTimeout(r, 300)); // let the worklet thread apply the messages
  const t0 = performance.now();
  const rendered = await ctx.startRendering();
  const wallMs = performance.now() - t0;
  await new Promise((r) => setTimeout(r, 200));
  engine.dispose();
  return { out: rendered.getChannelData(0), reports, wallMs };
}

/** Position error of the engine at one speed. */
export async function run(speed: number, outSeconds = 40): Promise<BenchResult> {
  const { out, reports, wallMs } = await render(speed, outSeconds);
  const playing = reports.filter((r) => r.playing).sort((a, b) => a.contextTime - b.contextTime);
  const points: ErrorPoint[] = [];
  const last = outSeconds * speed - 2;
  for (const t of times) {
    if (t < 2 || t > last) {
      continue;
    }
    const sourceCentroid = centroid(clicks, t - 0.02, t + 0.05);
    const predicted = predictContextTime(playing, sourceCentroid);
    if (!Number.isFinite(predicted)) {
      continue;
    }
    const w = 0.04 / Math.min(1, speed) + 0.03;
    const measured = centroid(out, predicted - w, predicted + w + 0.05 / speed);
    points.push({ x: predicted, err: (measured - predicted) * 1000 });
  }
  const stats = errorStats(points);
  return {
    speed,
    outSeconds,
    stats,
    wallMs: Math.round(wallMs),
    realtimeFactor: +(wallMs / 1000 / outSeconds).toFixed(4),
    reports: playing.length,
    pass: stats.n > 20 && Math.abs(stats.meanMs) < MAX_MEAN_ERROR_MS,
  };
}

/** At exactly 1.0x the stretcher is bypassed: the output is the source, bit for bit, with no delay. */
export async function bypassCheck(outSeconds = 10): Promise<{ compared: number; maxAbsDiff: number; pass: boolean }> {
  const { out } = await render(1, outSeconds);
  const from = 8192; // after the 0.2 gain smoothing has settled
  const to = Math.round(outSeconds * SAMPLE_RATE) - 1024;
  let maxAbsDiff = 0;
  for (let i = from; i < to; i++) {
    maxAbsDiff = Math.max(maxAbsDiff, Math.abs((out[i] ?? 0) - (clicks[i] ?? 0)));
  }
  return { compared: to - from, maxAbsDiff, pass: maxAbsDiff === 0 };
}

/** The whole regression: 0.5x and 0.75x position error, and the exact bypass at 1x. */
export async function regression(): Promise<{ results: BenchResult[]; bypass: Awaited<ReturnType<typeof bypassCheck>>; pass: boolean }> {
  const results = [await run(0.5), await run(0.75)];
  const bypass = await bypassCheck();
  return { results, bypass, pass: results.every((r) => r.pass) && bypass.pass };
}

(window as unknown as { __bench: unknown }).__bench = { run, bypassCheck, regression };
const status = document.getElementById("out");
if (status) {
  status.textContent = "ready: await __bench.regression()";
}
