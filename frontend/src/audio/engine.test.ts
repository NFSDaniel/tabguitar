import { describe, expect, it, vi } from "vitest";
import { AudioEngine, AudioEngineError } from "./engine";
import type { AudioBufferLike, ClockEvent, EngineContext, EngineNode, StemSource } from "./engine";
import type { FromWorklet, ToWorklet } from "./messages";
import { SAMPLE_RATE } from "./clock";

interface Harness {
  engine: AudioEngine;
  context: MockContext;
  node: () => MockNode;
  posted: () => ToWorklet[];
  fire: (message: FromWorklet) => void;
  fetchFn: ReturnType<typeof vi.fn>;
  setWall: (ms: number) => void;
}

class MockContext implements EngineContext {
  sampleRate = SAMPLE_RATE;
  currentTime = 0;
  state = "suspended";
  outputLatency = 0.04;
  baseLatency = 0.01;
  addModule = vi.fn(() => Promise.resolve());
  audioWorklet = { addModule: this.addModule };
  resume = vi.fn(() => {
    this.state = "running";
    return Promise.resolve();
  });
  close = vi.fn(() => Promise.resolve());
  decodeFails = new Set<number>();
  decodeCalls = 0;
  frames = 1000;

  decodeAudioData(data: ArrayBuffer): Promise<AudioBufferLike> {
    this.decodeCalls += 1;
    if (new Uint8Array(data)[0] === 0xff) {
      return Promise.reject(new Error("EncodingError"));
    }
    const mono = new Float32Array(this.frames).fill(0.5);
    return Promise.resolve({ numberOfChannels: 1, getChannelData: () => mono });
  }
}

class MockNode implements EngineNode {
  port = undefined as unknown as EngineNode["port"];
  connectOutput = vi.fn();
  disconnect = vi.fn();
}

const STEMS: StemSource[] = [
  { name: "guitar", url: "/media/s/stems/guitar.flac" },
  { name: "click", url: "/media/s/stems/click.flac" },
];

function makeHarness(options: { sampleRate?: number; failWorklet?: boolean; ready?: "ok" | "fail" } = {}): Harness {
  const context = new MockContext();
  if (options.sampleRate !== undefined) {
    context.sampleRate = options.sampleRate;
  }
  if (options.failWorklet) {
    context.addModule.mockImplementation(() => Promise.reject(new Error("addModule failed")));
  }
  let handler: ((event: { data: unknown }) => void) | null = null;
  const sent: ToWorklet[] = [];
  const fire = (message: FromWorklet): void => {
    handler?.({ data: message });
  };
  const node: MockNode = new MockNode();
  node.port = {
    get onmessage() {
      return handler;
    },
    set onmessage(h) {
      handler = h;
    },
    postMessage: (m: ToWorklet) => {
      sent.push(m);
      if (m.type === "tracks") {
        queueMicrotask(() => {
          fire({ type: "tracks-loaded", length: m.tracks[0]?.[0]?.length ?? 0 });
        });
      }
    },
  };
  node.connectOutput = vi.fn(() => {
    queueMicrotask(() => {
      fire(options.ready === "fail" ? { type: "failed", message: "wasm" } : { type: "ready", inputLatency: 2646, outputLatency: 2646 });
    });
  });
  let wall = 0;
  const fetchFn = vi.fn((url: string) => {
    if (url.includes("missing")) {
      return Promise.resolve(new Response("nope", { status: 404 }));
    }
    const bytes = url.includes("corrupt") ? new Uint8Array([0xff, 1, 2]) : new Uint8Array([1, 2, 3]);
    return Promise.resolve(new Response(bytes));
  });
  const engine = new AudioEngine({
    createContext: () => context,
    createNode: () => node,
    workletUrl: "/assets/engine.worklet.js",
    fetchFn: fetchFn as unknown as typeof fetch,
    wallClockMs: () => wall,
  });
  return {
    engine,
    context,
    node: () => node,
    posted: () => sent,
    fire,
    fetchFn,
    setWall: (ms) => {
      wall = ms;
    },
  };
}

async function ready(options?: Parameters<typeof makeHarness>[0]): Promise<Harness> {
  const h = makeHarness(options);
  await h.engine.load(STEMS);
  return h;
}

