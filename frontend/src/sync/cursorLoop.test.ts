import { afterEach, describe, expect, it } from "vitest";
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

  it("does not auto-scroll for 3 seconds after a manual scroll", () => {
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
});
