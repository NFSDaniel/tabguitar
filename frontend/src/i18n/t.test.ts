import { describe, expect, it } from "vitest";
import { en } from "./en";
import { t } from "./t";

describe("t", () => {
  it("returns the English text for a key", () => {
    expect(t("transport.play")).toBe(en["transport.play"]);
  });

  it("fills placeholders from the variables", () => {
    expect(t("transport.time", { current: "1:02", total: "3:04" })).toBe("1:02 / 3:04");
    expect(t("transport.speed", { value: 0.75 })).toBe("0.75x");
  });

  it("leaves placeholders without a value as they are", () => {
    expect(t("transport.time", { current: "1:02" })).toBe("1:02 / {total}");
  });

  it("has no empty messages", () => {
    for (const text of Object.values(en)) {
      expect(text.trim().length).toBeGreaterThan(0);
    }
  });
});
