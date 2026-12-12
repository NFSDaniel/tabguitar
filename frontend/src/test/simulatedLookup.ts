import type { BoundsLookupLike } from "../tab/beatBounds";

/** One simulated row (staff system): its bar tick lists, one array of beat ticks per bar. */
export interface SimulatedRow {
  /** Top of the row in score pixels. */
  readonly y: number;
  readonly h: number;
  /** Right edge of the row (realBounds.x + w). */
  readonly right: number;
  readonly bars: readonly (readonly number[])[];
}

/**
 * A boundsLookup-shaped object built from plain numbers. Beat x positions are 10, 30, 50, ...
 * within each row, so tests can check them. Used instead of a renderer, which jsdom cannot run.
 */
export function simulatedLookup(rows: readonly SimulatedRow[]): BoundsLookupLike {
  return {
    staffSystems: rows.map((row) => ({
      realBounds: { x: 0, y: row.y, w: row.right, h: row.h },
      visualBounds: { x: 0, y: row.y, w: row.right, h: row.h },
      bars: row.bars.map((ticks) => ({
        bars: [
          {
            beats: ticks.map((tick, index) => ({
              beat: { absolutePlaybackStart: tick },
              onNotesX: 10 + index * 20,
            })),
          },
        ],
      })),
    })),
  };
}
