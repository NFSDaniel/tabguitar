import { describe, expect, it } from "vitest";
import { en } from "../i18n/en";
import { importErrorKey } from "./importErrors";

describe("importErrorKey", () => {
  it.each([
    ["input_not_found", "import.error.input_not_found"],
    ["unsupported_format", "import.error.unsupported_format"],
    ["too_long", "import.error.too_long"],
    ["decode_failed", "import.error.decode_failed"],
    ["model_missing", "import.error.model_missing"],
    ["out_of_memory", "import.error.out_of_memory"],
    ["internal", "import.error.internal"],
  ] as const)("maps the server code %s to its own message", (code, key) => {
    expect(importErrorKey(code)).toBe(key);
    expect(en[key].length).toBeGreaterThan(20);
  });

  it("maps busy and a lost connection to their messages", () => {
    expect(importErrorKey("busy")).toBe("import.error.busy");
    expect(importErrorKey("connection_lost")).toBe("import.error.connection");
  });

  it("uses the generic message for unknown codes and for no code", () => {
    expect(importErrorKey("something_new")).toBe("import.error.generic");
    expect(importErrorKey("network")).toBe("import.error.generic");
    expect(importErrorKey(null)).toBe("import.error.generic");
  });

  it("gives every mapped key a text in the catalogue", () => {
    for (const code of ["busy", "connection_lost", "internal", "too_long"]) {
      expect(en[importErrorKey(code)]).toBeTruthy();
    }
  });
});
