# ADR-0004: Cursor sync: own cursor, `srcPosAudible`, tick source

- Status: accepted (spike B, step 5), pending the user's listening confirmation
- Date: 2026-12-11

## Context

One clock must drive audio and cursor at 0.5x / 0.75x / 1x on a piece whose tempo changes (fixture: 100 to
130 BPM, 3 min). alphaTab version pinned: **`@coderline/alphatab` 1.9.0** (MPL-2.0), player disabled.

## Decisions

### 1. Own cursor, not alphaTab `syncPoints`

alphaTab's player/`syncPoints` machinery wants to own playback (its MIDI or external-media synthesizer) and
interprets time through its own tempo automation. Our truth is the detected beat map, and the audio clock
comes from our worklet. So: alphaTab only renders. `timeToTick` / `tickToTime` / `tickToCursor` (plan §4.7,
`spikes/sync/src/sync.ts`, 16 of the 18 vitest tests) turn the song time into a position, and a DOM element is moved
with `transform` from `requestAnimationFrame`. Tempo in the alphaTex header (`\tempo 100`) is irrelevant for
sync because ticks are quarter-note based (960 per quarter) and the beat map supplies all real timing.

### 2. Tick source: `beat.absolutePlaybackStart`

Verified on the fixture: after `api.tex(...)` with `staveProfile: Tab`, `boundsLookup.staffSystems[].bars[]
.bars[0].beats[]` gives one `BeatBounds` per alphaTex beat; `beat.absolutePlaybackStart` is 0 for the first
beat and 480 / 960 for eighths / quarters (960 ticks per quarter). x is `onNotesX`, row geometry comes from
the staff system. 344 quarter beats of the beat map map to 667 laid-out alphaTab beats (the bar-ending
`r.8` bars are shorter). Beat index `i` of the beat map equals quarter `i` of the score: the real
`beat_map.beats` must start at the first beat of measure 0 and extend through the end of the last measure
(the fixture ends on the last downbeat, so the last half beat is clamped; the real pipeline extrapolates).
Click on a beat uses `lookup.getBeatAtPos(x, y)` and `tickToTime`.

### 3. `srcPosAudible` formula

The worklet keeps `srcPos`, the source frame that is audible at the start of the next output block.
- Bypass (1x): `srcPosAudible = srcPos`.
- Signalsmith: it is fed the window `[end - bufLen, end)` with `end = round(srcPos) + inputLatency` each
  block (seek + process). Measured offline, the output lags by a constant ~61 ms of output time at every
  speed (mean error 60.8 / 61.3 / 61.4 ms at 0.5 / 0.75 / 1.0x, std 0.4 ms). So
  `srcPosAudible = srcPos - speed * 2680` (2680 frames = 60.8 ms, about the reported 2646 input-latency frames
  plus ~34 frames of centroid bias). After this correction the error is 0.03..0.66 ms mean, std ~0.35 ms,
  drift -0.01 ms/min over the whole 3 min song (`bench.ts`, 337 clicks).
- SoundTouch (kept only for the comparison): `srcPosAudible = feedPos - pending - K(speed)`, with
  `K = 309 + 1120/speed` frames fitted from the bench; residual jitter +-15 ms (ADR-0003).

The main thread computes (plan §4.7, tested in `sync.test.ts`):
`songTime = srcPosAudible/44100 + (now - contextTime - (outputLatency + baseLatency))*speed + offset`.
`now` is `AudioContext.currentTime` interpolated with `performance.now()` between render-quantum jumps
(capped at 50 ms). The worklet posts `{srcPosAudible, contextTime, speed, playing}` every 7 blocks (~20 ms).
Realtime check in the pane: songTime slope 0.501 / 0.4996 s per s at 0.5x, no backward steps, paused clock
frozen, seek lands within one report (20 ms).

### 4. Latency calibration

Browser `outputLatency` (reported 40 ms, base 10 ms in the pane) is only an estimate, and Bluetooth devices
lie by 100+ ms. The UI has a -300..+300 ms offset slider (persisted in `localStorage`); in the real app the
value goes to `settings.json` as `latency_offset_ms` (plan §4.6).

## Open points

- Resume after pause shows one tiny backward step of the clock until the first "playing" report (~20 ms).
  Harmless for a cursor; fix by ignoring reports older than the last `play` message if it shows.
- Pause reports `srcPos` (not the lagged audible position), so the clock jumps ~60 ms*speed forward at pause and that in-flight audio is skipped on resume; the end of the song cuts the ~60 ms stretcher tail. Both inaudible/irrelevant for a cursor.
- Seek = `reset()` of the stretcher, so the first ~60 ms after a seek is a short fade-in of stretched audio.
- The bench validates the engine against an offline clock. Real-device drift/latency is covered by the
  user's listening checklist (progress.md).
