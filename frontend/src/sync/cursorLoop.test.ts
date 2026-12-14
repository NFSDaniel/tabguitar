import { afterEach, describe, expect, it, vi } from "vitest";
import type { BeatBound } from "../tab/beatBounds";
import { type CursorLoopOptions, startCursorLoop } from "./cursorLoop";
import type { BeatMap } from "./sync";

/** One beat per second: beat i is at tick 960 * i. */
const beatMap: BeatMap = { beats: [0, 1, 2, 3, 4].map((t) => ({ t })) };

/** Row 0 holds beats at x=100, 200, 300; row 1 starts at x=100 at y=120. */
const bounds: BeatBound[] = [
  { tick: 0, x: 100, row: 0, y: 0, h: 80, rowEndX: 400 },
  { tick: 960, x: 200, row: 0, y: 0, h: 80, rowEndX: 400 },
  { tick: 1920, x: 300, row: 0, y: 0, h: 80, rowEndX: 400 },
  { tick: 2880, x: 100, row: 1, y: 120, h: 80, rowEndX: 400 },
  { tick: 3840, x: 250, row: 1, y: 120, h: 80, rowEndX: 400 },
];

/** Reads the x and y of a `translate(...)` transform. jsdom drops a 0 y, so y defaults to 0. */
function translateOf(element: HTMLElement): { x: number; y: number } {
  const match = /translate\((-?[\d.]+)px(?:, (-?[\d.]+)px)?\)/.exec(element.style.transform);
  if (match === null) {
    throw new Error(`not a translate: ${element.style.transform}`);
  }
  return { x: Number(match[1]), y: Number(match[2] ?? 0) };
}

/** Fake frame scheduler: frames run only when the test calls `runFrame`. */
function fakeFrames() {
  let pending: (() => void) | null = null;
  const cancelled: number[] = [];
  return {
    requestFrame: (callback: () => void) => {
      pending = callback;
      return 7;
    },
    cancelFrame: (id: number) => {
      cancelled.push(id);
    },
    runFrame: () => {
      const run = pending;
      pending = null;
      run?.();
    },
    cancelled,
  };
}

/** A scroll container with a settable scrollTop and a fixed 500 px viewport. */
function makeScroller(): HTMLElement {
  const scroller = document.createElement("div");
  let top = 0;
  Object.defineProperty(scroller, "scrollTop", {
    configurable: true,
    get: () => top,
    set: (value: number) => {
      top = value;
    },
  });
  Object.defineProperty(scroller, "clientHeight", { configurable: true, value: 500 });
  scroller.getBoundingClientRect = () => new DOMRect(0, 0, 800, 500);
  return scroller;
}

function makeRows(scroller: HTMLElement): HTMLElement {
  const rows = document.createElement("div");
  // Rows keep their place in the content: the visible top moves with the scroll.
  rows.getBoundingClientRect = () => new DOMRect(0, -scroller.scrollTop, 800, 1000);
  return rows;
}

function makeKeyEvent(code: string, shiftKey = false): KeyboardEvent {
  return new KeyboardEvent("keydown", { code, shiftKey, bubbles: true, cancelable: true });
}

