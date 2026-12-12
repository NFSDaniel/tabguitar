import { describe, expect, it } from "vitest";
import { en } from "../i18n/en";
import { isTuningId, tuningLabelKey, tuningOrDefault } from "./tuning";

describe("tuning helpers", () => {
  it("accepts only the tunings the server knows", () => {
    expect(isTuningId("standard")).toBe(true);
    expect(isTuningId("eb")).toBe(true);
    expect(isTuningId("dropd")).toBe(true);
    expect(isTuningId("open")).toBe(false);
  });

  it("keeps a known saved tuning and falls back to standard for anything else", () => {
    expect(tuningOrDefault("dropd")).toBe("dropd");
    expect(tuningOrDefault("")).toBe("standard");
    expect(tuningOrDefault("weird")).toBe("standard");
  });

  it("has a label text for every tuning", () => {
    for (const tuning of ["standard", "eb", "dropd"] as const) {
      expect(en[tuningLabelKey(tuning)]).toBeTruthy();
    }
  });
});
