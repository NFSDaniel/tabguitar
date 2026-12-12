/**
 * Format a position in seconds as `m:ss`, or `h:mm:ss` from one hour on.
 * Negative, NaN and infinite values are shown as zero.
 */
export function formatTime(seconds: number): string {
  const total = Number.isFinite(seconds) && seconds > 0 ? Math.floor(seconds) : 0;
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const ss = String(secs).padStart(2, "0");
  if (hours > 0) {
    return `${String(hours)}:${String(minutes).padStart(2, "0")}:${ss}`;
  }
  return `${String(minutes)}:${ss}`;
}
