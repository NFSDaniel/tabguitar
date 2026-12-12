// Messages between the main thread and the engine worklet.
import type { ClockReport } from "./clock";

/** Main thread -> worklet. */
export type ToWorklet =
  | { type: "tracks"; names: string[]; tracks: Float32Array[][] }
  | { type: "gains"; gains: number[] }
  | { type: "play"; epoch: number }
  | { type: "pause"; epoch: number }
  | { type: "seek"; epoch: number; frame: number }
  | { type: "speed"; speed: number };

/** Worklet -> main thread. */
export type FromWorklet =
  | { type: "ready"; inputLatency: number; outputLatency: number }
  | { type: "failed"; message: string }
  | { type: "tracks-loaded"; length: number }
  | ({ type: "report" } & ClockReport)
  | { type: "ended"; epoch: number };

export const WORKLET_PROCESSOR_NAME = "tabstudio-engine";
