/** Noise words that make a bracketed part of a file name a download label, not a title. */
const LABEL_WORDS =
  /official|video|videoclip|clip|audio|lyric|lyrics|visualizer|hd|hq|4k|remaster|oficial/i;

/** Remove trailing "[video oficial]", "(Official Audio)" and similar labels; keeps other brackets. */
function stripLabels(text: string): string {
  let result = text;
  for (;;) {
    const next = result.replace(/\s*[[(]([^\])]*)[\])]\s*$/, (whole, inner: string) =>
      LABEL_WORDS.test(inner) ? "" : whole,
    );
    if (next === result) {
      return result.trim();
    }
    result = next;
  }
}

/**
 * Title and artist suggested from an audio file path. The directory and the extension are removed,
 * underscores become spaces, trailing download labels such as "[video oficial]" are dropped, and
 * "Artist - Title" in the name is split into the two fields.
 * Without " - " the whole name is the title and the artist stays empty.
 */
export function suggestTitleAndArtist(path: string): { title: string; artist: string } {
  const base = path.split(/[\\/]/).pop() ?? "";
  const dot = base.lastIndexOf(".");
  const stem = dot > 0 ? base.slice(0, dot) : base;
  const spaced = stem.replace(/_/g, " ").replace(/\s+/g, " ").trim();
  // A name made only of labels keeps its text rather than becoming an empty title.
  const cleaned = stripLabels(spaced) || spaced;
  const separator = cleaned.indexOf(" - ");
  if (separator > 0) {
    return {
      artist: cleaned.slice(0, separator).trim(),
      title: cleaned.slice(separator + 3).trim(),
    };
  }
  return { title: cleaned, artist: "" };
}
