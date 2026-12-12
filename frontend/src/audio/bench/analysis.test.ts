import { describe, expect, it } from "vitest";
import { SAMPLE_RATE } from "../clock";
import { centroid, clickTimes, encodeWavFloat32, errorStats, predictContextTime, renderClicks } from "./analysis";

describe("click track", () => {
  it("speeds up from 100 to 130 BPM", () => {
    const times = clickTimes(60);
    const first = (times[1] ?? 0) - (times[0] ?? 0);
    const last = (times.at(-1) ?? 0) - (times.at(-2) ?? 0);
    expect(first).toBeCloseTo(0.6, 1);
    expect(last).toBeCloseTo(60 / 130, 1);
  });

  it("puts the energy centroid of each click just after its time", () => {
    const times = clickTimes(10);
    const clicks = renderClicks(times, 10);
    const t = times[3] ?? 0;
    const c = centroid(clicks, t - 0.02, t + 0.05);
    expect(c - t).toBeGreaterThan(0);
    expect(c - t).toBeLessThan(0.005);
  });

  it("centroid of silence is NaN", () => {
    expect(centroid(new Float32Array(1000), 0, 0.02)).toBeNaN();
  });
});

describe("errorStats", () => {
  it("computes mean, std, range and slope per minute", () => {
    const stats = errorStats([
      { x: 0, err: 1 },
      { x: 30, err: 2 },
      { x: 60, err: 3 },
    ]);
    expect(stats.meanMs).toBeCloseTo(2, 9);
    expect(stats.stdMs).toBeCloseTo(Math.sqrt(2 / 3), 9);
    expect([stats.minMs, stats.maxMs]).toEqual([1, 3]);
    expect(stats.slopeMsPerMin).toBeCloseTo(2, 9);
  });

  it("handles no points", () => {
    expect(errorStats([]).n).toBe(0);
  });
});

describe("predictContextTime", () => {
  const reports = [
    { srcPosAudible: 0, contextTime: 1 },
    { srcPosAudible: SAMPLE_RATE, contextTime: 3 },
  ];

  it("interpolates between two reports", () => {
    expect(predictContextTime(reports, 0.5)).toBeCloseTo(2, 9);
  });

  it("is NaN outside the reported range", () => {
    expect(predictContextTime(reports, 2)).toBeNaN();
  });
});

describe("encodeWavFloat32", () => {
  it("writes a valid float WAV header and the samples", () => {
    const wav = encodeWavFloat32([new Float32Array([0.5, -0.25]), new Float32Array([1, 0])]);
    const view = new DataView(wav);
    expect(wav.byteLength).toBe(44 + 2 * 2 * 4);
    expect(String.fromCharCode(view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3))).toBe("RIFF");
    expect(view.getUint16(20, true)).toBe(3);
    expect(view.getUint32(24, true)).toBe(SAMPLE_RATE);
    expect(view.getFloat32(44, true)).toBe(0.5);
    expect(view.getFloat32(48, true)).toBe(1);
    expect(view.getFloat32(52, true)).toBe(-0.25);
  });
});
