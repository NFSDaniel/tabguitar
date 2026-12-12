import type { Diagnostics } from "../api/client";

/** The text copied for a bug report: version, operating system, then the last log lines. */
export function formatDiagnostics(diagnostics: Diagnostics): string {
  return [`TabStudio ${diagnostics.version}`, diagnostics.os, ...diagnostics.log_tail].join("\n");
}
