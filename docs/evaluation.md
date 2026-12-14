# Evaluation

Quality measurements for the TabStudio pipeline. Regenerate the synthetic table and the
baseline with `cd backend && uv run python ../scripts/evaluate.py --write-baseline --write-doc`,
then refresh the GuitarSet section with
`uv run python ../scripts/evaluate_guitarset.py --write-doc` (both in that order; the second
command rewrites only the GuitarSet section). The train/holdout split and its tuning rules are
in the "Tuning protocol" section at the end; `uv run python ../scripts/evaluate_guitarset.py --tune
--write-doc` rewrites only that section and must not be run while choosing parameters.

## Synthetic fixtures (baseline)

| Fixture | Metric | Value | Threshold | Result | Source |
|---|---|---|---|---|---|
| Clean notes (single-note melody) | Note F1 after cleanup (onset +-50 ms, exact pitch) | 1.0000 | >= 0.90 | PASS | synthetic |
| Clean notes (single-note melody) | Note F1 of raw Basic Pitch output (same matching) | 0.7879 | - | - | synthetic |
| Clean notes (single-note melody) | Beat F-measure (+-70 ms) | 1.0000 | >= 0.90 | PASS | synthetic |
| Clean notes (single-note melody) | String/fret accuracy, full pipeline | 1.0000 | - | - | synthetic |
| Clean notes (single-note melody) | String/fret accuracy, fretboard given perfect notes | 1.0000 | - | - | synthetic |
| Distorted power-chord riff | Note F1 after cleanup (onset +-50 ms, exact pitch) | 0.8592 | >= 0.70 | PASS | synthetic |
| Distorted power-chord riff | Note F1 of raw Basic Pitch output (same matching) | 0.4980 | - | - | synthetic |
| Distorted power-chord riff | Beat F-measure (+-70 ms) | 0.9697 | >= 0.90 | PASS | synthetic |
| Distorted power-chord riff | String/fret accuracy, full pipeline | 0.6562 | - | - | synthetic |
| Distorted power-chord riff | String/fret accuracy, fretboard given perfect notes | 0.7188 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | Note F1 after cleanup (onset +-50 ms, exact pitch) | 0.9231 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | Note F1 of raw Basic Pitch output (same matching) | 0.6713 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | Beat F-measure (+-70 ms) | 1.0000 | >= 0.90 | PASS | synthetic |
| Tempo ramp 100 to 130 BPM | String/fret accuracy, full pipeline | 1.0000 | - | - | synthetic |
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

## GuitarSet subset (real acoustic guitar, 30 excerpts)

Source: GuitarSet (Xi et al., 2018, CC BY 4.0), hand-annotated microphone recordings. The
subset is deterministic: for each kind (comp/solo) the 15 styles are ordered alphabetically and
the j-th style is taken from player ``(j + kind_offset) % 6`` (offset 0 for comp, 3 for solo),
so every style appears once per kind, both kinds cover all six players and each player appears
five times. The microphone recording is used directly as the guitar stem, so these rows
measure the downstream algorithms on real guitar audio but **not** source separation.

