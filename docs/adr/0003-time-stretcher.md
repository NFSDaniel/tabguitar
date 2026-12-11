# ADR-0003: Time stretcher: Signalsmith Stretch

- Status: accepted (spike B, step 5), pending the user's listening confirmation
- Date: 2026-12-11

## Context

The player changes speed (0.5x / 0.75x / 1x) without changing pitch. Plan §2 fixes one AudioWorklet that
sums all tracks and feeds the sum through **one** stretcher, so tracks stay sample-aligned and the cost is
that of one track. The candidates were Signalsmith Stretch (`signalsmith-stretch` 1.3.2, WASM) and
SoundTouch (`@soundtouchjs/core` 2.1.1, pure JS, its `Stretch` stage run in tempo mode). Both were run inside
the same worklet (`spikes/sync/src/engine.worklet.ts`) on the synthetic fixture (guitar + click track).

## Decision

**Signalsmith Stretch**, with the stretcher bypassed at exactly 1.0x.

## Evidence (offline bench, `spikes/sync/src/bench.ts`, Chrome-based pane, 44.1 kHz)

Method: render the drums track (a click on every beat) through the engine in an `OfflineAudioContext`, take
the position the worklet reports (`srcPosAudible`), predict when each click must appear in the output, and
compare with the energy centroid of the rendered click.

| | Signalsmith | SoundTouch |
|---|---|---|
| Position error after calibration, 0.5x (mean / std / range) | 0.03 / 0.33 / -0.7..+1.1 ms (337 clicks, whole song) | -0.8 / 14.2 / -19..+24 ms |
| Same at 0.75x | 0.45 / 0.38 / -0.4..+1.6 ms | 1.3 / 6.7 / -10..+14 ms |
| Drift over the 3 min song | -0.01 ms/min at 0.5x, -0.03 ms/min at 0.75x | not measurable (jitter larger than drift) |
| Latency (output side, before compensation) | 2646 frames = 60 ms, fixed | 32-58 ms, depends on speed |
| CPU, whole worklet (2 tracks mixed + stretch), 0.5x | 6.7% of one core (render time / audio time) | 7.3% |
| CPU at 1x through the stretcher | 5.8% | 14% |
| License | MIT | `@soundtouchjs/*` declare MPL-2.0 (the C++ original is LGPL-2.1; the npm lineage `soundtouchjs` 0.3.0 is LGPL-2.1) |

Why this decides it: Signalsmith consumes the source through a `seek(position, rate)` call every block, so
the source position of the output is known exactly and the cursor can follow it to ~1 ms. SoundTouch is a
streaming WSOLA: output appears in sequence-sized chunks, so the position of the audible sample can only be
estimated from buffer fill levels, with +-15 ms jitter at 0.5x. That alone breaks "cursor on the beat line".
Signalsmith also has a clearer license and no higher CPU cost.

Sound quality is the user's call (A/B selector in the spike page); the synthetic Karplus-Strong guitar is
not a real distorted guitar, so quality on real recordings is re-checked at step 22.

## Consequences

- Production code vendors the Signalsmith WASM bundle. The npm package only exposes a buffer-based node that
  owns its input buffers, which cannot mix tracks inside the worklet. The spike therefore loads
  `SignalsmithStretch.mjs` as text, cuts out the emscripten factory and evaluates it inside the worklet
  (`new Function`), then drives the module's exported `_seek` / `_process` exactly as the package's own
  processor does. For the real app, copy the file (MIT, notice in `THIRD_PARTY_NOTICES.md`) into the repo
  instead of reaching into `node_modules`.
- Needs `new Function` and WebAssembly compilation inside the AudioWorklet: do not serve a CSP without
  `'unsafe-eval'` / `'wasm-unsafe-eval'` for the app origin.
- Default preset: block 120 ms, 60 ms of input latency plus 60 ms of output latency. Do not pick the
  `cheaper` preset unless CPU becomes a problem.
- At 1.0x the stretcher is bypassed (exact copy, zero latency). The spike has a checkbox to disable this for
  A/B comparison.
