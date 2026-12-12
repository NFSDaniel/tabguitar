// Mixer rules (plan §4.7). Pure, so they are testable without any audio.

export const TRACK_NAMES = ["guitar", "vocals", "bass", "drums", "rest", "click"] as const;
export type TrackName = (typeof TRACK_NAMES)[number];

export function isTrackName(value: string): value is TrackName {
  return (TRACK_NAMES as readonly string[]).includes(value);
}

export interface TrackState {
  vol: number;
  mute: boolean;
  solo: boolean;
}

/** Volume is a linear gain from 0 to 1. NaN counts as 0. */
export function clampVolume(vol: number): number {
  if (Number.isNaN(vol)) {
    return 0;
  }
  return Math.min(1, Math.max(0, vol));
}

/** Every track starts at full volume; the click track starts muted (plan §4.7). */
export function defaultTrackState(name: TrackName): TrackState {
  return { vol: 1, mute: name === "click", solo: false };
}

/**
 * Effective linear gain per track, in the order given. If at least one track is on Solo, soloed
 * tracks play at their volume and every other track is silent, whatever its Mute flag says
 * (Solo wins over Mute). Otherwise muted tracks are silent and the rest play at their volume.
 */
export function effectiveGains(tracks: readonly TrackState[]): number[] {
  const anySolo = tracks.some((t) => t.solo);
  return tracks.map((t) => {
    const audible = anySolo ? t.solo : !t.mute;
    return audible ? clampVolume(t.vol) : 0;
  });
}
