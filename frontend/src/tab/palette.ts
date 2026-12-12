// Colours handed to alphaTab. alphaTab cannot read CSS variables, so the values come from the
// design tokens at mount time (plan §4.8, styles/tokens.css) and are passed as hex strings.

/** Token names used by the TAB, read from the document root. */
const TEXT_1 = "--text-1";
const TEXT_2 = "--text-2";

/** Mirror of tokens.css, used only when the stylesheet is not loaded (for example in tests). */
const FALLBACK: Readonly<Record<string, string>> = {
  [TEXT_1]: "#EDE6E8",
  [TEXT_2]: "#A79DA1",
};

export interface TabPalette {
  /** Notes and fret numbers. */
  readonly glyph: string;
  /** Staff lines, bar lines and bar numbers. */
  readonly line: string;
}

/** Read the TAB colours from the design tokens. */
export function readTabPalette(style: Pick<CSSStyleDeclaration, "getPropertyValue">): TabPalette {
  const read = (name: string): string => {
    const value = style.getPropertyValue(name).trim();
    return value === "" ? (FALLBACK[name] ?? "#000000") : value;
  };
  return { glyph: read(TEXT_1), line: read(TEXT_2) };
}
