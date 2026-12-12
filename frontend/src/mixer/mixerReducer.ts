// Mixer state and its actions (plan §4.7). One TrackState per track; the rules of effective gains
// live in src/audio/gains.ts.
import { clampVolume, defaultTrackState, type TrackName, type TrackState } from "../audio/gains";

export type MixerState = Readonly<Record<TrackName, TrackState>>;

export type MixerAction =
  | { readonly type: "toggleMute"; readonly track: TrackName }
  | { readonly type: "toggleSolo"; readonly track: TrackName }
  | { readonly type: "setVolume"; readonly track: TrackName; readonly vol: number }
  | { readonly type: "reset" };

/** Every track at its default state: full volume, click muted (plan §4.7). */
export function initialMixerState(): MixerState {
  return {
    guitar: defaultTrackState("guitar"),
    vocals: defaultTrackState("vocals"),
    bass: defaultTrackState("bass"),
    drums: defaultTrackState("drums"),
    rest: defaultTrackState("rest"),
    click: defaultTrackState("click"),
  };
}

/** Pure state transition. Volume is clamped to 0..1. */
export function mixerReducer(state: MixerState, action: MixerAction): MixerState {
  switch (action.type) {
    case "toggleMute":
      return { ...state, [action.track]: { ...state[action.track], mute: !state[action.track].mute } };
    case "toggleSolo":
      return { ...state, [action.track]: { ...state[action.track], solo: !state[action.track].solo } };
    case "setVolume":
      return { ...state, [action.track]: { ...state[action.track], vol: clampVolume(action.vol) } };
    case "reset":
      return initialMixerState();
  }
}