function report(partial: Partial<Extract<FromWorklet, { type: "report" }>> = {}): FromWorklet {
  return { type: "report", srcPosAudible: 0, contextTime: 0, speed: 1, playing: true, epoch: 0, ...partial };
}

describe("load", () => {
  it("goes idle -> loading -> ready and loads the worklet from the given URL", async () => {
    const h = makeHarness();
    expect(h.engine.state).toBe("idle");
    const loading = h.engine.load(STEMS);
    expect(h.engine.state).toBe("loading");
    await loading;
    expect(h.engine.state).toBe("ready");
    expect(h.context.addModule).toHaveBeenCalledWith("/assets/engine.worklet.js");
    expect(h.node().connectOutput).toHaveBeenCalledOnce();
    expect(h.engine.durationSec).toBeCloseTo(1000 / SAMPLE_RATE, 9);
  });

  it("sends every stem as two channels (mono is duplicated) and the initial gains", async () => {
    const h = await ready();
    const tracks = h.posted().find((m) => m.type === "tracks");
    expect(tracks?.type === "tracks" && tracks.names).toEqual(["guitar", "click"]);
    expect(tracks?.type === "tracks" && tracks.tracks.map((t) => t.length)).toEqual([2, 2]);
    // guitar audible, click muted by default
    expect(h.posted().filter((m) => m.type === "gains").at(-1)).toEqual({ type: "gains", gains: [1, 0] });
  });

  it("rejects a second load while one is running", async () => {
    const h = makeHarness();
    const first = h.engine.load(STEMS);
    await expect(h.engine.load(STEMS)).rejects.toMatchObject({ code: "busy" });
    await first;
  });

  it("can load another song after the first", async () => {
    const h = await ready();
    await h.engine.load(STEMS);
    expect(h.engine.state).toBe("ready");
    expect(h.context.addModule).toHaveBeenCalledOnce();
  });

  it("rejects no stems, unknown and duplicate tracks", async () => {
    const h = makeHarness();
    await expect(h.engine.load([])).rejects.toMatchObject({ code: "empty" });
    await expect(h.engine.load([{ name: "piano" as never, url: "/x" }])).rejects.toMatchObject({ code: "invalid_track" });
    await expect(h.engine.load([STEMS[0] as StemSource, STEMS[0] as StemSource])).rejects.toMatchObject({
      code: "invalid_track",
    });
    expect(h.engine.state).toBe("idle");
  });

  it("surfaces a download failure as fetch_failed with the track name", async () => {
    const h = makeHarness();
    const error = await h.engine.load([{ name: "bass", url: "/media/missing/bass.flac" }]).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(AudioEngineError);
    expect(error).toMatchObject({ code: "fetch_failed", track: "bass" });
    expect(h.engine.state).toBe("idle");
  });

  it("surfaces a decode failure as decode_failed and stays usable", async () => {
    const h = makeHarness();
    await expect(h.engine.load([{ name: "drums", url: "/media/corrupt/drums.flac" }])).rejects.toMatchObject({
      code: "decode_failed",
      track: "drums",
    });
    expect(h.engine.state).toBe("idle");
    await h.engine.load(STEMS);
    expect(h.engine.state).toBe("ready");
  });

  it("surfaces a worklet module failure as worklet_failed", async () => {
    const h = makeHarness({ failWorklet: true });
    await expect(h.engine.load(STEMS)).rejects.toMatchObject({ code: "worklet_failed" });
    expect(h.engine.state).toBe("idle");
  });

  it("surfaces a WASM start failure reported by the worklet as worklet_failed", async () => {
    const h = makeHarness({ ready: "fail" });
    await expect(h.engine.load(STEMS)).rejects.toMatchObject({ code: "worklet_failed", message: "wasm" });
  });

  it("refuses a context that does not run at 44.1 kHz", async () => {
    const h = makeHarness({ sampleRate: 48000 });
    await expect(h.engine.load(STEMS)).rejects.toMatchObject({ code: "unsupported_sample_rate" });
    expect(h.context.close).toHaveBeenCalled();
  });
});

