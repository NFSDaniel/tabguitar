// Sync between the song clock, the beat map and the rendered TAB (plan §4.7, ADR-0004).
// Pure functions: no DOM and no audio. The song clock itself lives in src/audio/clock.ts.
import type { BeatBound } from "../tab/beatBounds";

/** alphaTab uses 960 ticks per quarter note (MidiUtils.QuarterTime). */
export const TICKS_PER_QUARTER = 960;

/** One quarter-note beat of the song: its time in the source audio, in seconds. */
export interface BeatEntry {
  readonly t: number;
}

/** The beat map of song.json. Beat index = quarter-note index in the score. */
export interface BeatMap {
  readonly beats: readonly BeatEntry[];
}

/** Where the cursor sits on the rendered TAB, in score pixels. */
export interface CursorPosition {
  readonly x: number;
  readonly y: number;
  readonly h: number;
  readonly row: number;
}

/** Element at `index`. Throws when it is out of range, so a logic error is never read as undefined. */
function itemAt<T>(items: readonly T[], index: number): T {
  const item = items[index];
  if (item === undefined) {
    throw new Error(`index ${String(index)} is out of range`);
  }
  return item;
}

function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}

/** Index i with beats[i].t <= t, limited to [0, n-2]. Binary search. */
function segmentIndex(beats: readonly BeatEntry[], t: number): number {
  let low = 0;
  let high = beats.length - 2;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (itemAt(beats, mid).t <= t) {
      low = mid;
    } else {
      high = mid - 1;
    }
  }
  return low;
}

function requireBeats(map: BeatMap): readonly BeatEntry[] {
  if (map.beats.length < 2) {
    throw new Error("beat map needs at least two beats");
  }
  return map.beats;
}

/** Fractional quarter-note index for a time, clamped to the ends of the map. */
function timeToQuarter(map: BeatMap, t: number): number {
  const beats = requireBeats(map);
  const i = segmentIndex(beats, t);
  const a = itemAt(beats, i);
  const b = itemAt(beats, i + 1);
  return clamp(i + (t - a.t) / (b.t - a.t), 0, beats.length - 1);
}

/** Time (s) to alphaTab tick. Piecewise linear between beats, clamped at both ends. */
export function timeToTick(map: BeatMap, t: number): number {
  return timeToQuarter(map, t) * TICKS_PER_QUARTER;
}

/** alphaTab tick to time (s). Inverse of {@link timeToTick}, clamped at both ends. */
export function tickToTime(map: BeatMap, tick: number): number {
  const beats = requireBeats(map);
  const q = clamp(tick / TICKS_PER_QUARTER, 0, beats.length - 1);
  const i = Math.min(Math.floor(q), beats.length - 2);
  const a = itemAt(beats, i);
  const b = itemAt(beats, i + 1);
  return a.t + (q - i) * (b.t - a.t);
}

/**
 * Tick to cursor position. Interpolates x between neighbouring beats of the same row; when the next
 * beat wraps to another row, interpolates to the right edge of the row. Clamped to the first and last
 * beat. `bounds` must be sorted by tick. Returns null when there are no bounds.
 */
export function tickToCursor(bounds: readonly BeatBound[], tick: number): CursorPosition | null {
  const n = bounds.length;
  if (n === 0) {
    return null;
  }
  const first = itemAt(bounds, 0);
  const last = itemAt(bounds, n - 1);
  if (tick <= first.tick) {
    return { x: first.x, y: first.y, h: first.h, row: first.row };
  }
  if (tick >= last.tick) {
    return { x: last.x, y: last.y, h: last.h, row: last.row };
  }
  let low = 0;
  let high = n - 2;
  while (low < high) {
    const mid = (low + high + 1) >> 1;
    if (itemAt(bounds, mid).tick <= tick) {
      low = mid;
    } else {
      high = mid - 1;
    }
  }
  const a = itemAt(bounds, low);
  const b = itemAt(bounds, low + 1);
  const span = b.tick - a.tick;
  const fraction = span > 0 ? (tick - a.tick) / span : 0;
  const targetX = b.row === a.row ? b.x : a.rowEndX;
  return { x: a.x + fraction * (targetX - a.x), y: a.y, h: a.h, row: a.row };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

/**
 * Read `beat_map.beats` from a parsed song.json. Throws when the shape is wrong, or when the times
 * are not finite and strictly increasing, so a broken file is reported instead of misplacing the cursor.
 */
export function beatMapFromSong(song: unknown): BeatMap {
  const beatMap = isRecord(song) ? song.beat_map : undefined;
  const list = isRecord(beatMap) ? beatMap.beats : undefined;
  if (!Array.isArray(list)) {
    throw new Error("song.json has no beat_map.beats list");
  }
  const beats = list.map((entry: unknown): BeatEntry => {
    const t = isRecord(entry) ? entry.t : undefined;
    if (typeof t !== "number" || !Number.isFinite(t)) {
      throw new Error("beat_map entry without a finite t");
    }
    return { t };
  });
  if (beats.length < 2) {
    throw new Error("beat_map needs at least two beats");
  }
  for (let i = 1; i < beats.length; i += 1) {
    if (itemAt(beats, i).t <= itemAt(beats, i - 1).t) {
      throw new Error("beat_map times must strictly increase");
    }
  }
  return { beats };
}
