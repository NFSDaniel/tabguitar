import { describe, expect, it } from "vitest";
import type { BeatBound } from "../tab/beatBounds";
import { type BeatMap, beatMapFromSong, TICKS_PER_QUARTER, tickToCursor, tickToTime, timeToTick } from "./sync";

/** Tempo ramp: interval between beats shrinks 0.6 -> 0.5 s (100 -> 120 BPM), 5 beats. */
const ramp: BeatMap = { beats: [0, 0.6, 1.18, 1.74, 2.28].map((t) => ({ t })) };
/** Constant 120 BPM with an extrapolated beat before the audio starts (t < 0). */
const constant: BeatMap = { beats: [-0.5, 0, 0.5, 1, 1.5].map((t) => ({ t })) };

describe("timeToTick / tickToTime", () => {
  it("maps beat times exactly onto whole quarters", () => {
    ramp.beats.forEach((b, i) => {
      expect(timeToTick(ramp, b.t)).toBeCloseTo(i * TICKS_PER_QUARTER, 6);
    });
  });

  it("interpolates linearly inside a beat of the ramp", () => {
    // halfway between beat 1 (0.6) and beat 2 (1.18)
    expect(timeToTick(ramp, 0.89)).toBeCloseTo(1.5 * TICKS_PER_QUARTER, 6);
    // a quarter of the way through the last, shortest beat
    expect(timeToTick(ramp, 1.74 + 0.135)).toBeCloseTo(3.25 * TICKS_PER_QUARTER, 6);
  });

  it("moves faster in ticks per second later in the ramp", () => {
    const early = timeToTick(ramp, 0.5) - timeToTick(ramp, 0.4);
    const late = timeToTick(ramp, 2.2) - timeToTick(ramp, 2.1);
    expect(late).toBeGreaterThan(early);
  });

  it("clamps at both ends", () => {
    expect(timeToTick(ramp, -5)).toBe(0);
    expect(timeToTick(ramp, 99)).toBe(4 * TICKS_PER_QUARTER);
    expect(tickToTime(ramp, -100)).toBe(0);
    expect(tickToTime(ramp, 99999)).toBe(2.28);
  });

  it("handles extrapolated beats before time zero", () => {
    expect(timeToTick(constant, 0)).toBeCloseTo(TICKS_PER_QUARTER, 6);
    expect(timeToTick(constant, -0.25)).toBeCloseTo(0.5 * TICKS_PER_QUARTER, 6);
  });

  it("tickToTime is the inverse of timeToTick", () => {
    for (const t of [0, 0.13, 0.6, 0.97, 1.5, 2.0, 2.28]) {
      expect(tickToTime(ramp, timeToTick(ramp, t))).toBeCloseTo(t, 9);
    }
    for (const tick of [0, 100, 960, 1500, 2880, 3839]) {
      expect(timeToTick(ramp, tickToTime(ramp, tick))).toBeCloseTo(tick, 6);
    }
  });

  it("rejects a beat map with fewer than two beats", () => {
    expect(() => timeToTick({ beats: [{ t: 0 }] }, 0)).toThrow();
  });
});

/** Two rows: row 0 has beats at x=100,200,300 (edge 400); row 1 starts at x=100. */
const bounds: BeatBound[] = [
  { tick: 0, x: 100, row: 0, y: 0, h: 80, rowEndX: 400 },
  { tick: 960, x: 200, row: 0, y: 0, h: 80, rowEndX: 400 },
  { tick: 1920, x: 300, row: 0, y: 0, h: 80, rowEndX: 400 },
  { tick: 2880, x: 100, row: 1, y: 120, h: 80, rowEndX: 400 },
  { tick: 3840, x: 250, row: 1, y: 120, h: 80, rowEndX: 400 },
];

describe("tickToCursor", () => {
  it("returns null without bounds", () => {
    expect(tickToCursor([], 10)).toBeNull();
  });

  it("is exact on beats and interpolates between beats of a row", () => {
    expect(tickToCursor(bounds, 960)?.x).toBe(200);
    expect(tickToCursor(bounds, 480)?.x).toBeCloseTo(150, 9);
    expect(tickToCursor(bounds, 1440)?.x).toBeCloseTo(250, 9);
  });

  it("interpolates to the row's right edge when the next beat wraps", () => {
    // beat at tick 1920 (x=300), next beat is on row 1: runs 300 -> 400 over 960 ticks
    expect(tickToCursor(bounds, 1920 + 480)?.x).toBeCloseTo(350, 9);
    expect(tickToCursor(bounds, 1920 + 480)?.row).toBe(0);
    expect(tickToCursor(bounds, 2879)?.x).toBeCloseTo(400, 0);
  });

  it("switches row (and y) exactly at the first beat of the new row", () => {
    expect(tickToCursor(bounds, 2880)).toMatchObject({ x: 100, y: 120, row: 1 });
  });

  it("clamps before the first and after the last beat", () => {
    expect(tickToCursor(bounds, -50)).toMatchObject({ x: 100, row: 0 });
    expect(tickToCursor(bounds, 99999)).toMatchObject({ x: 250, row: 1 });
  });

  it("does not divide by zero on beats sharing a tick", () => {
    const duplicate: BeatBound[] = [
      { tick: 0, x: 10, row: 0, y: 0, h: 1, rowEndX: 50 },
      { tick: 0, x: 20, row: 0, y: 0, h: 1, rowEndX: 50 },
      { tick: 960, x: 30, row: 0, y: 0, h: 1, rowEndX: 50 },
    ];
    expect(Number.isFinite(tickToCursor(duplicate, 0)?.x)).toBe(true);
    expect(Number.isFinite(tickToCursor(duplicate, 100)?.x)).toBe(true);
  });
});

describe("beatMapFromSong", () => {
  it("reads the beat times of song.json", () => {
    const song = { beat_map: { beats: [{ t: -0.5, downbeat: false }, { t: 0 }, { t: 0.5 }] } };
    expect(beatMapFromSong(song)).toEqual({ beats: [{ t: -0.5 }, { t: 0 }, { t: 0.5 }] });
  });

  it.each([
    ["no beat_map", {}],
    ["beats not a list", { beat_map: { beats: 3 } }],
    ["fewer than two beats", { beat_map: { beats: [{ t: 0 }] } }],
    ["a time that is not a number", { beat_map: { beats: [{ t: 0 }, { t: "1" }] } }],
    ["times that do not increase", { beat_map: { beats: [{ t: 1 }, { t: 1 }] } }],
  ])("rejects %s", (_name, song) => {
    expect(() => beatMapFromSong(song)).toThrow();
  });
});
