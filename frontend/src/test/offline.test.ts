import { readFileSync, readdirSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// The app must be fully offline: no CDN, no remote fonts, no remote images (plan §2, ADR-0005).
// Files are read with node:fs: Vitest does not return CSS as text through `?raw` imports.
const SRC_DIR = resolve(import.meta.dirname, "..");
const INDEX_HTML = resolve(import.meta.dirname, "../../index.html");

const REMOTE_URL = /(https?:)?\/\/(?!127\.0\.0\.1)[\w.-]+\.[a-z]{2,}/i;

function sourceFiles(): string[] {
  return readdirSync(SRC_DIR, { recursive: true, encoding: "utf8" })
    .filter((name) => /\.(ts|tsx|css)$/.test(name))
    .filter((name) => !name.includes(".test.") && !name.startsWith("test"));
}

describe("offline build", () => {
  it("source files contain no remote URLs", () => {
    const files = sourceFiles();
    expect(files.length).toBeGreaterThan(5);
    for (const name of files) {
      expect(readFileSync(resolve(SRC_DIR, name), "utf8"), name).not.toMatch(REMOTE_URL);
    }
  });

  it("index.html contains no remote URLs", () => {
    expect(readFileSync(INDEX_HTML, "utf8")).not.toMatch(REMOTE_URL);
  });
});
