import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const tokensCss = readFileSync(resolve(import.meta.dirname, "tokens.css"), "utf8");
const globalCss = readFileSync(resolve(import.meta.dirname, "global.css"), "utf8");

/** Token values from plan §4.8. The CSS must define exactly these. */
const EXPECTED_TOKENS: Record<string, string> = {
  "bordo-50": "#FAEEF1",
  "bordo-100": "#F3D9E0",
  "bordo-500": "#A63A58",
  "bordo-600": "#8C2C48",
  "bordo-700": "#74223A",
  "bordo-800": "#5C1B2E",
  "bordo-900": "#431322",
  bg: "#141113",
  "surface-1": "#1E1A1C",
  "surface-2": "#292426",
  "text-1": "#EDE6E8",
  "text-2": "#A79DA1",
};

function parseTokens(css: string): Record<string, string> {
  const tokens: Record<string, string> = {};
  for (const match of css.matchAll(/--([\w-]+):\s*(#[0-9A-Fa-f]{6})\s*;/g)) {
    const [, name, value] = match;
    if (name !== undefined && value !== undefined) {
      tokens[name] = value.toUpperCase();
    }
  }
  return tokens;
}

/** WCAG 2.x relative luminance of a #RRGGBB colour. */
function luminance(hex: string): number {
  const channels = [1, 3, 5].map((offset) => {
    const value = parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  const [r = 0, g = 0, b = 0] = channels;
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** WCAG contrast ratio between two colours, from 1 to 21. */
function contrastRatio(foreground: string, background: string): number {
  const a = luminance(foreground.toUpperCase());
  const b = luminance(background.toUpperCase());
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

const tokens = parseTokens(tokensCss);

describe("design tokens", () => {
  it("defines exactly the tokens of plan §4.8 with their values", () => {
    expect(tokens).toEqual(EXPECTED_TOKENS);
  });

  it("keeps small text off --bordo-700", () => {
    expect(globalCss).not.toMatch(/color:\s*var\(--bordo-700\)/);
  });

  it("gives keyboard focus a visible outline", () => {
    expect(globalCss).toMatch(/:focus-visible\s*\{[^}]*outline:\s*2px solid var\(--bordo-100\)/);
  });
});

describe("WCAG contrast (AA: 4.5:1 for text)", () => {
  const textColours = { "text-1": tokens["text-1"], "text-2": tokens["text-2"] };
  const backgrounds = { bg: tokens.bg, "surface-1": tokens["surface-1"], "surface-2": tokens["surface-2"] };

  for (const [textName, text] of Object.entries(textColours)) {
    for (const [bgName, background] of Object.entries(backgrounds)) {
      it(`${textName} on ${bgName} reaches 4.5:1`, () => {
        expect(contrastRatio(text ?? "", background ?? "")).toBeGreaterThanOrEqual(4.5);
      });
    }
  }

  it("white text on --bordo-700 reaches 4.5:1", () => {
    expect(contrastRatio("#FFFFFF", tokens["bordo-700"] ?? "")).toBeGreaterThanOrEqual(4.5);
  });

  it("text-1 on --bordo-700 reaches 4.5:1", () => {
    expect(contrastRatio(tokens["text-1"] ?? "", tokens["bordo-700"] ?? "")).toBeGreaterThanOrEqual(4.5);
  });

  for (const [bgName, background] of Object.entries(backgrounds)) {
    it(`--bordo-100 on ${bgName} reaches 4.5:1`, () => {
      expect(contrastRatio(tokens["bordo-100"] ?? "", background ?? "")).toBeGreaterThanOrEqual(4.5);
    });
  }

  // --bordo-500 is a non-text accent (sliders, cursor): WCAG 1.4.11 asks for 3:1, not 4.5:1.
  it("--bordo-500 on --bg reaches 3:1 for non-text UI", () => {
    expect(contrastRatio(tokens["bordo-500"] ?? "", tokens.bg ?? "")).toBeGreaterThanOrEqual(3);
  });
});
