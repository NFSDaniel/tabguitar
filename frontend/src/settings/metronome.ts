// A click track for the latency calibration (Settings). It schedules short clicks on an AudioContext-like
// object, so the scheduling is unit-tested with a fake context. The real AudioContext has this shape.

export interface ClickNode {
  connect(destination: ClickNode): ClickNode;
}

export interface ClickOscillator extends ClickNode {
  readonly frequency: { value: number };
  start(when: number): void;
  stop(when: number): void;
}

export interface ClickGain extends ClickNode {
  readonly gain: { setValueAtTime(value: number, when: number): void };
}

export interface ClickContext {
  readonly currentTime: number;
  readonly destination: ClickNode;
  createOscillator(): ClickOscillator;
  createGain(): ClickGain;
  close(): Promise<void>;
}

export interface MetronomeOptions {
  /** Beats per minute. Default 100 (plan: calibration click). */
  bpm?: number;
  /** How far ahead, in seconds, clicks are scheduled. */
  lookaheadSec?: number;
  /** How often the scheduler runs, in milliseconds. */
  intervalMs?: number;
}

export interface Timers {
  setInterval(handler: () => void, ms: number): number;
  clearInterval(id: number): void;
}

export interface Metronome {
  start(): void;
  stop(): void;
  readonly running: boolean;
}

const CLICK_FREQUENCY_HZ = 1000;
const CLICK_LEVEL = 0.3;
const CLICK_LENGTH_SEC = 0.03;
/** Delay before the first click, so it is not scheduled in the past. */
const START_DELAY_SEC = 0.05;

const browserTimers: Timers = {
  setInterval: (handler, ms) => window.setInterval(handler, ms),
  clearInterval: (id) => {
    window.clearInterval(id);
  },
};

function scheduleClick(context: ClickContext, when: number): void {
  const oscillator = context.createOscillator();
  const gain = context.createGain();
  oscillator.frequency.value = CLICK_FREQUENCY_HZ;
  gain.gain.setValueAtTime(CLICK_LEVEL, when);
  gain.gain.setValueAtTime(0, when + CLICK_LENGTH_SEC);
  oscillator.connect(gain);
  gain.connect(context.destination);
  oscillator.start(when);
  oscillator.stop(when + CLICK_LENGTH_SEC + 0.01);
}

/** A metronome that clicks on every beat from the moment it starts until it is stopped. */
export function createMetronome(
  context: ClickContext,
  options: MetronomeOptions = {},
  timers: Timers = browserTimers,
): Metronome {
  const beatSec = 60 / (options.bpm ?? 100);
  const lookahead = options.lookaheadSec ?? 0.1;
  const intervalMs = options.intervalMs ?? 25;
  let timerId: number | null = null;
  let nextTime = 0;

  const schedule = () => {
    const horizon = context.currentTime + lookahead;
    while (nextTime < horizon) {
      scheduleClick(context, nextTime);
      nextTime += beatSec;
    }
  };

  return {
    get running() {
      return timerId !== null;
    },
    start() {
      if (timerId !== null) {
        return;
      }
      nextTime = context.currentTime + START_DELAY_SEC;
      schedule();
      timerId = timers.setInterval(schedule, intervalMs);
    },
    stop() {
      if (timerId === null) {
        return;
      }
      timers.clearInterval(timerId);
      timerId = null;
    },
  };
}

/** The audio context of the browser (created on demand, when the user starts the click). */
export function createBrowserClickContext(): ClickContext {
  return new AudioContext();
}
