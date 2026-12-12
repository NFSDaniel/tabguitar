import { describe, expect, it } from "vitest";
import { simulatedLookup } from "../test/simulatedLookup";
import { buildBeatBounds } from "./beatBounds";

describe("buildBeatBounds", () => {
  it("returns an empty list when nothing is rendered", () => {
    expect(buildBeatBounds(null)).toEqual([]);
    expect(buildBeatBounds(simulatedLookup([]))).toEqual([]);
  });

  it("takes one entry per beat of two bars, ticks 0 / 480 / 960, in order", () => {
    const lookup = simulatedLookup([{ y: 0, h: 100, right: 400, bars: [[0, 480], [960]] }]);
    const bounds = buildBeatBounds(lookup);
    expect(bounds.map((b) => b.tick)).toEqual([0, 480, 960]);
    expect(bounds.map((b) => b.x)).toEqual([10, 30, 10]);
    expect(bounds.every((b) => b.row === 0)).toBe(true);
    expect(bounds[0]).toEqual({ tick: 0, x: 10, row: 0, y: 0, h: 100, rowEndX: 400 });
  });

  it("keeps the row of each beat and the row's right edge when a row wraps", () => {
    const lookup = simulatedLookup([
      { y: 0, h: 100, right: 300, bars: [[0, 480], [960, 1440]] },
      { y: 120, h: 90, right: 300, bars: [[1920]] },
    ]);
    const bounds = buildBeatBounds(lookup);
    expect(bounds.map((b) => b.tick)).toEqual([0, 480, 960, 1440, 1920]);
    expect(bounds.map((b) => b.row)).toEqual([0, 0, 0, 0, 1]);
    expect(bounds[4]).toMatchObject({ y: 120, h: 90, rowEndX: 300, x: 10 });
    expect(bounds[1]?.rowEndX).toBe(300);
  });

  it("sorts beats by tick even when the rows list them out of order", () => {
    const lookup = simulatedLookup([
      { y: 120, h: 90, right: 300, bars: [[960]] },
      { y: 0, h: 100, right: 300, bars: [[0, 480]] },
    ]);
    expect(buildBeatBounds(lookup).map((b) => b.tick)).toEqual([0, 480, 960]);
  });

  it("skips bars with no entry in the master bar", () => {
    const lookup = {
      staffSystems: [
        {
          realBounds: { x: 0, y: 0, w: 100, h: 10 },
          visualBounds: { x: 0, y: 0, w: 100, h: 10 },
          bars: [{ bars: [] }, { bars: [{ beats: [{ beat: { absolutePlaybackStart: 0 }, onNotesX: 5 }] }] }],
        },
      ],
    };
    expect(buildBeatBounds(lookup).map((b) => b.tick)).toEqual([0]);
  });
});
