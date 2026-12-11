/** Mixer rules from plan.md §4.7: Solo wins over Mute. */
export interface TrackState {
  vol: number;
  mute: boolean;
  solo: boolean;
}

/** Effective linear gain per track. */
export function effectiveGains(tracks: readonly TrackState[]): number[] {
  const anySolo = tracks.some((t) => t.solo);
  return tracks.map((t) => (anySolo ? (t.solo ? t.vol : 0) : t.mute ? 0 : t.vol));
}
