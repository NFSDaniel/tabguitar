// Pure maths of the offline latency bench (method of Spike B, bench.ts): synthetic click track, energy
// centroids, and the error statistics. Browser-free so the maths itself is unit-tested.
import { SAMPLE_RATE } from "../clock";

export interface ErrorPoint {
  /** Context time of the click, seconds. */
  x: number;
  /** Measured minus predicted, milliseconds. */
  err: number;
}

export interface ErrorStats {
  n: number;
  meanMs: number;
  stdMs: number;
  minMs: number;
  maxMs: number;
  slopeMsPerMin: number;
}

/** Click times in seconds: the tempo rises linearly from `bpmStart` to `bpmEnd` over `seconds`. */
export function clickTimes(seconds: number, bpmStart = 100, bpmEnd = 130): number[] {
  const times: number[] = [];
  let t = 0.5;
  while (t < seconds) {
    times.push(t);
    const bpm = bpmStart + ((bpmEnd - bpmStart) * t) / seconds;
    t += 60 / bpm;
  }
  return times;
}

/** One channel of a click track: a 1 kHz sine burst with a 4 ms exponential decay at every click time. */
export function renderClicks(times: readonly number[], seconds: number, sampleRate = SAMPLE_RATE): Float32Array {
  const out = new Float32Array(Math.round(seconds * sampleRate));
  const length = Math.round(0.03 * sampleRate);
  for (const t of times) {
    const start = Math.round(t * sampleRate);
    for (let i = 0; i < length && start + i < out.length; i++) {
      const s = i / sampleRate;
      out[start + i] = 0.8 * Math.sin(2 * Math.PI * 1000 * s) * Math.exp(-s / 0.004);
    }
  }
  return out;
}

/** Energy centroid (seconds) of x^2 inside [t0, t1]; NaN when the window is silent. */
export function centroid(x: Float32Array, t0: number, t1: number, sampleRate = SAMPLE_RATE): number {
  const a = Math.max(0, Math.floor(t0 * sampleRate));
  const b = Math.min(x.length, Math.floor(t1 * sampleRate));
  let weight = 0;
  let weighted = 0;
  for (let i = a; i < b; i++) {
    const v = x[i] ?? 0;
    const e = v * v;
    weight += e;
    weighted += e * i;
  }
  return weight > 0 ? weighted / weight / sampleRate : Number.NaN;
}

export function errorStats(points: readonly ErrorPoint[]): ErrorStats {
  const n = points.length;
  if (n === 0) {
    return { n: 0, meanMs: Number.NaN, stdMs: Number.NaN, minMs: Number.NaN, maxMs: Number.NaN, slopeMsPerMin: Number.NaN };
  }
  const mean = points.reduce((s, p) => s + p.err, 0) / n;
  const std = Math.sqrt(points.reduce((s, p) => s + (p.err - mean) ** 2, 0) / n);
  const meanX = points.reduce((s, p) => s + p.x, 0) / n;
  const sxx = points.reduce((s, p) => s + (p.x - meanX) ** 2, 0);
  const sxy = points.reduce((s, p) => s + (p.x - meanX) * (p.err - mean), 0);
  return {
    n,
    meanMs: mean,
    stdMs: std,
    minMs: Math.min(...points.map((p) => p.err)),
    maxMs: Math.max(...points.map((p) => p.err)),
    slopeMsPerMin: sxx > 0 ? (sxy / sxx) * 60 : 0,
  };
}

export interface PositionReport {
  srcPosAudible: number;
  contextTime: number;
}

/** Context time at which source second `srcSec` is audible, by linear interpolation between reports. NaN outside. */
export function predictContextTime(reports: readonly PositionReport[], srcSec: number, sampleRate = SAMPLE_RATE): number {
  for (let i = 0; i < reports.length - 1; i++) {
    const r0 = reports[i];
    const r1 = reports[i + 1];
    if (!r0 || !r1) {
      continue;
    }
    const a = r0.srcPosAudible / sampleRate;
    const b = r1.srcPosAudible / sampleRate;
    if (a <= srcSec && srcSec < b) {
      return r0.contextTime + ((srcSec - a) / (b - a)) * (r1.contextTime - r0.contextTime);
    }
  }
  return Number.NaN;
}

/** 32-bit float WAV file (format 3) with the given channels, for feeding `decodeAudioData` without a codec. */
export function encodeWavFloat32(channels: readonly Float32Array[], sampleRate = SAMPLE_RATE): ArrayBuffer {
  const frames = channels[0]?.length ?? 0;
  const dataBytes = frames * channels.length * 4;
  const buffer = new ArrayBuffer(44 + dataBytes);
  const view = new DataView(buffer);
  const text = (offset: number, s: string): void => {
    for (let i = 0; i < s.length; i++) {
      view.setUint8(offset + i, s.charCodeAt(i));
    }
  };
  text(0, "RIFF");
  view.setUint32(4, 36 + dataBytes, true);
  text(8, "WAVE");
  text(12, "fmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 3, true); // IEEE float
  view.setUint16(22, channels.length, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * channels.length * 4, true);
  view.setUint16(32, channels.length * 4, true);
  view.setUint16(34, 32, true);
  text(36, "data");
  view.setUint32(40, dataBytes, true);
  for (let f = 0; f < frames; f++) {
    channels.forEach((channel, c) => {
      view.setFloat32(44 + (f * channels.length + c) * 4, channel[f] ?? 0, true);
    });
  }
  return buffer;
}
