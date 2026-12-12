// The TAB cursor loop (plan §4.7). Every animation frame it reads the song time, moves one DOM element
// with `transform`, and scrolls the TAB when needed. No React state changes per frame.
import type { BeatBound } from "../tab/beatBounds";
import { ManualScrollGuard, scrollTargetFor, shouldAutoScroll } from "./autoScroll";
import { type BeatMap, tickToCursor, timeToTick } from "./sync";

/** The part of the audio engine the loop reads: the song time in seconds. */
export interface CursorClock {
  songTime(): number;
}

export interface CursorLoopOptions {
  clock: CursorClock;
  beatMap: BeatMap;
  /** One entry per beat of the rendered TAB, sorted by tick. */
  bounds: readonly BeatBound[];
  /** The element alphaTab lays the rows into; the bounds are relative to it. */
  rowsContainer: HTMLElement;
  /** The element that moves. It must sit at the top-left corner of the scroll container's box. */
  cursor: HTMLElement;
  /** The scroll container that shows the rows. */
  scroller: HTMLElement;
  /** Defaults to window.requestAnimationFrame. */
  requestFrame?: (callback: () => void) => number;
  /** Defaults to window.cancelAnimationFrame. */
  cancelFrame?: (id: number) => void;
  /** Monotonic clock in milliseconds. Defaults to performance.now. */
  now?: () => number;
}

/**
 * Start the loop. Returns a function that stops it and removes its listeners.
 * Manual scrolling (wheel, touch) on the scroller pauses automatic scrolling for 3 seconds.
 */
export function startCursorLoop(options: CursorLoopOptions): () => void {
  const { clock, beatMap, bounds, rowsContainer, cursor, scroller } = options;
  const requestFrame = options.requestFrame ?? ((callback: () => void) => window.requestAnimationFrame(callback));
  const cancelFrame =
    options.cancelFrame ??
    ((id: number) => {
      window.cancelAnimationFrame(id);
    });
  const now = options.now ?? (() => performance.now());
  const guard = new ManualScrollGuard();

  let stopped = false;
  let frameId = 0;
  /** Row that auto-scroll last followed. */
  let followedRow = -1;
  /** Row whose height is currently set on the cursor. */
  let shownRow = -1;

  const onManualScroll = () => {
    guard.noteManualScroll(now());
  };
  scroller.addEventListener("wheel", onManualScroll, { passive: true });
  scroller.addEventListener("touchmove", onManualScroll, { passive: true });

  const frame = () => {
    if (stopped) {
      return;
    }
    const position = tickToCursor(bounds, timeToTick(beatMap, clock.songTime()));
    if (position !== null) {
      const scrollerRect = scroller.getBoundingClientRect();
      const rowsRect = rowsContainer.getBoundingClientRect();
      // Row top and the cursor's x, in the scroll container's coordinates (scrolled content included).
      const rowTop = rowsRect.top - scrollerRect.top + scroller.scrollTop + position.y;
      const left = rowsRect.left - scrollerRect.left + position.x;

      const scroll = shouldAutoScroll({
        row: position.row,
        lastRow: followedRow,
        rowTop,
        rowHeight: position.h,
        scrollTop: scroller.scrollTop,
        viewportHeight: scroller.clientHeight,
        suspended: guard.isSuspended(now()),
      });
      if (scroll) {
        scroller.scrollTop = scrollTargetFor(rowTop, position.h, scroller.clientHeight);
        followedRow = position.row;
      }

      if (shownRow !== position.row) {
        cursor.style.height = `${String(position.h)}px`;
        shownRow = position.row;
      }
      const top = rowTop - scroller.scrollTop;
      cursor.style.transform = `translate(${String(left)}px, ${String(top)}px)`;
    }
    frameId = requestFrame(frame);
  };

  frameId = requestFrame(frame);

  return () => {
    stopped = true;
    cancelFrame(frameId);
    scroller.removeEventListener("wheel", onManualScroll);
    scroller.removeEventListener("touchmove", onManualScroll);
  };
}
