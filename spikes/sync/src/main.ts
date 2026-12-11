import { Engine, SAMPLE_RATE, type StretcherKind, loadTrack } from "./engine";
import { effectiveGains } from "./gains";
import { buildBeatBounds, createScore } from "./score";
import { type BeatBound, type BeatMap, tickToCursor, tickToTime, timeToTick } from "./sync";

const $ = <T extends HTMLElement>(id: string): T => document.getElementById(id) as T;
const FIXTURE = "/fixture/";

const ctx = new AudioContext({ sampleRate: SAMPLE_RATE, latencyHint: "interactive" });
let engine: Engine;
let beatMap: BeatMap;
let bounds: BeatBound[] = [];
let duration = 0;
let speed = 1;
let latencyMs = Number(localStorage.getItem("latencyMs") ?? 0);
const tracks = [
  { vol: 1, mute: false, solo: false },
  { vol: 0.8, mute: false, solo: false },
];

function fmt(t: number): string {
  const m = Math.floor(t / 60);
  return `${m}:${(t - m * 60).toFixed(2).padStart(5, "0")}`;
}

function pushGains(): void {
  engine.setGains(effectiveGains(tracks));
}

async function boot(): Promise<void> {
  const [beats, tex] = await Promise.all([
    fetch(`${FIXTURE}beats.json`).then((r) => r.json()),
    fetch(`${FIXTURE}song.alphatex`).then((r) => r.text()),
  ]);
  beatMap = { beats: beats.beats };
  duration = beats.duration_sec;
  $<HTMLInputElement>("seek").max = String(duration);

  const api = createScore($("alphaTab"));
  api.postRenderFinished.on(() => {
    bounds = buildBeatBounds(api);
    $("status").textContent = `ready (${bounds.length} beats laid out, first tick ${bounds[0]?.tick})`;
  });
  api.tex(tex);

  $("scoreWrap").addEventListener("click", (ev) => {
    const lookup = api.renderer.boundsLookup;
    const rect = $("alphaTab").getBoundingClientRect();
    const beat = lookup?.getBeatAtPos(ev.clientX - rect.left, ev.clientY - rect.top);
    if (beat) seekTo(tickToTime(beatMap, beat.absolutePlaybackStart));
  });

  engine = await Engine.create(ctx);
  const loaded = await Promise.all(["guitar.flac", "drums.flac"].map((f) => loadTrack(ctx, `${FIXTURE}${f}`)));
  engine.setTracks(loaded);
  pushGains();
  engine.onEnded = () => ($("play").textContent = "Play");
  for (const id of ["play", "seek"]) $<HTMLButtonElement>(id).disabled = false;
}

function seekTo(t: number): void {
  const clamped = Math.max(0, Math.min(duration, t));
  engine.seek(Math.round(clamped * SAMPLE_RATE));
}

async function togglePlay(): Promise<void> {
  if (engine.report.playing) {
    engine.pause();
    $("play").textContent = "Play";
  } else {
    await ctx.resume();
    if (engine.report.srcPosAudible >= duration * SAMPLE_RATE - 1) seekTo(0);
    engine.play();
    $("play").textContent = "Pause";
  }
}