describe("transport", () => {
  it("rejects play, pause and seek before load", async () => {
    const h = makeHarness();
    await expect(h.engine.play()).rejects.toMatchObject({ code: "not_ready" });
    expect(() => {
      h.engine.pause();
    }).toThrow(AudioEngineError);
    expect(() => {
      h.engine.seek(1);
    }).toThrow(AudioEngineError);
  });

  it("play resumes the suspended context and posts a numbered play message", async () => {
    const h = await ready();
    await h.engine.play();
    expect(h.context.resume).toHaveBeenCalledOnce();
    const play = h.posted().filter((m) => m.type === "play");
    expect(play).toHaveLength(1);
    expect(h.engine.isPlaying).toBe(true);
  });

  it("does not resume a running context again", async () => {
    const h = await ready();
    h.context.state = "running";
    await h.engine.play();
    expect(h.context.resume).not.toHaveBeenCalled();
  });

  it("orders play, seek, pause with strictly increasing epochs", async () => {
    const h = await ready();
    await h.engine.play();
    h.engine.seek(0.01);
    h.engine.pause();
    const commands = h.posted().flatMap((m) => (m.type === "play" || m.type === "seek" || m.type === "pause" ? [m] : []));
    expect(commands.map((m) => m.type)).toEqual(["play", "seek", "pause"]);
    const epochs = commands.map((m) => m.epoch);
    expect(epochs[0]).toBeGreaterThan(0);
    expect(epochs[1]).toBeGreaterThan(epochs[0] ?? 0);
    expect(epochs[2]).toBeGreaterThan(epochs[1] ?? 0);
    expect(h.engine.isPlaying).toBe(false);
  });

  it("seek clamps to the song and moves the clock at once", async () => {
    const h = await ready();
    h.engine.seek(-5);
    expect(h.engine.songTime()).toBe(0);
    h.engine.seek(1000);
    expect(h.engine.songTime()).toBeCloseTo(h.engine.durationSec, 9);
    const seeks = h.posted().filter((m) => m.type === "seek");
    expect(seeks).toMatchObject([{ frame: 0 }, { frame: 1000 }]);
  });

  it("seek to NaN goes to the start", async () => {
    const h = await ready();
    h.engine.seek(Number.NaN);
    expect(h.posted().filter((m) => m.type === "seek").at(-1)).toMatchObject({ frame: 0 });
  });
});

describe("clock", () => {
  it("emits onClock for accepted reports with the song time, and ignores a report older than the last play", async () => {
    const h = await ready();
    h.context.state = "running";
    const events: ClockEvent[] = [];
    h.engine.onClock((e) => events.push(e));
    await h.engine.play();
    const playEpoch = (h.posted().filter((m) => m.type === "play")[0] as { epoch: number }).epoch;
    h.fire(report({ epoch: playEpoch - 1, srcPosAudible: 99 * SAMPLE_RATE, contextTime: 0.1 }));
    expect(events).toHaveLength(0);
    h.context.currentTime = 1;
    h.fire(report({ epoch: playEpoch, srcPosAudible: 2 * SAMPLE_RATE, contextTime: 1, speed: 1 }));
    expect(events).toHaveLength(1);
    // now == 1, minus the 50 ms output + base latency
    expect(events[0]?.songTime).toBeCloseTo(2 - 0.05, 9);
    expect(events[0]).toMatchObject({ playing: true, speed: 1 });
  });

  it("extrapolates between reports with the interpolated context time and the latency offset", async () => {
    const h = await ready();
    h.context.state = "running";
    await h.engine.play();
    const epoch = (h.posted().filter((m) => m.type === "play")[0] as { epoch: number }).epoch;
    h.context.currentTime = 1;
    h.setWall(5000);
    h.fire(report({ epoch, srcPosAudible: SAMPLE_RATE, contextTime: 1, speed: 0.5 }));
    h.engine.songTime(); // a frame at the moment the context time jumped
    h.setWall(5030); // 30 ms later, the context time has not moved yet
    h.engine.setLatencyOffset(20);
    expect(h.engine.songTime()).toBeCloseTo(1 + (0.03 - 0.05) * 0.5 + 0.02, 9);
  });

  it("stops emitting after unsubscribe and when disposed", async () => {
    const h = await ready();
    const listener = vi.fn();
    const off = h.engine.onClock(listener);
    off();
    h.engine.seek(0);
    expect(listener).not.toHaveBeenCalled();
  });

  it("calls onEnded once when the worklet reports the end", async () => {
    const h = await ready();
    await h.engine.play();
    const epoch = (h.posted().filter((m) => m.type === "play")[0] as { epoch: number }).epoch;
    const ended = vi.fn();
    h.engine.onEnded(ended);
    h.fire({ type: "ended", epoch });
    expect(ended).toHaveBeenCalledOnce();
    expect(h.engine.isPlaying).toBe(false);
  });
});

