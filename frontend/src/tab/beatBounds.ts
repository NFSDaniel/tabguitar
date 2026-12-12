// Beat positions of the rendered TAB, built from alphaTab's boundsLookup (plan §4.7, ADR-0004).
// Pure: the structural types below are the minimal subset of alphaTab's BoundsLookup that is used,
// so tests can pass simulated data without a renderer.

/** A rectangle in score pixels (alphaTab Bounds has these four fields). */
export interface RectLike {
  readonly x: number;
  readonly y: number;
  readonly w: number;
  readonly h: number;
}

/** The part of an alphaTab Beat that is needed: its playback start, in ticks. */
export interface BeatLike {
  /** alphaTab `beat.absolutePlaybackStart`: 0 for the first beat, 960 per quarter note. */
  readonly absolutePlaybackStart: number;
}

/** alphaTab `BeatBounds`. */
export interface BeatBoundsLike {
  readonly beat: BeatLike;
  /** x of the centre of the notes, in score pixels. */
  readonly onNotesX: number;
}

/** alphaTab `BarBounds`. */
export interface BarBoundsLike {
  readonly beats: readonly BeatBoundsLike[];
}

/** alphaTab `MasterBarBounds`; `bars[0]` is the bar of the only track shown. */
export interface MasterBarBoundsLike {
  readonly bars: readonly BarBoundsLike[];
}

/** alphaTab `StaffSystemBounds`: one row of the score. */
export interface StaffSystemLike {
  readonly realBounds: RectLike;
  readonly visualBounds: RectLike;
  readonly bars: readonly MasterBarBoundsLike[];
}

/** alphaTab `BoundsLookup`, reduced to what {@link buildBeatBounds} reads. */
export interface BoundsLookupLike {
  readonly staffSystems: readonly StaffSystemLike[];
}

/** One beat as laid out on screen. Sorted by tick in the result of {@link buildBeatBounds}. */
export interface BeatBound {
  /** Tick of the beat (960 per quarter note). */
  readonly tick: number;
  /** x of the centre of the notes, in score pixels. */
  readonly x: number;
  /** Index of the row (staff system) that contains the beat. */
  readonly row: number;
  /** Top and height of the row, in score pixels. */
  readonly y: number;
  readonly h: number;
  /** Right edge of the row, used when the next beat wraps to another row. */
  readonly rowEndX: number;
}

/**
 * Flatten the boundsLookup into one entry per beat, sorted by tick (stable for equal ticks).
 * A null lookup (nothing rendered yet) gives an empty list.
 */
export function buildBeatBounds(lookup: BoundsLookupLike | null): BeatBound[] {
  const out: BeatBound[] = [];
  if (lookup === null) {
    return out;
  }
  lookup.staffSystems.forEach((system, row) => {
    const rowEndX = system.realBounds.x + system.realBounds.w;
    for (const master of system.bars) {
      const bar = master.bars[0];
      if (bar === undefined) {
        continue;
      }
      for (const bounds of bar.beats) {
        out.push({
          tick: bounds.beat.absolutePlaybackStart,
          x: bounds.onNotesX,
          row,
          y: system.visualBounds.y,
          h: system.visualBounds.h,
          rowEndX,
        });
      }
    }
  });
  return out.sort((a, b) => a.tick - b.tick);
}