| Excerpt | Style / kind | Note F1 of raw Basic Pitch output | Note F1 after cleanup | Beat F-measure (+-70 ms) | Tempo error (%) | String/fret accuracy, full pipeline | String/fret accuracy, fretboard given perfect notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 00_BN1-129-Eb_comp | BN1 / comp | 0.4733 | 0.5052 | 0.9091 | 1.1122 | 0.1278 | 0.2331 |
| 01_BN2-131-B_comp | BN2 / comp | 0.5803 | 0.6311 | 1.0000 | 0.4315 | 0.3366 | 0.5220 |
| 02_BN3-119-G_comp | BN3 / comp | 0.4815 | 0.4830 | 0.9922 | 0.8403 | 0.5957 | 0.9504 |
| 03_Funk1-114-Ab_comp | Funk1 / comp | 0.5172 | 0.5786 | 1.0000 | 1.2146 | 0.4885 | 0.8333 |
| 04_Funk2-108-Eb_comp | Funk2 / comp | 0.5089 | 0.5831 | 0.9922 | 0.7937 | 0.5258 | 0.6900 |
| 05_Funk3-112-C#_comp | Funk3 / comp | 0.6095 | 0.6518 | 0.9922 | 0.7937 | 0.5708 | 0.9717 |
| 00_Jazz1-130-D_comp | Jazz1 / comp | 0.5732 | 0.6344 | 0.8434 | 3.8462 | 0.0922 | 0.5194 |
| 01_Jazz2-110-Bb_comp | Jazz2 / comp | 0.5678 | 0.5894 | 1.0000 | 1.0101 | 0.1818 | 0.3273 |
| 02_Jazz3-137-Eb_comp | Jazz3 / comp | 0.6387 | 0.6811 | 1.0000 | 0.4645 | 0.3015 | 0.3618 |
| 03_Rock1-130-A_comp | Rock1 / comp | 0.4841 | 0.5455 | 1.0000 | 0.3344 | 0.5849 | 0.9811 |
| 04_Rock2-142-D_comp | Rock2 / comp | 0.5694 | 0.4973 | 0.9922 | 0.6036 | 0.2068 | 0.7535 |
| 05_Rock3-117-Bb_comp | Rock3 / comp | 0.7352 | 0.6358 | 1.0000 | 1.3807 | 0.1206 | 0.3015 |
| 00_SS1-100-C#_comp | SS1 / comp | 0.3619 | 0.4127 | 1.0000 | 0.0000 | 0.6422 | 0.9706 |
| 01_SS2-107-Ab_comp | SS2 / comp | 0.5473 | 0.5481 | 1.0000 | 0.1335 | 0.2720 | 0.4330 |
| 02_SS3-84-Bb_comp | SS3 / comp | 0.6123 | 0.6014 | 1.0000 | 0.7937 | 0.1915 | 0.3262 |
| 03_BN1-129-Eb_solo | BN1 / solo | 0.5657 | 0.6861 | 0.3590 | 33.5548 | 0.3621 | 0.3966 |
| 04_BN2-131-B_solo | BN2 / solo | 0.5424 | 0.7024 | 0.4950 | 35.4908 | 0.0896 | 0.0746 |
| 05_BN3-119-G_solo | BN3 / solo | 0.4958 | 0.6111 | 0.3469 | 36.9748 | 0.1129 | 0.0645 |
| 00_Funk1-114-Ab_solo | Funk1 / solo | 0.4700 | 0.7031 | 0.3871 | 4.3062 | 0.2241 | 0.2414 |
| 01_Funk2-108-Eb_solo | Funk2 / solo | 0.5328 | 0.6811 | 0.9624 | 1.0101 | 0.1623 | 0.1780 |
| 02_Funk3-112-C#_solo | Funk3 / solo | 0.5348 | 0.4530 | 0.5373 | 0.7937 | 0.1583 | 0.2014 |
| 03_Jazz1-130-D_solo | Jazz1 / solo | 0.5751 | 0.7500 | 1.0000 | 0.3344 | 0.3286 | 0.3857 |
| 04_Jazz2-110-Bb_solo | Jazz2 / solo | 0.5606 | 0.6900 | 0.5000 | 1.0101 | 0.2308 | 0.2179 |
| 05_Jazz3-137-Eb_solo | Jazz3 / solo | 0.5352 | 0.6634 | 0.1364 | 50.2322 | 0.1688 | 0.1039 |
| 00_Rock1-130-A_solo | Rock1 / solo | 0.4252 | 0.6224 | 0.6353 | 3.8462 | 0.1705 | 0.1705 |
| 01_Rock2-142-D_solo | Rock2 / solo | 0.5455 | 0.7803 | 0.7379 | 49.6982 | 0.2281 | 0.2105 |
| 02_Rock3-117-Bb_solo | Rock3 / solo | 0.5053 | 0.7236 | 0.8722 | 0.5530 | 0.4808 | 0.5673 |
| 03_SS1-100-C#_solo | SS1 / solo | 0.5201 | 0.6494 | 0.8367 | 0.0000 | 0.4685 | 0.4955 |
| 04_SS2-107-Ab_solo | SS2 / solo | 0.4561 | 0.6562 | 0.5833 | 0.1335 | 0.4925 | 0.4627 |
| 05_SS3-84-Bb_solo | SS3 / solo | 0.5994 | 0.7345 | 0.4179 | 2.0408 | 0.2072 | 0.1892 |
| **Mean (comp)** | | 0.5507 | 0.5719 | 0.9814 | 0.9168 | 0.3492 | 0.6117 |
| **Mean (solo)** | | 0.5243 | 0.6738 | 0.5872 | 14.6653 | 0.2590 | 0.2640 |
| **Mean** | | 0.5375 | 0.6228 | 0.7843 | 7.7911 | 0.3041 | 0.4378 |

