// Dev-only page to try the real engine against the real local server (not in the production build).
// Exposes `window.__engine` with the engine, an analyser on its output and the song's stem URLs.
import { createApiClient, tokenFromUrl } from "../../api/client";
import { AudioEngine } from "../engine";
import type { EngineContext, EngineNode } from "../engine";
import { WORKLET_PROCESSOR_NAME } from "../messages";
import { workletUrl, stemSources } from "../defaultEngine";

const params = new URLSearchParams(window.location.search);
const api = createApiClient({ token: tokenFromUrl(window.location.href) });
const songId = params.get("song") ?? "demo";

let analyser: AnalyserNode | null = null;

const engine = new AudioEngine({
  createContext: () => new AudioContext({ sampleRate: 44100, latencyHint: "interactive" }),
  workletUrl,
  createNode: (context: EngineContext): EngineNode => {
    const audioContext = context as unknown as AudioContext;
    const node = new AudioWorkletNode(audioContext, WORKLET_PROCESSOR_NAME, {
      numberOfInputs: 0,
      numberOfOutputs: 1,
      outputChannelCount: [2],
    });
    analyser = audioContext.createAnalyser();
    analyser.fftSize = 8192;
    return {
      port: node.port as unknown as EngineNode["port"],
      connectOutput: () => {
        if (analyser) {
          node.connect(analyser);
          analyser.connect(audioContext.destination);
        }
      },
      disconnect: () => {
        node.disconnect();
      },
    };
  },
});

/** Level (RMS, 0..1) of the output over the last analyser window, and the energy near some frequencies. */
function measure(freqs: number[]): { rms: number; bins: Record<string, number> } {
  if (!analyser) {
    return { rms: 0, bins: {} };
  }
  const time = new Float32Array(analyser.fftSize);
  analyser.getFloatTimeDomainData(time);
  const rms = Math.sqrt(time.reduce((s, v) => s + v * v, 0) / time.length);
  const bins: Record<string, number> = {};
  for (const f of freqs) {
    // Goertzel over the window
    const w = (2 * Math.PI * f) / 44100;
    let re = 0;
    let im = 0;
    time.forEach((v, i) => {
      re += v * Math.cos(w * i);
      im -= v * Math.sin(w * i);
    });
    bins[String(f)] = (2 * Math.hypot(re, im)) / time.length;
  }
  return { rms, bins };
}

(window as unknown as { __engine: unknown }).__engine = { engine, api, songId, stems: () => stemSources(api, songId), measure };
const status = document.getElementById("out");
if (status) {
  status.textContent = "ready: window.__engine";
}
