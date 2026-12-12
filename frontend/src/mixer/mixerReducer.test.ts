import { describe, expect, it } from "vitest";
import { initialMixerState, mixerReducer } from "./mixerReducer";

describe("mixerReducer", () => {
  it("starts with full volume everywhere and the click track muted", () => {
    const state = initialMixerState();
    expect(state.guitar).toEqual({ vol: 1, mute: false, solo: false });
    expect(state.click).toEqual({ vol: 1, mute: true, solo: false });
  });

  it("toggles mute of one track only", () => {
    const state = mixerReducer(initialMixerState(), { type: "toggleMute", track: "guitar" });
    expect(state.guitar.mute).toBe(true);
    expect(state.bass.mute).toBe(false);
    expect(mixerReducer(state, { type: "toggleMute", track: "guitar" }).guitar.mute).toBe(false);
  });

  it("toggles solo of one track only", () => {
    const state = mixerReducer(initialMixerState(), { type: "toggleSolo", track: "drums" });
    expect(state.drums.solo).toBe(true);
    expect(state.rest.solo).toBe(false);
  });

  it("sets the volume and clamps it to 0..1", () => {
    const state = initialMixerState();
    expect(mixerReducer(state, { type: "setVolume", track: "vocals", vol: 0.4 }).vocals.vol).toBe(0.4);
    expect(mixerReducer(state, { type: "setVolume", track: "vocals", vol: 3 }).vocals.vol).toBe(1);
    expect(mixerReducer(state, { type: "setVolume", track: "vocals", vol: -1 }).vocals.vol).toBe(0);
  });

  it("does not change the state it was given", () => {
    const before = initialMixerState();
    mixerReducer(before, { type: "toggleSolo", track: "bass" });
    expect(before.bass.solo).toBe(false);
  });

  it("reset returns every track to its default", () => {
    let state = mixerReducer(initialMixerState(), { type: "toggleMute", track: "click" });
    state = mixerReducer(state, { type: "setVolume", track: "bass", vol: 0.2 });
    expect(mixerReducer(state, { type: "reset" })).toEqual(initialMixerState());
  });
});
