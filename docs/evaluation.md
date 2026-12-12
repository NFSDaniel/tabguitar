# Evaluation

Quality measurements for the TabStudio pipeline. Regenerate this file with
`cd backend && python -m uv run python ../scripts/evaluate.py --write-doc`.

## Synthetic fixtures (baseline)

| Fixture | Metric | Value | Threshold | Result | Source |
|---|---|---|---|---|---|
| Clean notes (single-note melody) | Note F1 after cleanup (onset +-50 ms, exact pitch) | 1.0000 | >= 0.90 | PASS | synthetic |
| Clean notes (single-note melody) | Note F1 of raw Basic Pitch output (same matching) | 0.7879 | - | - | synthetic |
| Clean notes (single-note melody) | Beat F-measure (+-70 ms) | 1.0000 | >= 0.90 | PASS | synthetic |
| Clean notes (single-note melody) | String/fret accuracy, full pipeline | 1.0000 | - | - | synthetic |
| Clean notes (single-note melody) | String/fret accuracy, fretboard given perfect notes | 1.0000 | - | - | synthetic |
| Distorted power-chord riff | Note F1 after cleanup (onset +-50 ms, exact pitch) | 0.7326 | >= 0.70 | PASS | synthetic |
| Distorted power-chord riff | Note F1 of raw Basic Pitch output (same matching) | 0.4980 | - | - | synthetic |
| Distorted power-chord riff | Beat F-measure (+-70 ms) | 0.9697 | >= 0.90 | PASS | synthetic |
| Distorted power-chord riff | String/fret accuracy, full pipeline | 0.6562 | - | - | synthetic |
| Distorted power-chord riff | String/fret accuracy, fretboard given perfect notes | 0.7188 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | Note F1 after cleanup (onset +-50 ms, exact pitch) | 0.8205 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | Note F1 of raw Basic Pitch output (same matching) | 0.6713 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | Beat F-measure (+-70 ms) | 1.0000 | >= 0.90 | PASS | synthetic |
| Tempo ramp 100 to 130 BPM | String/fret accuracy, full pipeline | 0.9583 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | String/fret accuracy, fretboard given perfect notes | 1.0000 | - | - | synthetic |

**Synthetic rows do NOT validate source separation or real-guitar transcription quality.**
The synthetic guitar audio (Karplus-Strong plucks, optionally through a tanh waveshaper) is
written directly as `stems/guitar.flac`, bypassing Demucs, because the synthetic stem is
near-mute after separation (ADR-0002). The numbers measure only the downstream algorithms
(Basic Pitch, cleanup, beat tracking, quantization, fretboard) on idealised audio.

Notes on the measurements:

- The string/fret ground truth is the position the generator was told to play. Many pitches
  have several playable positions, so a different but valid fingering counts as an error.
- "Fretboard given perfect notes" feeds the ground-truth notes and beat grid straight into
  `assign_positions`, isolating the fingering heuristics from transcription errors.
- Thresholds (clean note F1 >= 0.9, distorted note F1 >= 0.7, beat F >= 0.9 on every fixture)
  are the initial values from plan.md step 22 and must be confirmed by the user. Rows without a
  threshold are tracked only by the regression test (a drop of more than 0.02 fails).
- The baseline stored in `backend/tests/golden/quality_baseline.json` is written by
  `evaluate.py --write-baseline`; `backend/tests/test_quality_regression.py` (slow) compares
  against it.

## GuitarSet subset (pending: needs dataset download approved by the user)

Not measured. This section needs a GuitarSet subset (CC BY 4.0), whose download the user has
not yet approved. Once it is available, the fretboard algorithm receives the annotated notes
and string/fret accuracy is measured against the annotations. No values are reported here.

## Real songs checklist (pending: needs the user)

Not measured. This section needs 1-2 real songs chosen by the user, who must listen to
`guitar.flac`, compare the ASCII TAB with a known TAB, run both `guitar` and `guitar+other`
sources, rate the Signalsmith playback at 0.5x and 0.75x (ADR-0003), and run
`python -m tabstudio process <song> --print`. No observations are recorded here.