Notes:

- String/fret ground truth comes from the per-string JAMS annotations (`data_source` 0 =
  low E ... 5 = high e); the fret follows from the rounded MIDI pitch in standard tuning.
- "Fretboard given perfect notes" feeds the annotated notes and annotated beat grid straight
  into `assign_positions`, isolating the fingering algorithm from transcription errors.
- Full-pipeline string/fret accuracy also counts missed or wrong pitches as errors.
- Tempo error is measured against the annotated tempo (median detected beat interval).
- "comp" excerpts are steady chord accompaniment and "solo" excerpts are improvised melody.
  The beat tracker is reliable on comp (steady strumming) and commonly locks onto half or double
  tempo on solo (no percussion); see the per-kind means.
- The dataset is not in git: download `annotation.zip` and `audio_mono-mic.zip` from Zenodo
  record 3371780 into `eval_data/guitarset/` (`annotation/` and `audio_mono-mic/` folders).

## Real songs checklist (pending: needs the user)

Not measured. This section needs 1-2 real songs chosen by the user, who must listen to
`guitar.flac`, compare the ASCII TAB with a known TAB, run both `guitar` and `guitar+other`
sources, rate the Signalsmith playback at 0.5x and 0.75x (ADR-0003), and run
`python -m tabstudio process <song> --print`. No observations are recorded here.

## Tuning protocol

The 30 excerpts of the GuitarSet subset are split 50/50 into `train` (15) and `holdout` (15)
by `split_excerpts` (seed 20261214). The split is balanced: each (kind, player) cell
differs by at most one excerpt between the halves, and both halves contain comp and solo. It
depends only on the excerpt ids and the seed.

Protocol:

- `--tune` evaluates every candidate of `TUNING_CANDIDATES` on `train` only and keeps the one
  with the highest train mean of `note_f1_clean`. Only train metrics are used to choose.
- The holdout is evaluated exactly once, after the search, with the chosen candidate. It is
  never evaluated inside the search loop and no parameter is chosen from it.
- Re-running `--tune` after reading holdout numbers and changing the candidates counts as tuning
  on the holdout; the holdout is then spent and a fresh split seed is needed.
- The candidate space has 1 candidate(s); the chosen parameters are `{}`.
- `--split train|holdout` measures one half on its own for diagnosis; `--split-seed` overrides
  the seed (changing it creates a new split, so it counts as a new holdout).

| Half | Excerpts | Note F1 of raw Basic Pitch output | Note F1 after cleanup | Beat F-measure (+-70 ms) | Tempo error (%) | String/fret accuracy, full pipeline | String/fret accuracy, fretboard given perfect notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| train | 15 | 0.5374 | 0.6096 | 0.7771 | 8.1258 | 0.2758 | 0.3973 |
| holdout | 15 | 0.5376 | 0.6360 | 0.7915 | 7.4563 | 0.3325 | 0.4783 |

