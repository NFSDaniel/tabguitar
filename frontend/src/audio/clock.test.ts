import { describe, expect, it } from "vitest";
import {
  audibleSrcPos,
  ClockEstimator,
  ContextTimeSmoother,
  isBypass,
  isSupportedSpeed,
  SAMPLE_RATE,
  SIGNALSMITH_LAG_FRAMES,
  songTimeFrom,
} from "./clock";
import type { ClockReport, LatencyInfo } from "./clock";

const NO_LATENCY: LatencyInfo = { outputLatency: 0, baseLatency: 0, offsetMs: 0 };

function report(partial: Partial<ClockReport> = {}): ClockReport {
  return { srcPosAudible: 0, contextTime: 0, speed: 1, playing: true, epoch: 0, ...partial };
}

describe("speed validation", () => {
  it("accepts exactly 0.5, 0.75 and 1", () => {
    for (const speed of [0.5, 0.75, 1]) {
      expect(isSupportedSpeed(speed)).toBe(true);
    }
  });

  it("rejects everything else", () => {
    for (const speed of [0, -1, 0.6, 1.25, 2, Number.NaN, Number.POSITIVE_INFINITY]) {
      expect(isSupportedSpeed(speed)).toBe(false);
    }
  });

  it("bypasses the stretcher only at exactly 1x", () => {
    expect(isBypass(1)).toBe(true);
    expect(isBypass(0.75)).toBe(false);
    expect(isBypass(0.9999)).toBe(false);
  });
});

describe("audibleSrcPos", () => {
  it("is srcPos at 1x", () => {
    expect(audibleSrcPos(100_000, 1)).toBe(100_000);
  });

  it("subtracts speed * 2680 frames with the stretcher", () => {
    expect(SIGNALSMITH_LAG_FRAMES).toBe(2680);
    expect(audibleSrcPos(100_000, 0.5)).toBe(100_000 - 1340);
    expect(audibleSrcPos(100_000, 0.75)).toBe(100_000 - 2010);
  });
});

describe("songTimeFrom", () => {
  it("is the position plus elapsed time at the report speed", () => {
    const r = report({ srcPosAudible: SAMPLE_RATE * 10, contextTime: 5, speed: 0.5 });
    expect(songTimeFrom(r, 5.2, NO_LATENCY)).toBeCloseTo(10.1, 9);
    expect(songTimeFrom(r, 6, NO_LATENCY)).toBeCloseTo(10.5, 9);
  });

  it("compensates output and base latency, scaled by speed", () => {
    const r = report({ srcPosAudible: SAMPLE_RATE * 10, contextTime: 5, speed: 0.5 });
    const latency = { outputLatency: 0.04, baseLatency: 0.01, offsetMs: 0 };
    expect(songTimeFrom(r, 5.2, latency)).toBeCloseTo(10 + (0.2 - 0.05) * 0.5, 9);
  });

  it("adds the user offset in milliseconds", () => {
    const r = report({ srcPosAudible: SAMPLE_RATE * 2, playing: false });
    expect(songTimeFrom(r, 99, { ...NO_LATENCY, offsetMs: 30 })).toBeCloseTo(2.03, 9);
    expect(songTimeFrom(r, 99, { ...NO_LATENCY, offsetMs: -30 })).toBeCloseTo(1.97, 9);
  });

  it("is frozen while paused, whatever the context time does", () => {
    const r = report({ srcPosAudible: SAMPLE_RATE * 3, contextTime: 1, playing: false });
    expect(songTimeFrom(r, 1, NO_LATENCY)).toBe(3);
    expect(songTimeFrom(r, 50, NO_LATENCY)).toBe(3);
  });

  it("never goes below zero", () => {
    const r = report({ srcPosAudible: 0, contextTime: 1 });
    expect(songTimeFrom(r, 1, { outputLatency: 0.2, baseLatency: 0.01, offsetMs: -100 })).toBe(0);
  });

  it("advances at the speed of the report (0.5x gives half the slope)", () => {
    const half = report({ speed: 0.5 });
    const full = report({ speed: 1 });
    const a = songTimeFrom(half, 1, NO_LATENCY);
    const b = songTimeFrom(half, 3, NO_LATENCY);
    expect((b - a) / 2).toBeCloseTo(0.5, 9);
    expect((songTimeFrom(full, 3, NO_LATENCY) - songTimeFrom(full, 1, NO_LATENCY)) / 2).toBeCloseTo(1, 9);
  });
});

