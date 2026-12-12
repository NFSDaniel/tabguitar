import { describe, expect, it } from "vitest";
import {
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
    guard.noteManualScroll(10_000);
    expect(guard.isSuspended(10_000)).toBe(true);
    expect(guard.isSuspended(12_999)).toBe(true);
    expect(guard.isSuspended(13_000)).toBe(false);
  });

  it("starts a new pause on each manual scroll", () => {
    const guard = new ManualScrollGuard();
    guard.noteManualScroll(0);
    guard.noteManualScroll(2_000);
    expect(guard.isSuspended(4_500)).toBe(true);
    expect(guard.isSuspended(5_000)).toBe(false);
  });
});
