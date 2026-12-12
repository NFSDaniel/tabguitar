// Wires the engine to the real browser: AudioContext at 44.1 kHz, the bundled worklet, same-origin fetch.
// Kept apart from engine.ts so that unit tests never import the Vite `?worker&url` module.
import type { ApiClient } from "../api/client";
import { AudioEngine } from "./engine";
import type { EngineContext, EngineNode } from "./engine";
import { WORKLET_PROCESSOR_NAME } from "./messages";
import type { StemSource } from "./engine";
import { TRACK_NAMES } from "./gains";
import workletUrl from "./engine.worklet.ts?worker&url";

/** Real `AudioWorkletNode` behind the `EngineNode` interface. */
export function createWorkletNode(context: EngineContext): EngineNode {
  const audioContext = context as unknown as BaseAudioContext;
  const node = new AudioWorkletNode(audioContext, WORKLET_PROCESSOR_NAME, {
    numberOfInputs: 0,
    numberOfOutputs: 1,
    outputChannelCount: [2],
  });
  return {
    port: node.port as unknown as EngineNode["port"],
    connectOutput: () => {
      node.connect(audioContext.destination);
    },
    disconnect: () => {
      node.disconnect();
    },
  };
}

export { workletUrl };

/** The engine for the app: one `AudioContext({sampleRate: 44100, latencyHint: "interactive"})`. */
export function createAudioEngine(): AudioEngine {
  return new AudioEngine({
    createContext: () => new AudioContext({ sampleRate: 44100, latencyHint: "interactive" }),
    createNode: createWorkletNode,
    workletUrl,
  });
}

/** Stem sources for a song: `stems/<name>.flac` served by `/media/<id>/...` (plan §4.3). */
export function stemSources(api: Pick<ApiClient, "mediaUrl">, songId: string): StemSource[] {
  return TRACK_NAMES.map((name) => ({ name, url: api.mediaUrl(songId, `stems/${name}.flac`) }));
}