describe("ClockEstimator", () => {
  it("starts frozen at zero", () => {
    const clock = new ClockEstimator();
    expect(clock.songTime(10, NO_LATENCY)).toBe(0);
  });

  it("follows accepted reports", () => {
    const clock = new ClockEstimator();
    const epoch = clock.beginCommand();
    expect(clock.accept(report({ epoch, srcPosAudible: SAMPLE_RATE, contextTime: 2 }))).toBe(true);
    expect(clock.songTime(2.1, NO_LATENCY)).toBeCloseTo(1.1, 9);
  });

  it("ignores a report from before the last play (stale epoch)", () => {
    const clock = new ClockEstimator();
    const first = clock.beginCommand();
    clock.accept(report({ epoch: first, srcPosAudible: SAMPLE_RATE * 5, contextTime: 1, playing: false }));
    const play = clock.beginCommand();
    // an in-flight report made before the play command, still claiming the old epoch
    expect(clock.accept(report({ epoch: first, srcPosAudible: SAMPLE_RATE * 4.98, contextTime: 1.5 }))).toBe(false);
    expect(clock.last.srcPosAudible).toBe(SAMPLE_RATE * 5);
    expect(clock.accept(report({ epoch: play, srcPosAudible: SAMPLE_RATE * 5, contextTime: 2 }))).toBe(true);
  });

  it("never steps backwards when resuming after a pause", () => {
    const clock = new ClockEstimator();
    const e1 = clock.beginCommand();
    clock.accept(report({ epoch: e1, srcPosAudible: SAMPLE_RATE * 8, contextTime: 3 }));
    clock.freeze(3.0);
    const pauseEpoch = clock.beginCommand();
    clock.accept(report({ epoch: pauseEpoch, srcPosAudible: SAMPLE_RATE * 8.06, contextTime: 3.0, playing: false }));
    const before = clock.songTime(3.5, NO_LATENCY);
    const playEpoch = clock.beginCommand();
    clock.accept(report({ epoch: pauseEpoch, srcPosAudible: SAMPLE_RATE * 8.04, contextTime: 3.3 })); // stale, dropped
    expect(clock.songTime(3.6, NO_LATENCY)).toBeCloseTo(before, 9);
    clock.accept(report({ epoch: playEpoch, srcPosAudible: SAMPLE_RATE * 8.06, contextTime: 3.7 }));
    expect(clock.songTime(3.7, NO_LATENCY)).toBeGreaterThanOrEqual(before);
  });

  it("freezes at the worklet position on pause, so its own pause report moves nothing", () => {
    const clock = new ClockEstimator();
    const e = clock.beginCommand();
    const latency = { outputLatency: 0.04, baseLatency: 0.01, offsetMs: 0 };
    clock.accept(report({ epoch: e, srcPosAudible: SAMPLE_RATE * 10, contextTime: 1 }));
    clock.freeze(1.5);
    expect(clock.songTime(1.5, latency)).toBeCloseTo(10.5, 9);
    expect(clock.songTime(9, latency)).toBeCloseTo(10.5, 9);
    const pause = clock.beginCommand();
    clock.accept(report({ epoch: pause, srcPosAudible: SAMPLE_RATE * 10.5, contextTime: 1.5, playing: false }));
    expect(clock.songTime(9, latency)).toBeCloseTo(10.5, 9);
  });

  it("holds the clock after a resume until the compensated estimate catches up (no step back)", () => {
    const clock = new ClockEstimator();
    const latency = { outputLatency: 0.04, baseLatency: 0.01, offsetMs: 0 };
    const e = clock.beginCommand();
    clock.accept(report({ epoch: e, srcPosAudible: SAMPLE_RATE * 5, contextTime: 1, playing: false }));
    clock.holdAt(clock.songTime(1, latency));
    const play = clock.beginCommand();
    clock.accept(report({ epoch: play, srcPosAudible: SAMPLE_RATE * 5, contextTime: 2, speed: 0.5 }));
    // 10 ms after the report the plain estimate is 5 + (0.01 - 0.05) * 0.5 = 4.98
    expect(clock.songTime(2.01, latency)).toBe(5);
    expect(clock.songTime(2.05, latency)).toBe(5);
    expect(clock.songTime(2.15, latency)).toBeCloseTo(5.05, 9);
    expect(clock.songTime(2.2, latency)).toBeCloseTo(5.075, 9);
  });

  it("a seek cancels the hold", () => {
    const clock = new ClockEstimator();
    clock.holdAt(50);
    clock.jumpTo(SAMPLE_RATE * 3, 1);
    expect(clock.songTime(1, NO_LATENCY)).toBe(3);
  });

  it("jumps to the seek target at once and stays there until the worklet answers", () => {
    const clock = new ClockEstimator();
    const e = clock.beginCommand();
    clock.accept(report({ epoch: e, srcPosAudible: SAMPLE_RATE * 20, contextTime: 1 }));
    const seekEpoch = clock.beginCommand();
    clock.jumpTo(SAMPLE_RATE * 3, 1.2);
    expect(clock.songTime(1.4, NO_LATENCY)).toBe(3);
    // a report in flight from before the seek must not move the clock back to 20 s
    expect(clock.accept(report({ epoch: e, srcPosAudible: SAMPLE_RATE * 20.1, contextTime: 1.3 }))).toBe(false);
    expect(clock.songTime(1.5, NO_LATENCY)).toBe(3);
    clock.accept(report({ epoch: seekEpoch, srcPosAudible: SAMPLE_RATE * 3, contextTime: 1.5 }));
    expect(clock.songTime(1.6, NO_LATENCY)).toBeCloseTo(3.1, 9);
  });

  it("changes slope when a report carries a new speed", () => {
    const clock = new ClockEstimator();
    const e = clock.beginCommand();
    clock.accept(report({ epoch: e, srcPosAudible: SAMPLE_RATE * 4, contextTime: 1, speed: 1 }));
    expect(clock.songTime(2, NO_LATENCY)).toBeCloseTo(5, 9);
    clock.accept(report({ epoch: e, srcPosAudible: SAMPLE_RATE * 5, contextTime: 2, speed: 0.5 }));
    expect(clock.songTime(4, NO_LATENCY)).toBeCloseTo(6, 9);
  });

  it("at 1x the report position is used as is (bypass has no lag)", () => {
    const clock = new ClockEstimator();
    const e = clock.beginCommand();
    const srcPos = 441_000;
    clock.accept(report({ epoch: e, srcPosAudible: audibleSrcPos(srcPos, 1), contextTime: 7, speed: 1 }));
    expect(clock.songTime(7, NO_LATENCY)).toBeCloseTo(10, 9);
  });
});

describe("ContextTimeSmoother", () => {
  it("interpolates between context time jumps, capped at 50 ms", () => {
    const s = new ContextTimeSmoother();
    expect(s.now(1, 1000, true)).toBe(1);
    expect(s.now(1, 1010, true)).toBeCloseTo(1.01, 9);
    expect(s.now(1, 1200, true)).toBeCloseTo(1.05, 9);
  });

  it("restarts the interpolation on every jump of the context time", () => {
    const s = new ContextTimeSmoother();
    s.now(1, 1000, true);
    expect(s.now(1.003, 1020, true)).toBeCloseTo(1.003, 9);
    expect(s.now(1.003, 1030, true)).toBeCloseTo(1.013, 9);
  });

  it("does not interpolate while the context is not running", () => {
    const s = new ContextTimeSmoother();
    s.now(2, 1000, false);
    expect(s.now(2, 1040, false)).toBe(2);
  });
});
