import type { SongSummary } from "../api/client";

/**
 * The songs whose title or artist contains the query, ignoring case and surrounding spaces.
 * An empty query keeps every song, in the order given.
 */
export function filterSongs<T extends Pick<SongSummary, "title" | "artist">>(songs: readonly T[], query: string): T[] {
  const needle = query.trim().toLowerCase();
  if (needle === "") {
    return [...songs];
  }
  return songs.filter(
    (song) => song.title.toLowerCase().includes(needle) || song.artist.toLowerCase().includes(needle),
  );
}

/** A date as YYYY-MM-DD in local time, or "" when the text is not a date. */
export function formatSongDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "";
  }
  const year = String(date.getFullYear());
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}
