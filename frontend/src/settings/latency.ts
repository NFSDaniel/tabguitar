/** Limits of the latency offset in milliseconds (plan §4.6, the server rejects other values). */
export const LATENCY_MIN_MS = -150;
export const LATENCY_MAX_MS = 150;

/** Round to a whole millisecond and keep the value within the limits. Non-finite values become 0. */
export function clampLatency(value: number): number {
  if (!Number.isFinite(value)) {
    return 0;
  }
  const rounded = Math.round(value) + 0;
  return Math.min(LATENCY_MAX_MS, Math.max(LATENCY_MIN_MS, rounded));
}

/** Parse the text of the latency field. Returns null when it is empty or not a number. */
export function parseLatency(text: string): number | null {
  const trimmed = text.trim();
  if (trimmed === "") {
    return null;
  }
  const value = Number(trimmed);
  return Number.isFinite(value) ? clampLatency(value) : null;
}
