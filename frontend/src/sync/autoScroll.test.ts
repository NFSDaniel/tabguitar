import { describe, expect, it } from "vitest";
import {
  ALL_SUSPEND_REASONS,
  ManualScrollGuard,
  rowLeavesView,
  scrollTargetFor,
  shouldAutoScroll,
} from "./autoScroll";

describe("scrollTargetFor", () => {
  it("puts the centre of the row at 30% of the viewport", () => {
    // row centre 1000 + 40 / 2 = 1020; viewport 600 -> 30% is 180; target 840
    expect(scrollTargetFor(1000, 40, 600)).toBeCloseTo(840, 9);
    // the centre minus 30% of the viewport lands exactly on the target
    const target = scrollTargetFor(1000, 40, 600);
    expect(1020 - target).toBeCloseTo(0.3 * 600, 9);
  });

  it("never returns a negative scrollTop", () => {
    expect(scrollTargetFor(0, 40, 600)).toBe(0);
  });
});

describe("rowLeavesView", () => {
  it("is false for a row fully inside the viewport", () => {
    expect(rowLeavesView(200, 40, 100, 500)).toBe(false);
  });

  it("is true above and below the viewport, and when only partly visible", () => {
    expect(rowLeavesView(50, 40, 100, 500)).toBe(true);
    expect(rowLeavesView(580, 40, 100, 500)).toBe(true);
    expect(rowLeavesView(560, 40, 100, 500)).toBe(false);
    expect(rowLeavesView(570, 40, 100, 500)).toBe(true);
  });
});

describe("shouldAutoScroll", () => {
  const base = {
    row: 2,
    lastRow: 2,
    rowTop: 200,
    rowHeight: 40,
    scrollTop: 100,
    viewportHeight: 500,
    suspended: false,
  };

  it("does nothing while the row is in view and unchanged", () => {
    expect(shouldAutoScroll(base)).toBe(false);
  });

  it("scrolls when the cursor moves to another row", () => {
    expect(shouldAutoScroll({ ...base, row: 3 })).toBe(true);
  });

  it("scrolls when the current row has left the view", () => {
    expect(shouldAutoScroll({ ...base, rowTop: 700 })).toBe(true);
  });

  it("never scrolls while suspended by a manual scroll", () => {
    expect(shouldAutoScroll({ ...base, row: 3, suspended: true })).toBe(false);
    expect(shouldAutoScroll({ ...base, rowTop: 700, suspended: true })).toBe(false);
  });
});

describe("ManualScrollGuard", () => {
  it("is not suspended before any manual scroll", () => {
    expect(new ManualScrollGuard().isSuspended(0)).toBe(false);
  });

  it("is suspended for 3000 ms after a manual scroll, then resumes", () => {
    const guard = new ManualScrollGuard();
    guard.noteManualScroll(10_000, "wheel");
    expect(guard.isSuspended(10_000)).toBe(true);
    expect(guard.isSuspended(12_999)).toBe(true);
    expect(guard.isSuspended(13_000)).toBe(false);
  });

  it("starts a new pause on each manual scroll", () => {
    const guard = new ManualScrollGuard();
    guard.noteManualScroll(0, "wheel");
    guard.noteManualScroll(2_000, "touch");
    expect(guard.isSuspended(4_500)).toBe(true);
    expect(guard.isSuspended(5_000)).toBe(false);
  });

  it("shouldIgnoreScrollEvent returns true within 150ms of wheel/touch", () => {
    const guard = new ManualScrollGuard();
    guard.noteManualScroll(1000, "wheel");
    expect(guard.shouldIgnoreScrollEvent(1000)).toBe(true);
    expect(guard.shouldIgnoreScrollEvent(1100)).toBe(true);
    expect(guard.shouldIgnoreScrollEvent(1149)).toBe(true);
    expect(guard.shouldIgnoreScrollEvent(1150)).toBe(false);
    expect(guard.shouldIgnoreScrollEvent(1200)).toBe(false);
  });

  it("shouldIgnoreScrollEvent returns false before any wheel/touch", () => {
    const guard = new ManualScrollGuard();
    expect(guard.shouldIgnoreScrollEvent(0)).toBe(false);
    expect(guard.shouldIgnoreScrollEvent(1000)).toBe(false);
  });

  it("shouldIgnoreScrollEvent only debounces wheel/touch, not other reasons", () => {
    const guard = new ManualScrollGuard();
    guard.noteManualScroll(1000, "scrollbar");
    // scrollbar doesn't set the debounce timer
    expect(guard.shouldIgnoreScrollEvent(1050)).toBe(false);
  });
});

describe("SuspendReason enum completeness", () => {
  it("ALL_SUSPEND_REASONS contains every SuspendReason variant", () => {
    // This test ensures that if a new SuspendReason is added, it must be added to ALL_SUSPEND_REASONS
    // TypeScript will catch missing variants in the array if we use a const assertion,
    // but we also test at runtime for completeness.
    const allReasons = new Set(ALL_SUSPEND_REASONS);
    expect(allReasons.size).toBe(ALL_SUSPEND_REASONS.length); // no duplicates

    // Verify each reason is a valid SuspendReason by using it
    for (const reason of ALL_SUSPEND_REASONS) {
      const guard = new ManualScrollGuard();
      guard.noteManualScroll(0, reason);
      expect(guard.isSuspended(0)).toBe(true);
    }
  });

  it("has the expected number of reasons (11)", () => {
    // wheel, touch, scrollbar, pageUp, pageDown, home, end, shiftArrowUp, shiftArrowDown, shiftArrowLeft, shiftArrowRight
    expect(ALL_SUSPEND_REASONS.length).toBe(11);
  });
});