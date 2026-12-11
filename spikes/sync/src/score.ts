import * as alphaTab from "@coderline/alphatab";
import type { BeatBound } from "./sync";

/** Renders song.alphatex tab-only with alphaTab's player disabled (our clock drives everything). */
export function createScore(host: HTMLElement) {
  const api = new alphaTab.AlphaTabApi(host, {
    core: { fontDirectory: "/font/", useWorkers: false },
    player: { enablePlayer: false },
    display: { staveProfile: alphaTab.StaveProfile.Tab, layoutMode: alphaTab.LayoutMode.Page, scale: 1 },
  });
  return api;
}

/** Beat positions from boundsLookup, sorted by tick. Source of the tick: beat.absolutePlaybackStart. */
export function buildBeatBounds(api: alphaTab.AlphaTabApi): BeatBound[] {
  const lookup = api.renderer.boundsLookup;
  const out: BeatBound[] = [];
  if (!lookup) return out;
  lookup.staffSystems.forEach((system, row) => {
    const rowEndX = system.realBounds.x + system.realBounds.w;
    for (const master of system.bars) {
      const barBounds = master.bars[0];
      if (!barBounds) continue;
      for (const bb of barBounds.beats) {
        out.push({
          tick: bb.beat.absolutePlaybackStart,
          x: bb.onNotesX,
          row,
          y: system.visualBounds.y,
          h: system.visualBounds.h,
          rowEndX,
        });
      }
    }
  });
  out.sort((a, b) => a.tick - b.tick);
  return out;
}
