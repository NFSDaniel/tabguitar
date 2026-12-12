import { describe, expect, it } from "vitest";
import { LATENCY_MAX_MS, LATENCY_MIN_MS, clampLatency, parseLatency } from "./latency";

describe("clampLatency", () => {
  it("keeps values inside -150..150 and rounds them to whole milliseconds", () => {
    expect(clampLatency(12)).toBe(12);
    expect(clampLatency(12.6)).toBe(13);
    expect(clampLatency(-150)).toBe(LATENCY_MIN_MS);
    expect(clampLatency(150)).toBe(LATENCY_MAX_MS);
    expect(clampLatency(999)).toBe(150);
    expect(clampLatency(-999)).toBe(-150);
  });

  it("turns NaN and infinite values into 0 and never returns -0", () => {
    expect(clampLatency(Number.NaN)).toBe(0);
    expect(clampLatency(Number.POSITIVE_INFINITY)).toBe(0);
    expect(Object.is(clampLatency(-0.2), 0)).toBe(true);
  });
});

describe("parseLatency", () => {
  it("parses a number and clamps it", () => {
    expect(parseLatency(" -20 ")).toBe(-20);
    expect(parseLatency("500")).toBe(150);
    expect(parseLatency("3.4")).toBe(3);
  });

  it("returns null for an empty or non-numeric text", () => {
    expect(parseLatency("")).toBeNull();
    expect(parseLatency("   ")).toBeNull();
    expect(parseLatency("-")).toBeNull();
    expect(parseLatency("abc")).toBeNull();
    expect(parseLatency("Infinity")).toBeNull();
  });
});
