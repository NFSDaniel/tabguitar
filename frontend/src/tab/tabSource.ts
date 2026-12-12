// Loads what the TAB view needs for one song through the API client (plan §4.6):
// the alphaTex text and the expected number of beats, counted from song.json.
import type { ApiClient } from "../api/client";
import { countSongEvents } from "./invariant";

export interface TabSource {
  /** Contents of song.alphatex. */
  readonly tex: string;
  /** Number of events in song.json: alphaTab must lay out exactly this many beats. */
  readonly expectedBeats: number;
}

/** Fetch song.alphatex and song.json of a song. Throws on any HTTP error or malformed JSON. */
export async function loadTabSource(
  client: ApiClient,
  songId: string,
  fetchFn: typeof fetch,
): Promise<TabSource> {
  const [texResponse, songResponse] = await Promise.all([
    fetchFn(client.mediaUrl(songId, "song.alphatex")),
    fetchFn(client.mediaUrl(songId, "song.json")),
  ]);
  if (!texResponse.ok) {
    throw new Error(`song.alphatex: HTTP ${String(texResponse.status)}`);
  }
  if (!songResponse.ok) {
    throw new Error(`song.json: HTTP ${String(songResponse.status)}`);
  }
  const tex = await texResponse.text();
  const song: unknown = await songResponse.json();
  return { tex, expectedBeats: countSongEvents(song) };
}