describe("startCursorLoop", () => {
  let stop: (() => void) | null = null;

  afterEach(() => {
    stop?.();
    stop = null;
  });

  function setup(songTime: { value: number }, overrides: Partial<CursorLoopOptions> = {}) {
    const frames = fakeFrames();
    const scroller = makeScroller();
    const rows = makeRows(scroller);
    const cursor = document.createElement("div");
    let clockMs = 0;
    const options: CursorLoopOptions = {
      clock: { songTime: () => songTime.value },
      beatMap,
      bounds,
      rowsContainer: rows,
      cursor,
      scroller,
      requestFrame: frames.requestFrame,
      cancelFrame: frames.cancelFrame,
      now: () => clockMs,
      ...overrides,
    };
    stop = startCursorLoop(options);
    return {
      frames,
      scroller,
      cursor,
      setNow: (ms: number) => {
        clockMs = ms;
      },
    };
  }

  it("moves the cursor to the beat at the song time", () => {
    const songTime = { value: 0.5 }; // tick 480: halfway between x 100 and x 200
    const { frames, cursor } = setup(songTime);
    frames.runFrame();
    expect(translateOf(cursor)).toEqual({ x: 150, y: 0 });
    expect(cursor.style.height).toBe("80px");
  });

  it("follows the cursor onto the next row and scrolls the row to 30%", () => {
    const songTime = { value: 3 }; // tick 2880: first beat of row 1 (y 120)
    const { frames, cursor, scroller } = setup(songTime);
    frames.runFrame();
    // row centre 160, 30% of 500 is 150: scrolled by 10, so the row (top 120) is drawn at 110
    expect(scroller.scrollTop).toBe(10);
    expect(translateOf(cursor)).toEqual({ x: 100, y: 110 });
  });

  it("does not scroll again while the same row stays in view", () => {
    const songTime = { value: 3 };
    const { frames, scroller } = setup(songTime);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
    frames.runFrame();
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after a manual wheel scroll", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    scroller.dispatchEvent(new Event("wheel"));
    setNow(1_500);
    songTime.value = 3; // move to row 1 during the pause
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after a manual touch scroll", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    scroller.dispatchEvent(new Event("touchmove"));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after a scrollbar drag (scroll event not from auto-scroll)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame(); // First frame at time 0, row 0, no scroll needed

    setNow(1_000);
    // Simulate user dragging scrollbar: scroll event without lastScrollWasAuto being true
    scroller.dispatchEvent(new Event("scroll"));

    // Verify the guard was notified by checking suspension at a time within the pause
    setNow(1_500);
    songTime.value = 3; // Move to row 1 during the pause
    frames.runFrame(); // Should be suspended, no scroll
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000); // Past the 3s pause
    frames.runFrame(); // Should resume and scroll to row 1
    expect(scroller.scrollTop).toBe(10);
  });

  it("wheel followed by scroll within 150ms does NOT restart the pause (scroll is debounced)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    scroller.dispatchEvent(new Event("wheel")); // Starts 3s pause until 4000
    setNow(1_100); // 100ms later, within debounce window
    scroller.dispatchEvent(new Event("scroll")); // Should be ignored, not restart pause

    // At 2500 (1500ms after wheel), still suspended from wheel
    setNow(2_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    // At 4500 (3500ms after wheel), pause should expire
    setNow(4_500);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("auto-scroll's own programmatic scroll does not suspend (scroll event from auto-scroll is ignored)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame(); // This triggers auto-scroll to row 0 (no scroll needed yet)

    // Move to row 1 - this will trigger auto-scroll
    setNow(1_000);
    songTime.value = 3;
    frames.runFrame();
    // Auto-scroll happened, scrollTop should be 10
    expect(scroller.scrollTop).toBe(10);

    // The scroll event from auto-scroll should NOT suspend
    // Advance time but stay within 3 seconds - if auto-scroll's scroll suspended, next frame wouldn't scroll
    setNow(1_500);
    songTime.value = 3.5; // Still row 1, but cursor moves within row
    frames.runFrame();
    // Should still be at scrollTop 10 (no new scroll needed, but suspension would be wrong)
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after PageUp key (on window)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("PageUp"));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after PageDown key (on window)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("PageDown"));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after Home key (on window)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("Home"));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after End key (on window)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("End"));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after Shift+ArrowUp (on window)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("ArrowUp", true));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after Shift+ArrowDown (on window)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("ArrowDown", true));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after Shift+ArrowLeft (on window)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("ArrowLeft", true));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("does not auto-scroll for 3 seconds after Shift+ArrowRight (on window)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("ArrowRight", true));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);

    setNow(4_000);
    frames.runFrame();
    expect(scroller.scrollTop).toBe(10);
  });

  it("arrow keys WITHOUT Shift do NOT suspend auto-scroll (they are seek keys)", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller, setNow } = setup(songTime);
    frames.runFrame();

    setNow(1_000);
    window.dispatchEvent(makeKeyEvent("ArrowLeft", false));
    setNow(1_500);
    songTime.value = 3;
    frames.runFrame();
    // ArrowLeft without Shift is a seek key, should NOT suspend
    expect(scroller.scrollTop).toBe(10);

    setNow(2_000);
    window.dispatchEvent(makeKeyEvent("ArrowRight", false));
    setNow(2_500);
    songTime.value = 0.5;
    frames.runFrame();
    expect(scroller.scrollTop).toBe(0);
  });

  it("stops on request: no more frames run and the pending frame is cancelled", () => {
    const songTime = { value: 0.5 };
    const { frames, cursor } = setup(songTime);
    const before = cursor.style.transform;
    stop?.();
    stop = null;
    songTime.value = 3;
    frames.runFrame();
    expect(cursor.style.transform).toBe(before);
    expect(frames.cancelled).toEqual([7]);
  });

  it("cleanup removes all event listeners", () => {
    const songTime = { value: 0.5 };
    const { frames, scroller } = setup(songTime);
    frames.runFrame();

    // Spy on removeEventListener
    const scrollerRemoveSpy = vi.spyOn(scroller, "removeEventListener");
    const windowRemoveSpy = vi.spyOn(window, "removeEventListener");

    stop?.();
    stop = null;

    // Verify scroller listeners were removed
    const scrollerCalls = scrollerRemoveSpy.mock.calls.map((c) => c[0]);
    expect(scrollerCalls).toContain("wheel");
    expect(scrollerCalls).toContain("touchmove");
    expect(scrollerCalls).toContain("scroll");
    expect(scrollerRemoveSpy).toHaveBeenCalledTimes(3);

    // Verify window keydown listener was removed
    const windowCalls = windowRemoveSpy.mock.calls.map((c) => c[0]);
    expect(windowCalls).toContain("keydown");
    expect(windowRemoveSpy).toHaveBeenCalledTimes(1);
  });
});