import { describe, expect, it } from "vitest";
import { buildTabSettings } from "./alphaTabSettings";
import { readTabPalette } from "./palette";

describe("readTabPalette", () => {
  it("uses the design tokens when the stylesheet provides them", () => {
    const values: Record<string, string> = { "--text-1": " #111111 ", "--text-2": "#222222" };
    const style = { getPropertyValue: (name: string) => values[name] ?? "" };
    expect(readTabPalette(style)).toEqual({ glyph: "#111111", line: "#222222" });
  });

  it("falls back to the token values when the stylesheet is not loaded", () => {
    expect(readTabPalette({ getPropertyValue: () => "" })).toEqual({
      glyph: "#EDE6E8",
      line: "#A79DA1",
    });
  });
});

describe("buildTabSettings", () => {
  const settings = buildTabSettings({ glyph: "#EDE6E8", line: "#A79DA1" });

  it("shows only the TAB staff, with the player and its cursor off", () => {
    expect(settings.display).toMatchObject({ staveProfile: "tab" });
    expect(settings.player?.playerMode).toBe("disabled");
    expect(settings.player?.enableCursor).toBe(false);
    expect(settings.player?.enableSeekToClick).toBe(false);
    expect(settings.player?.enablePlaybackRangeSelection).toBe(false);
  });

  it("loads the font from the same origin and runs without workers", () => {
    expect(settings.core?.fontDirectory).toBe("/font/");
    expect(settings.core?.useWorkers).toBe(false);
  });

  it("paints notes with --text-1 and lines with --text-2", () => {
    const resources = settings.display?.resources;
    expect(resources).toMatchObject({
      mainGlyphColor: "#EDE6E8",
      staffLineColor: "#A79DA1",
      barSeparatorColor: "#A79DA1",
      barNumberColor: "#A79DA1",
    });
  });
});
