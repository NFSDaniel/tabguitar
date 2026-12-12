// Auto-scroll rules for the TAB (plan §4.7). Pure functions and a small guard; the DOM work is in
// cursorLoop.ts.

/** Where the centre of the current row sits in the viewport, as a fraction of its height. */
export const ROW_ANCHOR = 0.3;

/** Automatic scrolling pauses for this long after a manual scroll, in milliseconds. */
export const MANUAL_SCROLL_PAUSE_MS = 3000;

/**
 * scrollTop that puts the centre of the row at about 30% from the top of the viewport.
 * Never negative; the browser clamps the bottom end.
 */
export function scrollTargetFor(rowTop: number, rowHeight: number, viewportHeight: number): number {
  const rowCentre = rowTop + rowHeight / 2;
  return Math.max(0, rowCentre - viewportHeight * ROW_ANCHOR);
}

/** True when any part of the row is outside the visible part of the scroll container. */
export function rowLeavesView(rowTop: number, rowHeight: number, scrollTop: number, viewportHeight: number): boolean {
  return rowTop < scrollTop || rowTop + rowHeight > scrollTop + viewportHeight;
}

export interface ScrollDecisionInput {
  /** Row of the cursor now. */
  readonly row: number;
  /** Row that auto-scroll last followed. */
  readonly lastRow: number;
  readonly rowTop: number;
  readonly rowHeight: number;
  readonly scrollTop: number;
  readonly viewportHeight: number;
  /** True during the pause after a manual scroll. */
  readonly suspended: boolean;
}

/** Scroll when the cursor moved to another row, or the current row is out of view; never during a pause. */
export function shouldAutoScroll(input: ScrollDecisionInput): boolean {
  if (input.suspended) {
    return false;
  }
  return (
    input.row !== input.lastRow ||
    rowLeavesView(input.rowTop, input.rowHeight, input.scrollTop, input.viewportHeight)
  );
}

/** Remembers the last manual scroll (wheel, touch) and reports whether automatic scrolling is paused. */
export class ManualScrollGuard {
  private lastManualMs: number | null = null;

  /** Record a manual scroll at `nowMs` (any monotonic millisecond clock). */
  noteManualScroll(nowMs: number): void {
    this.lastManualMs = nowMs;
  }

  /** True until {@link MANUAL_SCROLL_PAUSE_MS} have passed since the last manual scroll. */
  isSuspended(nowMs: number): boolean {
    return this.lastManualMs !== null && nowMs - this.lastManualMs < MANUAL_SCROLL_PAUSE_MS;
  }
}
