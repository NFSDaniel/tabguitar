// alphaTab settings for the TAB view (plan §4.7, ADR-0004): tab staff only, dark colours,
// no player and no alphaTab cursor (the custom cursor is Step 29), no workers, local font only.
import type * as AlphaTab from "@coderline/alphatab";
import type { TabPalette } from "./palette";

/** Font directory, served from the same origin (copied from the alphaTab package, no CDN). */
export const FONT_DIRECTORY = "/font/";

/** Settings accepted by the `AlphaTabApi` constructor (the JSON form). */
export type TabSettings = ConstructorParameters<typeof AlphaTab.AlphaTabApi>[1];

/** Settings for `new AlphaTabApi(host, settings)`. */
export function buildTabSettings(palette: TabPalette): TabSettings {
  return {
    core: {
      fontDirectory: FONT_DIRECTORY,
      // Main thread only: no worker script to serve.
      useWorkers: false,
    },
    player: {
      playerMode: "disabled",
      enableCursor: false,
      enableSeekToClick: false,
      enablePlaybackRangeSelection: false,
    },
    notation: {
      // The title is shown by the app (one line, shortened with an ellipsis): a long file name
      // would otherwise be drawn wider than the TAB and cut off on both sides.
      // Element names (the JSON form) keep the alphaTab enum out of the initial bundle.
      elements: new Map([
        ["ScoreTitle", false],
        ["ScoreSubTitle", false],
        ["ScoreArtist", false],
      ]),
    },
    display: {
      layoutMode: "page",
      scale: 1,
      // "tab" is StaveProfile.Tab: only the TAB staff, no standard notation. alphaTab 1.9.0 documents
      // this setting as deprecated in favour of Staff properties; it is kept because plan §4 pins it
      // for Step 27, and the TAB-only rendering is checked in the browser.
      // eslint-disable-next-line @typescript-eslint/no-deprecated -- pinned by plan §5 Step 27; see the note above
      staveProfile: "tab",
      resources: {
        mainGlyphColor: palette.glyph,
        secondaryGlyphColor: palette.line,
        staffLineColor: palette.line,
        barSeparatorColor: palette.line,
        barNumberColor: palette.line,
        scoreInfoColor: palette.glyph,
      },
    },
  };
}
