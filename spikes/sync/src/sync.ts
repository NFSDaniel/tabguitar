/**
 * Pure sync functions (plan.md §4.7): beat map <-> tick <-> cursor position,
 * plus the song-clock formula. No DOM, no Web Audio: unit-tested with vitest.
 */

/** alphaTab uses 960 ticks per quarter note (MidiUtils.QuarterTime). */
export const TICKS_PER_QUARTER = 960;

export interface BeatEntry {
  /** Time of this quarter-note beat in the source audio, in seconds. */
  t: number;
  downbeat?: boolean;
  extrapolated?: boolean;
}

export interface BeatMap {
  beats: readonly BeatEntry[];
}

/** One alphaTab beat as laid out on screen (built after render from boundsLookup). */
export interface BeatBound {
  /** alphaTab `beat.absolutePlaybackStart`. */
  tick: number;
  /** x of the timely centre of the notes, in score pixels. */
  x: number;
  /** Index of the staff system (row) containing the beat. */
  row: number;
  /** Top and height of the row, in score pixels. */
  y: number;
  h: number;
  /** Right edge of the row, used when the next beat wraps to another row. */
  rowEndX: number;
}

export interface CursorPosition {
  x: number;
  y: number;
  h: number;
  row: number;
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}

/** Index i with beats[i].t <= t, clamped to [0, n-2]. */
function segmentIndex(beats: readonly BeatEntry[], t: number): number {
  let lo = 0;
  let hi = beats.length - 2;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (beats[mid]!.t <= t) lo = mid;
    else hi = mid - 1;
  }
  return lo;
}

function requireBeats(map: BeatMap): readonly BeatEntry[] {
  if (map.beats.length < 2) throw new Error("beat map needs at least two beats");
  return map.beats;
}

/** Fractional quarter-note index for a time, clamped to the ends of the map. */
export function timeToQuarter(map: BeatMap, t: number): number {
  const beats = requireBeats(map);
  const i = segmentIndex(beats, t);
  const a = beats[i]!;
  const b = beats[i + 1]!;
  return clamp(i + (t - a.t) / (b.t - a.t), 0, beats.length - 1);
}

/** Time (s) -> alphaTab tick, piecewise-linear between beats, clamped at the ends. */
export function timeToTick(map: BeatMap, t: number): number {
  return timeToQuarter(map, t) * TICKS_PER_QUARTER;
}

/** alphaTab tick -> time (s); inverse of {@link timeToTick}, clamped at the ends. */
export function tickToTime(map: BeatMap, tick: number): number {
  const beats = requireBeats(map);
  const q = clamp(tick / TICKS_PER_QUARTER, 0, beats.length - 1);
  const i = Math.min(Math.floor(q), beats.length - 2);
  const a = beats[i]!;
  const b = beats[i + 1]!;
  return a.t + (q - i) * (b.t - a.t);
}

/**
 * Tick -> cursor position. Interpolates x between neighbouring beats of the same
 * row; if the next beat wraps to another row, interpolates to the row's right edge.
 * Clamped to the first and last beat. `bounds` must be sorted by tick.
 */
export function tickToCursor(bounds: readonly BeatBound[], tick: number): CursorPosition | null {
  const n = bounds.length;
  if (n === 0) return null;
  const first = bounds[0]!;
  const last = bounds[n - 1]!;
  if (tick <= first.tick) return { x: first.x, y: first.y, h: first.h, row: first.row };
  if (tick >= last.tick) return { x: last.x, y: last.y, h: last.h, row: last.row };
  let lo = 0;
  let hi = n - 2;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (bounds[mid]!.tick <= tick) lo = mid;
    else hi = mid - 1;
  }
  const a = bounds[lo]!;
  const b = bounds[lo + 1]!;
  const span = b.tick - a.tick;
  const f = span > 0 ? (tick - a.tick) / span : 0;
  const targetX = b.row === a.row ? b.x : a.rowEndX;
  return { x: a.x + f * (targetX - a.x), y: a.y, h: a.h, row: a.row };
}

/** What the audio worklet reports about itself (about every 20 ms). */
export interface ClockReport {
  /** Source position of the audio leaving the stretcher at block start, in source frames. */
  srcPosAudible: number;
  /** AudioContext.currentTime at that block start. */
  contextTime: number;
  speed: number;
  playing: boolean;
}

/**
 * Main-thread song clock (plan.md §4.7):
 * songTime = srcPosAudible/sr + (now - contextTime)*speed - (outputLatency + baseLatency)*speed + offset
 * When paused the audio is silent, so only the last position and the offset count.
 */
export function songTimeFrom(
  report: ClockReport,
  nowContextTime: number,
  sampleRate: number,
  outputLatency: number,
  baseLatency: number,
  latencyOffsetMs: number,
): number {
  const base = report.srcPosAudible / sampleRate;
  const offset = latencyOffsetMs / 1000;
  if (!report.playing) return base + offset;
  return base + (nowContextTime - report.contextTime - (outputLatency + baseLatency)) * report.speed + offset;
}
