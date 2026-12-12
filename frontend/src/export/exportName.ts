const MAX_NAME_LENGTH = 80;
const FORBIDDEN_CHARACTERS = '<>:"/\\|?*';

/**
 * File name for an export: the song title without characters Windows forbids, then `.gp`.
 * An empty title becomes "song.gp".
 */
export function exportFileName(title: string): string {
  const replaced = title
    .split("")
    .map((character) => (character.charCodeAt(0) < 32 || FORBIDDEN_CHARACTERS.includes(character) ? " " : character))
    .join("");
  const cleaned = replaced
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, MAX_NAME_LENGTH)
    .replace(/[. ]+$/, "")
    .trim();
  return `${cleaned === "" ? "song" : cleaned}.gp`;
}
