/**
 * Title and artist suggested from an audio file path. The directory and the extension are removed,
 * underscores become spaces, and "Artist - Title" in the name is split into the two fields.
 * Without " - " the whole name is the title and the artist stays empty.
 */
export function suggestTitleAndArtist(path: string): { title: string; artist: string } {
  const base = path.split(/[\\/]/).pop() ?? "";
  const dot = base.lastIndexOf(".");
  const stem = dot > 0 ? base.slice(0, dot) : base;
  const cleaned = stem.replace(/_/g, " ").replace(/\s+/g, " ").trim();
  const separator = cleaned.indexOf(" - ");
  if (separator > 0) {
    return {
      artist: cleaned.slice(0, separator).trim(),
      title: cleaned.slice(separator + 3).trim(),
    };
  }
  return { title: cleaned, artist: "" };
}
