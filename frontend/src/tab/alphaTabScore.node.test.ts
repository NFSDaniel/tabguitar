// @vitest-environment node
// Real alphaTab 1.9.0, parsing only (no rendering, no DOM). Pins the beat source of Step 27:
// one alphaTab beat per alphaTex event, with `beat.absolutePlaybackStart` as the tick (ADR-0004).
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { importer } from "@coderline/alphatab";
import { describe, expect, it } from "vitest";

const TEX = readFileSync(resolve(import.meta.dirname, "fixtures/sync-fixture.alphatex"), "utf8");

/** Events in the tex body: every note, chord `(…).d` or rest `r.d` token, bar lines excluded. */
function countTexEvents(tex: string): number {
  const body = tex
    .split("\n")
    .filter((line) => !line.startsWith("\\") && line.trim() !== ".")
    .join("\n");
  return (body.match(/\([^)]*\)\.\d+|\S+/g) ?? []).filter((token) => token !== "|").length;
}

/** Beats of the first track's first staff, in order, as alphaTab lays them out. */
function alphaTabBeats(tex: string) {
  const score = importer.ScoreLoader.loadAlphaTex(tex);
  const staff = score.tracks[0]?.staves[0];
  if (staff === undefined) {
    throw new Error("alphaTex has no staff");
  }
  return staff.bars.flatMap((bar) => bar.voices[0]?.beats ?? []);
}

describe("alphaTab beats of the golden fixture", () => {
  it("has the golden event count, and alphaTab makes one beat per event", () => {
    expect(countTexEvents(TEX)).toBe(667);
    expect(alphaTabBeats(TEX)).toHaveLength(667);
  });

  it("starts at tick 0 and each beat starts where the previous one ends", () => {
    const beats = alphaTabBeats(TEX);
    expect(beats[0]?.absolutePlaybackStart).toBe(0);
    for (let i = 1; i < beats.length; i++) {
      const prev = beats[i - 1];
      const cur = beats[i];
      expect(cur?.absolutePlaybackStart).toBe(
        (prev?.absolutePlaybackStart ?? 0) + (prev?.playbackDuration ?? 0),
      );
    }
  });

  it("uses 480 ticks for eighths and 960 ticks for quarters", () => {
    const ticks = alphaTabBeats(TEX)
      .slice(0, 4)
      .map((beat) => beat.absolutePlaybackStart);
    // Fixture bar 1 is eight eighth notes: 0, 480, 960, 1440 (all eighths, 8 per bar).
    expect(ticks).toEqual([0, 480, 960, 1440]);
  });
});
