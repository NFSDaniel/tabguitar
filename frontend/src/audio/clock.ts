// Clock maths shared by the worklet and the main thread (plan §4.7, ADR-0004). Pure functions and one
// small stateful estimator, no audio objects, so everything here is unit-tested without a browser.

export const SAMPLE_RATE = 44100;

/** Playback speeds the player offers (plan §4.7). */
export const SPEEDS = [0.5, 0.75, 1] as const;
export type Speed = (typeof SPEEDS)[number];

export function isSupportedSpeed(speed: number): speed is Speed {
  return (SPEEDS as readonly number[]).includes(speed);
}

/**
 * Output lag of Signalsmith Stretch in source frames at speed 1: the audio that leaves the stretcher
 * at a block start is the source `speed * 2680` frames before the stretcher input position. 2680 frames
 * = 60.8 ms, measured offline (ADR-0004 §3). Regression-tested by the offline bench (bench.html).
 */
export const SIGNALSMITH_LAG_FRAMES = 2680;

/** The worklet reports every 7 render quanta of 128 frames, about 20 ms. */
export const REPORT_EVERY_BLOCKS = 7;

/** At exactly 1.0x the stretcher is bypassed (exact copy, no latency). */
export function isBypass(speed: number): boolean {
  return speed === 1;
}

/** Source frame that is audible at the start of the next output block, given the stretcher input position. */
export function audibleSrcPos(srcPos: number, speed: number): number {
  return isBypass(speed) ? srcPos : srcPos - speed * SIGNALSMITH_LAG_FRAMES;
}

/**
 * What the worklet reports about itself, about every 20 ms.
 * `epoch` is the number of the last play/pause/seek command the worklet had processed when it made
 * the report; the main thread ignores reports from an older epoch (ADR-0004, open points).
 */
export interface ClockReport {
  /** Source position of the audio leaving the stretcher at block start, in source frames. */
  srcPosAudible: number;
  /** AudioContext.currentTime at that block start, in seconds. */
  contextTime: number;
  speed: number;
  playing: boolean;
  epoch: number;
}

export interface LatencyInfo {
  /** AudioContext.outputLatency in seconds (0 when the browser does not report it). */
  outputLatency: number;
  baseLatency: number;
  /** User correction in milliseconds, from settings (`latency_offset_ms`). */
  offsetMs: number;
}

/**
 * Song time in seconds (plan §4.7):
 * songTime = srcPosAudible/sr + (now - contextTime - (outputLatency + baseLatency)) * speed + offset.
 * When paused the audio is silent, so only the last position and the offset count.
 * The result is never negative.
 */
export function songTimeFrom(report: ClockReport, now: number, latency: LatencyInfo): number {
  const base = report.srcPosAudible / SAMPLE_RATE;
  const offset = latency.offsetMs / 1000;
  if (!report.playing) {
    return Math.max(0, base + offset);
  }
  const elapsed = now - report.contextTime - (latency.outputLatency + latency.baseLatency);
  return Math.max(0, base + elapsed * report.speed + offset);
}

/** Largest interpolation of `currentTime` between render-quantum jumps, in seconds. */
export const MAX_INTERPOLATION_S = 0.05;

/**
 * `AudioContext.currentTime` only advances in jumps of one render quantum or more. This interpolates
 * it with a wall clock between jumps, capped at 50 ms (ADR-0004).
 */
export class ContextTimeSmoother {
  private lastContextTime = 0;
  private lastWallMs = 0;

  now(contextTime: number, wallMs: number, running: boolean): number {
    if (contextTime !== this.lastContextTime) {
      this.lastContextTime = contextTime;
      this.lastWallMs = wallMs;
    }
    if (!running) {
      return contextTime;
    }
    return contextTime + Math.min(MAX_INTERPOLATION_S, Math.max(0, wallMs - this.lastWallMs) / 1000);
  }
}

/**
 * Main-thread clock. Holds the last accepted worklet report and answers `songTime`.
 *
 * Commands (`play`, `pause`, `seek`) open a new epoch; the worklet echoes the epoch it has applied, so a
 * report that was already in flight before the command (older epoch) never moves the clock.
 */
export class ClockEstimator {
  private report: ClockReport = { srcPosAudible: 0, contextTime: 0, speed: 1, playing: false, epoch: 0 };
  private currentEpoch = 0;
  /** After a resume: the clock waits here until the audio that was just started reaches the output. */
  private hold: number | null = null;

  get epoch(): number {
    return this.currentEpoch;
  }

  get last(): Readonly<ClockReport> {
    return this.report;
  }

  /** Open a new epoch for a play/pause/seek command and return its number (sent to the worklet). */
  beginCommand(): number {
    this.currentEpoch += 1;
    return this.currentEpoch;
  }

  /** Take a worklet report. Returns false (and changes nothing) when it is older than the last command. */
  accept(report: ClockReport): boolean {
    if (report.epoch < this.currentEpoch) {
      return false;
    }
    this.report = report;
    return true;
  }

  /**
   * Jump the clock to a source frame right away (seek), without waiting for the worklet. Frozen until
   * the first report of the new epoch arrives.
   */
  jumpTo(frame: number, contextTime: number): void {
    this.report = { ...this.report, srcPosAudible: frame, contextTime, playing: false };
    this.hold = null;
  }

  /**
   * Resume: the first report after `play` anchors at the paused position, but the audio needs the output
   * latency to be heard, so the latency-compensated estimate would start below the position the clock was
   * frozen at (a step back). Keep the clock at `songTime` until the estimate has caught up with it.
   */
  holdAt(songTime: number): void {
    this.hold = songTime;
  }

  /** Stop extrapolating at the current estimate (pause), until the worklet's pause report arrives. */
  freeze(now: number): void {
    // Every block the worklet has produced will still be heard (the device plays out its buffer), so the
    // final position is the worklet's position now: no latency compensation, and it matches the
    // worklet's own pause report, so the clock does not move again when that arrives.
    const frame = songTimeFrom(this.report, now, { outputLatency: 0, baseLatency: 0, offsetMs: 0 }) * SAMPLE_RATE;
    this.report = { ...this.report, srcPosAudible: frame, contextTime: now, playing: false };
    this.hold = null;
  }

  songTime(now: number, latency: LatencyInfo): number {
    const estimate = songTimeFrom(this.report, now, latency);
    if (this.hold === null) {
      return estimate;
    }
    if (!this.report.playing) {
      return estimate;
    }
    if (estimate >= this.hold) {
      this.hold = null;
      return estimate;
    }
    return this.hold;
  }
}
