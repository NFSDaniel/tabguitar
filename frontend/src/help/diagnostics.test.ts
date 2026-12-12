import { describe, expect, it } from "vitest";
import { formatDiagnostics } from "./diagnostics";

describe("formatDiagnostics", () => {
  it("writes the version, the operating system and then each log line", () => {
    const text = formatDiagnostics({
      version: "1.4.0",
      os: "Windows 11",
      log_tail: ["2026-12-12 10:00 started", "2026-12-12 10:01 import done"],
    });

    expect(text).toBe("TabStudio 1.4.0\nWindows 11\n2026-12-12 10:00 started\n2026-12-12 10:01 import done");
  });

  it("keeps only the first two lines when the log is empty", () => {
    expect(formatDiagnostics({ version: "1.0.0", os: "Linux", log_tail: [] })).toBe("TabStudio 1.0.0\nLinux");
  });
});
