import { describe, expect, it } from "vitest";
import { exportFileName } from "./exportName";

describe("exportFileName", () => {
  it("adds the .gp extension to the title", () => {
    expect(exportFileName("Creep")).toBe("Creep.gp");
  });

  it("replaces the characters Windows forbids in file names", () => {
    expect(exportFileName('AC/DC: "Back" <in> black|red?*')).toBe("AC DC Back in black red.gp");
  });

  it("collapses spaces and drops trailing dots and spaces", () => {
    expect(exportFileName("  My   song .. ")).toBe("My song.gp");
  });

  it("replaces control characters", () => {
    expect(exportFileName("a\tb\nc")).toBe("a b c.gp");
  });

  it("uses song.gp for an empty title", () => {
    expect(exportFileName("")).toBe("song.gp");
    expect(exportFileName(" ... ")).toBe("song.gp");
  });

  it("limits the length of the name", () => {
    const name = exportFileName("x".repeat(200));
    expect(name).toBe(`${"x".repeat(80)}.gp`);
  });
});
