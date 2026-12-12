import { describe, expect, it, vi } from "vitest";
import {
  type ClickContext,
  type ClickGain,
  type ClickNode,
  type ClickOscillator,
  type Timers,
  createMetronome,
} from "./metronome";

interface Recorded {
  frequency: number;
  starts: number[];
  stops: number[];
  levels: Array<{ value: number; when: number }>;
}

/** A fake AudioContext: records every click the metronome schedules. */
function fakeContext() {
  const clicks: Recorded[] = [];
  const context = {
    currentTime: 0,
    destination: { connect: (node: ClickNode) => node },
    createOscillator(): ClickOscillator {
      const record: Recorded = { frequency: 0, starts: [], stops: [], levels: [] };
      clicks.push(record);
      const oscillator = {
        frequency: {
          get value() {
            return record.frequency;
          },
          set value(next: number) {
            record.frequency = next;
          },
        },
        connect: (node: ClickGain) => node,
        start: (when: number) => {
          record.starts.push(when);
        },
        stop: (when: number) => {
          record.stops.push(when);
        },
      };
      return oscillator;
    },
    createGain(): ClickGain {
      const gain = {
        gain: {
          setValueAtTime: (value: number, when: number) => {
            const last = clicks.at(-1);
            last?.levels.push({ value, when });
          },
        },
        connect: (node: ClickNode) => node,
      };
      return gain;
    },
    close: vi.fn(() => Promise.resolve()),
  };
  return { context: context as unknown as ClickContext, clicks, raw: context };
}

/** Timers that the test fires by hand. */
function manualTimers() {
  let handler: (() => void) | null = null;
  const setIntervalMock = vi.fn((next: () => void) => {
    handler = next;
    return 7;
  });
  const clearIntervalMock = vi.fn();
  const timers: Timers = { setInterval: setIntervalMock, clearInterval: clearIntervalMock };
  return { timers, setIntervalMock, clearIntervalMock, tick: () => handler?.() };
}

describe("createMetronome", () => {
  it("schedules clicks one beat apart at 100 BPM, starting shortly after the start", () => {
    const { context, clicks } = fakeContext();
    const { timers } = manualTimers();
    const metronome = createMetronome(context, { lookaheadSec: 1.3 }, timers);

    metronome.start();

    expect(metronome.running).toBe(true);
    const starts = clicks.flatMap((click) => click.starts);
    // 0.05 s start delay, then one click every 0.6 s, up to 1.3 s ahead of now.
    expect(starts).toEqual([0.05, 0.65, 1.25]);
    expect(clicks.every((click) => click.frequency === 1000)).toBe(true);
  });

  it("schedules further clicks as the clock advances", () => {
    const { context, clicks, raw } = fakeContext();
    const { timers, tick } = manualTimers();
    const metronome = createMetronome(context, { lookaheadSec: 0.1 }, timers);

    metronome.start();
    expect(clicks).toHaveLength(1);

    raw.currentTime = 0.6;
    tick();
    const starts = clicks.flatMap((click) => click.starts);
    expect(starts).toContain(0.65);
  });

  it("does nothing on a second start and stops the timer on stop", () => {
    const { context } = fakeContext();
    const { timers, setIntervalMock, clearIntervalMock } = manualTimers();
    const metronome = createMetronome(context, {}, timers);

    metronome.start();
    metronome.start();
    expect(setIntervalMock).toHaveBeenCalledTimes(1);

    metronome.stop();
    expect(metronome.running).toBe(false);
    expect(clearIntervalMock).toHaveBeenCalledWith(7);

    metronome.stop();
    expect(clearIntervalMock).toHaveBeenCalledTimes(1);
  });

  it("uses the given bpm for the spacing of the clicks", () => {
    const { context, clicks } = fakeContext();
    const { timers } = manualTimers();
    createMetronome(context, { bpm: 60, lookaheadSec: 1.1 }, timers).start();

    const starts = clicks.flatMap((click) => click.starts);
    expect(starts).toEqual([0.05, 1.05]);
  });
});