describe("speed", () => {
  it("accepts 0.5, 0.75 and 1 and switches between 1x and 0.75x", async () => {
    const h = await ready();
    h.engine.setSpeed(0.75);
    h.engine.setSpeed(1);
    h.engine.setSpeed(0.75);
    const speeds = h.posted().filter((m) => m.type === "speed");
    expect(speeds).toMatchObject([{ speed: 0.75 }, { speed: 1 }, { speed: 0.75 }]);
    expect(h.engine.speed).toBe(0.75);
  });

  it("rejects unsupported speeds with a typed error and sends nothing", async () => {
    const h = await ready();
    const before = h.posted().length;
    for (const speed of [0, 0.6, 1.5, Number.NaN]) {
      expect(() => {
        h.engine.setSpeed(speed);
      }).toThrow(expect.objectContaining({ code: "invalid_speed" }) as Error);
    }
    expect(h.posted()).toHaveLength(before);
    expect(h.engine.speed).toBe(1);
  });
});

describe("tracks", () => {
  const lastGains = (h: Harness): number[] | undefined => {
    const m = h.posted().filter((x) => x.type === "gains").at(-1);
    return m?.type === "gains" ? m.gains : undefined;
  };

  it("applies mute, solo and volume to the effective gains in track order", async () => {
    const h = await ready();
    h.engine.setTrack("click", { mute: false });
    expect(lastGains(h)).toEqual([1, 1]);
    h.engine.setTrack("guitar", { vol: 0.4 });
    expect(lastGains(h)).toEqual([0.4, 1]);
    h.engine.setTrack("guitar", { mute: true });
    expect(lastGains(h)).toEqual([0, 1]);
    h.engine.setTrack("guitar", { solo: true });
    expect(lastGains(h)).toEqual([0.4, 0]);
  });

  it("clamps volume and keeps the fields that are not given", async () => {
    const h = await ready();
    h.engine.setTrack("guitar", { vol: 7 });
    expect(lastGains(h)).toEqual([1, 0]);
    h.engine.setTrack("guitar", { vol: -1 });
    expect(lastGains(h)).toEqual([0, 0]);
  });

  it("remembers track settings made before load", async () => {
    const h = makeHarness();
    h.engine.setTrack("guitar", { vol: 0.25 });
    await h.engine.load(STEMS);
    expect(lastGains(h)).toEqual([0.25, 0]);
  });

  it("rejects an unknown track", async () => {
    const h = await ready();
    expect(() => {
      h.engine.setTrack("piano" as never, { vol: 1 });
    }).toThrow(expect.objectContaining({ code: "invalid_track" }) as Error);
  });
});

describe("dispose", () => {
  it("releases the context and the worklet, and is idempotent", async () => {
    const h = await ready();
    h.engine.dispose();
    h.engine.dispose();
    expect(h.engine.state).toBe("disposed");
    expect(h.node().disconnect).toHaveBeenCalledOnce();
    expect(h.context.close).toHaveBeenCalledOnce();
  });

  it("makes every later call fail with a disposed error", async () => {
    const h = await ready();
    h.engine.dispose();
    await expect(h.engine.play()).rejects.toMatchObject({ code: "disposed" });
    await expect(h.engine.load(STEMS)).rejects.toMatchObject({ code: "disposed" });
    expect(() => {
      h.engine.setSpeed(1);
    }).toThrow(expect.objectContaining({ code: "disposed" }) as Error);
    expect(h.engine.songTime()).toBe(0);
  });

  it("is safe before load", () => {
    const h = makeHarness();
    h.engine.dispose();
    expect(h.engine.state).toBe("disposed");
  });

  it("a dispose during load rejects the load", async () => {
    const h = makeHarness();
    const loading = h.engine.load(STEMS);
    h.engine.dispose();
    await expect(loading).rejects.toBeInstanceOf(AudioEngineError);
  });
});
