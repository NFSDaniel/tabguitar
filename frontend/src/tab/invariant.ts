// The beat invariant (plan §4.4 rule 8): every song event becomes exactly one alphaTab beat.

/**
 * Number of events in a song.json document (the sum of the events of all measures).
 * Throws when the document does not have the shape of plan §4.4, so a broken file is reported
 * instead of being compared against a wrong number.
 */
export function countSongEvents(song: unknown): number {
  if (typeof song !== "object" || song === null || !("measures" in song)) {
    throw new Error("song.json has no measures list");
  }
  const measures: unknown = song.measures;
  if (!Array.isArray(measures)) {
    throw new Error("song.json measures is not a list");
  }
  let total = 0;
  for (const measure of measures as unknown[]) {
    if (typeof measure !== "object" || measure === null || !("events" in measure)) {
      throw new Error("song.json measure has no events list");
    }
    const events: unknown = measure.events;
    if (!Array.isArray(events)) {
      throw new Error("song.json events is not a list");
    }
    total += events.length;
  }
  return total;
}

/** Result of comparing the expected number of events with the number of laid-out beats. */
export type BeatInvariantResult =
  | { readonly ok: true }
  | { readonly ok: false; readonly expected: number; readonly actual: number };

/** Check that alphaTab laid out exactly one beat per event. */
export function checkBeatInvariant(expected: number, actual: number): BeatInvariantResult {
  return expected === actual ? { ok: true } : { ok: false, expected, actual };
}
