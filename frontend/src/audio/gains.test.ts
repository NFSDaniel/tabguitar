import { describe, expect, it } from "vitest";
import { clampVolume, defaultTrackState, effectiveGains, isTrackName, TRACK_NAMES } from "./gains";
import type { TrackState } from "./gains";

const t = (vol: number, mute = false, solo = false): TrackState => ({ vol, mute, solo });

describe("effectiveGains", () => {
  it("plays every track at its volume when nothing is muted or soloed", () => {
    expect(effectiveGains([t(1), t(0.5), t(0.25)])).toEqual([1, 0.5, 0.25]);
  });

  it("silences muted tracks", () => {
    expect(effectiveGains([t(1, true), t(0.5)])).toEqual([0, 0.5]);
  });

  it("with a solo, only soloed tracks play", () => {
    expect(effectiveGains([t(1), t(0.8, false, true), t(0.6)])).toEqual([0, 0.8, 0]);
  });

  it("solo wins over mute on the same track", () => {
    expect(effectiveGains([t(0.7, true, true), t(1)])).toEqual([0.7, 0]);
  });

  it("a muted track stays silent when another track is soloed", () => {
    expect(effectiveGains([t(1, true), t(1, false, true)])).toEqual([0, 1]);
  });

  it("several solos play together at their own volumes", () => {
    expect(effectiveGains([t(0.9, false, true), t(0.4, false, true), t(1)])).toEqual([0.9, 0.4, 0]);
  });

  it("clamps volume to 0..1", () => {
    expect(effectiveGains([t(2), t(-1), t(Number.NaN)])).toEqual([1, 0, 0]);
  });

  it("returns an empty list for no tracks", () => {
    expect(effectiveGains([])).toEqual([]);
  });
});

describe("track defaults", () => {
  it("starts the click track muted and the others audible", () => {
    expect(defaultTrackState("click")).toEqual({ vol: 1, mute: true, solo: false });
    for (const name of TRACK_NAMES.filter((n) => n !== "click")) {
      expect(defaultTrackState(name)).toEqual({ vol: 1, mute: false, solo: false });
    }
  });

  it("a soloed click track is audible despite its default mute", () => {
    expect(effectiveGains([{ ...defaultTrackState("click"), solo: true }, defaultTrackState("guitar")])).toEqual([1, 0]);
  });

  it("knows the six track names", () => {
    expect(TRACK_NAMES).toEqual(["guitar", "vocals", "bass", "drums", "rest", "click"]);
    expect(isTrackName("bass")).toBe(true);
    expect(isTrackName("piano")).toBe(false);
  });

  it("clampVolume keeps values inside 0..1", () => {
    expect(clampVolume(0.3)).toBe(0.3);
    expect(clampVolume(5)).toBe(1);
    expect(clampVolume(-5)).toBe(0);
  });
});