function wireControls(): void {
  $("play").addEventListener("click", () => void togglePlay());
  window.addEventListener("keydown", (e) => {
    if (e.code === "Space" && !(e.target instanceof HTMLButtonElement) && !(e.target instanceof HTMLSelectElement)) {
      e.preventDefault();
      if (engine) void togglePlay();
    }
  });
  $<HTMLInputElement>("seek").addEventListener("input", (e) => seekTo(Number((e.target as HTMLInputElement).value)));
  document.querySelectorAll<HTMLButtonElement>("button.speed").forEach((b) =>
    b.addEventListener("click", () => {
      speed = Number(b.dataset.speed);
      engine.setSpeed(speed);
      document.querySelectorAll("button.speed").forEach((x) => x.classList.toggle("on", x === b));
    }),
  );
  $<HTMLSelectElement>("stretcher").addEventListener("change", (e) =>
    engine.setStretcher((e.target as HTMLSelectElement).value as StretcherKind),
  );
  $<HTMLInputElement>("bypass").addEventListener("change", (e) =>
    engine.setBypassAtUnity((e.target as HTMLInputElement).checked),
  );
  const lat = $<HTMLInputElement>("latency");
  const setLat = (v: number) => {
    latencyMs = v;
    lat.value = String(v);
    $("latencyVal").textContent = `${v} ms`;
    localStorage.setItem("latencyMs", String(v));
  };
  setLat(latencyMs);
  lat.addEventListener("input", () => setLat(Number(lat.value)));
  $("latencyReset").addEventListener("click", () => setLat(0));
  tracks.forEach((t, i) => {
    $<HTMLInputElement>(`vol${i}`).addEventListener("input", (e) => {
      t.vol = Number((e.target as HTMLInputElement).value);
      pushGains();
    });
    for (const kind of ["mute", "solo"] as const) {
      const b = $<HTMLButtonElement>(`${kind}${i}`);
      b.addEventListener("click", () => {
        t[kind] = !t[kind];
        b.classList.toggle("on", t[kind]);
        pushGains();
      });
    }
  });
}

// --- cursor: DOM transform from requestAnimationFrame, no framework state ---
const cursor = $("cursor");
let lastRow = -1;
let manualScrollAt = -1e9;
for (const ev of ["wheel", "touchmove"] as const) window.addEventListener(ev, () => (manualScrollAt = performance.now()), { passive: true });

function frame(): void {
  if (engine && beatMap) {
    const t = engine.songTime(latencyMs);
    const tick = timeToTick(beatMap, t);
    const pos = tickToCursor(bounds, tick);
    if (pos) {
      cursor.style.height = `${pos.h}px`;
      cursor.style.transform = `translate3d(${pos.x - 1}px, ${pos.y}px, 0)`;
      if (pos.row !== lastRow) {
        lastRow = pos.row;
        if (engine.report.playing && performance.now() - manualScrollAt > 3000) {
          const top = $("scoreWrap").getBoundingClientRect().top + window.scrollY + pos.y;
          window.scrollTo({ top: top - window.innerHeight * 0.3, behavior: "smooth" });
        }
      }
    }
    if (document.activeElement !== $("seek")) $<HTMLInputElement>("seek").value = String(t);
    $("time").textContent = `${fmt(Math.max(0, t))} / ${fmt(duration)}`;
    const a = ctx as AudioContext;
    const mem = (performance as unknown as { memory?: { usedJSHeapSize: number } }).memory;
    $("diag").textContent =
      `tick ${tick.toFixed(0)}  srcPosAudible ${engine.report.srcPosAudible.toFixed(0)}  ctx ${ctx.state}  sr ${ctx.sampleRate}\n` +
      `baseLatency ${(a.baseLatency * 1000).toFixed(1)} ms  outputLatency ${((a.outputLatency ?? 0) * 1000).toFixed(1)} ms  ` +
      `signalsmith latency in/out ${engine.latency.input}/${engine.latency.output} frames  crossOriginIsolated ${self.crossOriginIsolated}` +
      (mem ? `  JS heap ${(mem.usedJSHeapSize / 1048576).toFixed(0)} MB` : "");
  }
  requestAnimationFrame(frame);
}

/** Debug handle for the bench page and manual inspection in the console. */
(window as unknown as { __sync: unknown }).__sync = { get bounds() { return bounds; }, get beatMap() { return beatMap; }, songTime: () => engine.songTime(latencyMs), report: () => engine.report };

wireControls();
boot().then(
  () => {
    $("status").textContent = "ready";
    requestAnimationFrame(frame);
  },
  (e) => ($("status").textContent = `ERROR: ${e}`),
);
