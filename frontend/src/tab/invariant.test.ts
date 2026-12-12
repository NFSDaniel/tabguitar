import { describe, expect, it } from "vitest";
import { checkBeatInvariant, countSongEvents } from "./invariant";

describe("countSongEvents", () => {
  it("sums the events of all measures", () => {
    const song = {
      format_version: 1,
      measures: [{ events: [{}, {}, {}] }, { events: [] }, { events: [{}] }],
    };
    expect(countSongEvents(song)).toBe(4);
  });

  it("counts zero for a song with no measures", () => {
    expect(countSongEvents({ measures: [] })).toBe(0);
  });

  it("rejects documents that do not have the song.json shape", () => {
    expect(() => countSongEvents(null)).toThrow("no measures list");
    expect(() => countSongEvents({})).toThrow("no measures list");
    expect(() => countSongEvents({ measures: {} })).toThrow("not a list");
    expect(() => countSongEvents({ measures: [{}] })).toThrow("no events list");
    expect(() => countSongEvents({ measures: [{ events: "x" }] })).toThrow("not a list");
  });
});

describe("checkBeatInvariant", () => {
  it("passes when the counts are equal", () => {
    expect(checkBeatInvariant(667, 667)).toEqual({ ok: true });
  });

  it("reports both counts when they differ", () => {
    expect(checkBeatInvariant(3, 2)).toEqual({ ok: false, expected: 3, actual: 2 });
  });
});
