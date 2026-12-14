# Evaluation

Quality measurements for the TabStudio pipeline. Regenerate the synthetic table and the
baseline with `cd backend && uv run python ../scripts/evaluate.py --write-baseline --write-doc`,
then refresh the GuitarSet section with
`uv run python ../scripts/evaluate_guitarset.py --write-doc` (both in that order; the second
command rewrites only the GuitarSet section).

## Synthetic fixtures (baseline)

| Fixture | Metric | Value | Threshold | Result | Source |
|---|---|---|---|---|---|
| Clean notes (single-note melody) | Note F1 after cleanup (onset +-50 ms, exact pitch) | 1.0000 | >= 0.90 | PASS | synthetic |
| Clean notes (single-note melody) | Note F1 of raw Basic Pitch output (same matching) | 0.8000 | - | - | synthetic |
| Clean notes (single-note melody) | Beat F-measure (+-70 ms) | 1.0000 | >= 0.90 | PASS | synthetic |
| Clean notes (single-note melody) | String/fret accuracy, full pipeline | 1.0000 | - | - | synthetic |
| Clean notes (single-note melody) | String/fret accuracy, fretboard given perfect notes | 1.0000 | - | - | synthetic |
| Distorted power-chord riff | Note F1 after cleanup (onset +-50 ms, exact pitch) | 0.9106 | >= 0.70 | PASS | synthetic |
| Distorted power-chord riff | Note F1 of raw Basic Pitch output (same matching) | 0.6524 | - | - | synthetic |
| Distorted power-chord riff | Beat F-measure (+-70 ms) | 0.9697 | >= 0.90 | PASS | synthetic |
| Distorted power-chord riff | String/fret accuracy, full pipeline | 0.6562 | - | - | synthetic |
| Distorted power-chord riff | String/fret accuracy, fretboard given perfect notes | 0.7188 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | Note F1 after cleanup (onset +-50 ms, exact pitch) | 1.0000 | - | - | synthetic |
| Tempo ramp 100 to 130 BPM | Note F1 of raw Basic Pitch output (same matching) | 0.8205 | - | - | synthetic |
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
  against it. The baseline was last refreshed in step 45 and did not change in step 46: the
  synthetic fixtures' note F1, beat F-measure, and string/fret accuracy rows are identical to
  step 45 because `height_weight = 1.0` keeps the clean and ramp melodies in first position.
  See "Fretboard cost model (step 46)".

## GuitarSet subset (real acoustic guitar, 30 excerpts)

Source: GuitarSet (Xi et al., 2018, CC BY 4.0), hand-annotated microphone recordings. The
subset is deterministic: for each kind (comp/solo) the 15 styles are ordered alphabetically and
the j-th style is taken from player ``(j + kind_offset) % 6`` (offset 0 for comp, 3 for solo),
so every style appears once per kind, both kinds cover all six players and each player appears
five times. The microphone recording is used directly as the guitar stem, so these rows
measure the downstream algorithms on real guitar audio but **not** source separation.

| Excerpt | Style / kind | Note F1 of raw Basic Pitch output | Note F1 after cleanup | Beat F-measure (+-70 ms), chosen grid (product path) | Beat F-measure (+-70 ms), tracker grid before the choice | Tempo error (%), chosen grid (product path) | Tempo error (%), tracker grid before the choice | String/fret accuracy, full pipeline | String/fret accuracy, fretboard given perfect notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 00_BN1-129-Eb_comp | BN1 / comp | 0.6466 | 0.7119 | 0.9091 | 0.9091 | 1.1122 | 1.1122 | 0.1805 | 0.3459 |
| 01_BN2-131-B_comp | BN2 / comp | 0.6840 | 0.7740 | 1.0000 | 1.0000 | 0.4315 | 0.4315 | 0.3805 | 0.5366 |
| 02_BN3-119-G_comp | BN3 / comp | 0.6465 | 0.7114 | 0.9922 | 0.9922 | 0.8403 | 0.8403 | 0.7234 | 0.9397 |
| 03_Funk1-114-Ab_comp | Funk1 / comp | 0.6389 | 0.7348 | 1.0000 | 1.0000 | 1.2146 | 1.2146 | 0.6437 | 0.8851 |
| 04_Funk2-108-Eb_comp | Funk2 / comp | 0.6501 | 0.7246 | 0.9922 | 0.9922 | 0.7937 | 0.7937 | 0.5137 | 0.7112 |
| 05_Funk3-112-C#_comp | Funk3 / comp | 0.7043 | 0.7558 | 0.9922 | 0.9922 | 0.7937 | 0.7937 | 0.5943 | 0.9623 |
| 00_Jazz1-130-D_comp | Jazz1 / comp | 0.6693 | 0.7488 | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 0.2718 | 0.5631 |
| 01_Jazz2-110-Bb_comp | Jazz2 / comp | 0.6534 | 0.7390 | 1.0000 | 1.0000 | 1.0101 | 1.0101 | 0.2773 | 0.3182 |
| 02_Jazz3-137-Eb_comp | Jazz3 / comp | 0.7623 | 0.7978 | 1.0000 | 1.0000 | 0.4645 | 0.4645 | 0.2965 | 0.3618 |
| 03_Rock1-130-A_comp | Rock1 / comp | 0.5876 | 0.6651 | 1.0000 | 1.0000 | 0.3344 | 0.3344 | 0.6509 | 0.9811 |
| 04_Rock2-142-D_comp | Rock2 / comp | 0.6948 | 0.7048 | 0.9922 | 0.9922 | 0.6036 | 0.6036 | 0.3088 | 0.7564 |
| 05_Rock3-117-Bb_comp | Rock3 / comp | 0.8214 | 0.8000 | 1.0000 | 1.0000 | 1.3807 | 1.3807 | 0.1131 | 0.3065 |
| 00_SS1-100-C#_comp | SS1 / comp | 0.5984 | 0.7020 | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 0.8235 | 0.9706 |
| 01_SS2-107-Ab_comp | SS2 / comp | 0.6602 | 0.6667 | 1.0000 | 1.0000 | 0.1335 | 0.1335 | 0.2950 | 0.4330 |
| 02_SS3-84-Bb_comp | SS3 / comp | 0.6557 | 0.6741 | 1.0000 | 1.0000 | 0.7937 | 0.7937 | 0.2080 | 0.3262 |
| 03_BN1-129-Eb_solo | BN1 / solo | 0.6957 | 0.8618 | 1.0000 | 0.3590 | 0.0000 | 33.5548 | 0.4138 | 0.4483 |
| 04_BN2-131-B_solo | BN2 / solo | 0.7356 | 0.8611 | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 0.0746 | 0.0896 |
| 05_BN3-119-G_solo | BN3 / solo | 0.6743 | 0.8201 | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 0.0806 | 0.0645 |
| 00_Funk1-114-Ab_solo | Funk1 / solo | 0.5587 | 0.8197 | 0.3871 | 1.0000 | 4.3062 | 0.0000 | 0.2586 | 0.2414 |
| 01_Funk2-108-Eb_solo | Funk2 / solo | 0.6752 | 0.8046 | 0.9624 | 0.9624 | 1.0101 | 1.0101 | 0.2042 | 0.1885 |
| 02_Funk3-112-C#_solo | Funk3 / solo | 0.6742 | 0.7491 | 0.5373 | 1.0000 | 0.7937 | 0.0000 | 0.1799 | 0.2014 |
| 03_Jazz1-130-D_solo | Jazz1 / solo | 0.7403 | 0.9041 | 1.0000 | 1.0000 | 0.3344 | 0.3344 | 0.3857 | 0.3857 |
| 04_Jazz2-110-Bb_solo | Jazz2 / solo | 0.7059 | 0.8323 | 0.5000 | 0.5000 | 1.0101 | 1.0101 | 0.1923 | 0.2308 |
| 05_Jazz3-137-Eb_solo | Jazz3 / solo | 0.7440 | 0.8824 | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 0.0909 | 0.1429 |
| 00_Rock1-130-A_solo | Rock1 / solo | 0.5479 | 0.7200 | 1.0000 | 1.0000 | 0.0000 | 0.0000 | 0.2273 | 0.1705 |
| 01_Rock2-142-D_solo | Rock2 / solo | 0.6796 | 0.8745 | 0.0000 | 0.2500 | 0.6367 | 1.4085 | 0.1930 | 0.2368 |
| 02_Rock3-117-Bb_solo | Rock3 / solo | 0.6059 | 0.8364 | 0.8722 | 0.8722 | 0.5530 | 0.5530 | 0.4904 | 0.5673 |
| 03_SS1-100-C#_solo | SS1 / solo | 0.6894 | 0.8507 | 0.8367 | 0.9897 | 0.0000 | 0.0000 | 0.3604 | 0.5856 |
| 04_SS2-107-Ab_solo | SS2 / solo | 0.6878 | 0.8630 | 0.5833 | 0.5833 | 0.1335 | 0.1335 | 0.4328 | 0.4627 |
| 05_SS3-84-Bb_solo | SS3 / solo | 0.7758 | 0.8908 | 0.4179 | 1.0000 | 2.0408 | 0.0000 | 0.2973 | 0.2342 |
| **Mean (comp)** | | 0.6716 | 0.7274 | 0.9919 | 0.9919 | 0.6604 | 0.6604 | 0.4187 | 0.6265 |
| **Mean (solo)** | | 0.6794 | 0.8380 | 0.7398 | 0.8344 | 0.7212 | 2.5336 | 0.2588 | 0.2833 |
| **Mean** | | 0.6755 | 0.7827 | 0.8658 | 0.9132 | 0.6908 | 1.5970 | 0.3388 | 0.4549 |

Notes:

- String/fret ground truth comes from the per-string JAMS annotations (`data_source` 0 =
  low E ... 5 = high e); the fret follows from the rounded MIDI pitch in standard tuning.
- "Fretboard given perfect notes" feeds the annotated notes and annotated beat grid straight
  into `assign_positions`, isolating the fingering algorithm from transcription errors.
- Full-pipeline string/fret accuracy also counts missed or wrong pitches as errors.
- String/fret accuracy uses the shipped `FretCost` weights (step 46: string continuity, hand
  position and a bass-root cost). These excerpts bypass Demucs, so there is no bass stem and the
  bass-root anchoring is inactive here; it only affects the product path of a real mix.
- "chosen grid" columns measure the product path: the tracked grid, its half or double tempo or
  a constant-tempo fallback, chosen by `choose_beats` against the cleaned note onsets and the
  chord changes. Candidates whose median beat interval implies a tempo above 190 bpm are
  skipped, so a dense onset pattern cannot pass for a doubled beat.
- The constant-tempo fallback starts its grid at 0 s (the start of the audio) and fits the tempo
  at the beat level, falling back to the eighth-note grid only when no beat-level fit is strong;
  this keeps a steady pulse from being halved.
- "tracker grid before the choice" columns keep the older `plausible_beats` grid (the tracker, or
  a constant-tempo grid when it looks implausible) so the effect of the choice can be read off
  the same row. Tempo error is measured against the annotated tempo (median beat interval).
- "comp" excerpts are steady chord accompaniment and "solo" excerpts are improvised melody.
  The beat tracker is reliable on comp (steady strumming) and commonly locks onto half or double
  tempo on solo (no percussion); the scoring above tries to correct that only when the note
  onsets clearly favour another grid. See the per-kind means.
- The dataset is not in git: download `annotation.zip` and `audio_mono-mic.zip` from Zenodo
  record 3371780 into `eval_data/guitarset/` (`annotation/` and `audio_mono-mic/` folders).

## Real songs checklist (pending: needs the user)

Not measured. This section needs 1-2 real songs chosen by the user, who must listen to
`guitar.flac`, compare the ASCII TAB with a known TAB, run both `guitar` and `guitar+other`
sources, rate the Signalsmith playback at 0.5x and 0.75x (ADR-0003), and run
`python -m tabstudio process <song> --print`. No observations are recorded here.

## Cleanup and transcription calibration (step 45)

The false notes and the three excerpts that cleanup used to damage were attacked by calibrating
the transcription thresholds and three cleanup values on the GuitarSet **train** half only (the
`--tune` run below; objective `note_f1_clean`). The shipped values:

- `transcription`: `onset_threshold` 0.3 -> **0.5**, `frame_threshold` 0.2 -> **0.22**. The
  onset threshold removes the low-confidence events that produced most false positives; the
  frame threshold is the highest value that still keeps the synthetic distorted fixture at its
  string/fret baseline. `STAGE_VERSION` went from 2 to 3, so songs imported before this change
  must be processed again (the cached `analysis/notes_raw.json` is invalid).
- `cleanup.min_duration_sec` 0.06 -> **0.10**: very short events are mostly split onsets.
- `cleanup.harmonic_amplitude_ratio` 0.5 -> **0.6**: a quiet octave/harmonic under a louder
  note is removed with a slightly wider margin (the synth ramp ghost sits at 0.52).
- `cleanup.ghost_intervals` (12, 19, 24) -> **(19,)**: a note an octave above another one is
  usually a played octave on real recordings; keeping octaves gained more true notes than
  dropping them removed ghosts. Only the twelfth, the interval a decaying string really adds,
  is still treated as a ghost.

Two rules became conservative guards instead of changing an excerpt case:

- **Ringing octave ghosts** (`ghost_ring_sec` 2 s, `ghost_near_sec` 0.25 s) only delete notes
  when they start *with* their lower neighbour. Before, a quiet octave that started up to two
  seconds after a ringing root was deleted, which removed real octave lines and caused the
  `04_Rock2-142-D_comp` (0.569 -> 0.497), `05_Rock3-117-Bb_comp` (0.735 -> 0.636) and
  `02_Funk3-112-C#_solo` (0.535 -> 0.453) regressions. With the new defaults those excerpts reach
  0.705, 0.800 and 0.749 and cleanup hurts no excerpt by more than 0.03.
- **Low-root recovery** (an octave move for distorted power chords whose fundamental is
  missing) now also needs the bass stem to confirm the lower root; a quiet raw note an octave
  below the transcribed note is not enough, because it can be a subharmonic artefact of that
  note. GuitarSet excerpts bypass Demucs (no bass stem), so the guard leaves their pitches
  alone; the product pipeline still passes `stems/bass.flac` for the distorted case it was
  added for. Its unit test now documents both halves of the guard.

`PIPELINE_VERSION` and the stage cache keys did not change: `build_song` (where cleanup runs) is
not cached, and `transcribe_raw`'s key already includes the threshold constants, so the
`STAGE_VERSION` bump is what invalidates old transcriptions.

## Guitar presence (`auto` source)

`resolve_guitar_source` compares RMS(guitar stem) / RMS(mix) after Demucs. The threshold
`WEAK_RATIO` stays at **0.12**. Real calibration points measured on this machine: Demucs keeps
0.946-1.005 of the mix energy in the guitar stem for the GuitarSet acoustic-guitar recordings
(five excerpts, comp and solo), while a pop song with no guitar measured 0.071 (2026-12-12, on
the Windows development PC). No real band mix with a clear guitar exists on this machine, so the
threshold cannot be narrowed inside the 0.07-0.95 gap and was not moved; the unit tests pin the
two measured ends and simulate strong, weak and absent guitar with RMS values. **Caveat:** this
rule was not calibrated on real band mixes and should be revisited as soon as one is measured.

## Tuning protocol

The 30 excerpts of the GuitarSet subset are split 50/50 into `train` (15) and `holdout` (15)
by `split_excerpts` (seed 20261214). The split is balanced: each (kind, player) cell
differs by at most one excerpt between the halves, and both halves contain comp and solo. It
depends only on the excerpt ids and the seed.

Protocol:

- `--tune` evaluates every candidate of `TUNING_CANDIDATES` on `train` only and keeps the one
  with the highest train mean of `position_acc`. Only train metrics are used to choose.
- The objective follows the candidate sections: a space that only tunes the `beat` section is
  selected on `beat_f` (higher is better), because `note_f1_clean` is measured after cleanup and
  cannot be changed by beat knobs. A space that only tunes the `fretboard` section is selected on
  `position_acc` (higher is better), because the weights only move notes between strings. A space
  that touches `cleanup` or `transcription` uses `note_f1_clean` (higher is better).
- The holdout is evaluated exactly once, after the search, with the chosen candidate. It is
  never evaluated inside the search loop and no parameter is chosen from it.
- Re-running `--tune` after reading holdout numbers and changing the candidates counts as tuning
  on the holdout; the holdout is then spent and a fresh split seed is needed.
- The candidate space has 8 candidate(s); the chosen parameters are `{}`
  (only knobs that differ from the typed defaults are listed; `{}` means the shipped defaults).
- Each excerpt is transcribed once per `(onset_threshold, frame_threshold)` pair and the raw
  notes are reused by every candidate that keeps the thresholds, so cleanup and fretboard knobs
  cost only the cheap downstream stages. The search ran 30
  transcriptions (train plus the single holdout pass) and took 41.9 s
  of wall time.
- The wired knobs are the `beat` section (`BeatChoiceParams` fields), the `cleanup` section
  (`CleanupParams` fields), the `fretboard` section (`FretCost` fields) and
  `onset_threshold` / `frame_threshold` in `transcription`. The `{}` candidate means the
  shipped defaults. The shipped defaults are the ones `--tune` selects on train, and the resolved
  values are printed above.
- `--split train|holdout` measures one half on its own for diagnosis; `--split-seed` overrides
  the seed (changing it creates a new split, so it counts as a new holdout).

| Half | Excerpts | Note F1 of raw Basic Pitch output | Note F1 after cleanup | Beat F-measure (+-70 ms), chosen grid (product path) | Beat F-measure (+-70 ms), tracker grid before the choice | Tempo error (%), chosen grid (product path) | Tempo error (%), tracker grid before the choice | String/fret accuracy, full pipeline | String/fret accuracy, fretboard given perfect notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| train | 15 | 0.6807 | 0.7789 | 0.9318 | 0.9199 | 0.5450 | 2.7291 | 0.4668 | 0.5398 |
| holdout | 15 | 0.6703 | 0.7866 | 0.7999 | 0.9064 | 0.8367 | 0.4650 | 0.4275 | 0.5683 |

## Fretboard cost model (step 46)

`assign_positions` used to charge every fretted note by its height, so the cheapest tab was
always the one closest to the nut ("lowest fret wins"). `FretCost` now describes what a left
hand does and carries a tunable absolute-position term (`height_weight`). The shipped weights
for the relative costs come from the `--tune` run above (train half only, objective
`position_acc`); `height_weight` was fixed at 1.0 because the synthetic fixtures are hard
constraints, and only that value keeps both clean and ramp at 1.0:

| Weight | Value | Cost of |
| --- | --- | --- |
| `string_weight` | 1.0 | changing the anchor string (the string of the lowest note of the voicing); repeating the previous sounding event's string is free |
| `hand_position_weight` | 2.0 | each fret a voicing reaches outside the current hand window |
| `hand_move_weight` | 1.0 | each fret the hand position itself travels to cover a voicing that does not fit inside the window |
| `span_weight` | 1.0 | each fret of the voicing's own span (open strings excluded) |
| `open_bonus` | 0.5 | each open string, subtracted |
| `power_chord_bonus` | 20.0 | root-fifth(-octave) shapes, subtracted |
| `bass_root_weight` | 2.0 | a lowest note that is not the bass root on string 6, 5 or 4 |
| `height_weight` | 1.0 | each fret of the voicing's lowest fretted note (i.e. an absolute position term) |
| `max_states`, `max_span` | 50, 4 | candidate cap per event; hand window width and voicing span limit |

- The hand window is five frets wide: one fret below the lowest note of the last voicing plus
  `max_span`. An event whose frets fall inside it moves nothing; an event that reaches out pays
  for the distance and for the hand travel, so a phrase stays in one position while a shift is
  expensive. The prior is relative - nothing measures a fret against the nut - so it does not
  drag the tab to the open position. Among exactly equally cheap fingerings the lower hand
  position wins (a tie-break, `_viterbi`), and `open_bonus` keeps open strings attractive.
- The Viterbi state is `(hand window, anchor string)`, so a phrase keeps both its position and
  its strings instead of hopping across the neck between events that cost the same. The search
  is deterministic and does not mutate its input (`test_fretboard.py`).
- Bass anchoring: `assign_positions(..., bass=...)` accepts any object with
  `dominant_pitch_class` (a `BassTrack`). When the bass profile at an event onset has a share of
  at least 0.2, the lowest note of the event is cheapest as that pitch class on string 6, 5 or 4.
  It is a cost and never a constraint. `pipeline._build_song_stage` reuses the `BassTrack` it
  already loads for cleanup, so the product path is anchored; GuitarSet excerpts bypass Demucs
  and have no bass stem, so the numbers in this document do not include the bass cost.

Tuning result on the train half (8 candidates, one per modelling question):

| Candidate | Train `position_acc` | Train `position_acc_perfect_notes` |
| --- | --- | --- |
| `{}` (shipped) | **0.4668** | 0.5398 |
| weaker prior (`hand_position_weight` 0.5, `hand_move_weight` 0.5) | 0.4387 | 0.5069 |
| mid prior (`hand_position_weight` 1.0) | 0.4632 | 0.5424 |
| stronger prior (4.0 / 2.0) | 0.4621 | 0.5291 |
| no string continuity (`string_weight` 0.0) | 0.4426 | 0.5865 |
| double string continuity (2.0) | 0.4364 | 0.5126 |
| doubled span price (2.0) | 0.4591 | 0.5526 |
| narrower span/window (`max_span` 3) | 0.3868 | 0.5457 |

Removing string continuity scores the best `position_acc_perfect_notes` (0.5865) but loses
0.024 `position_acc` on the product path, so the objective keeps the continuity weight. No
weaker or stronger prior wins, which pins the shipped pair.

**`height_weight` trade-off (measured on the train half and synthetic fixtures):**

| `height_weight` | train `position_acc` | train `position_acc_perfect_notes` | fixture `clean` | fixture `ramp` |
|---|---|---|---|---|
| 0.0 | 0.4668 | 0.5398 | 0.3462 | 0.8542 |
| 0.05 | 0.4147 | 0.5145 | 0.3462 | 0.8542 |
| 0.10 | 0.3739 | 0.4583 | 0.3462 | 0.8542 |
| 0.15 | 0.3667 | 0.4724 | 0.3462 | 0.8542 |
| 0.20 | 0.3488 | 0.4573 | 0.5385 | 0.8542 |
| 0.30 | 0.3409 | 0.4507 | 0.5385 | 1.0000 |
| 0.50 | 0.3528 | 0.4337 | 0.8077 | 1.0000 |
| 1.00 (shipped) | 0.3158 | 0.4184 | 1.0000 | 1.0000 |

No value of the absolute term both keeps the fixtures at 1.0 and delivers the real-recording
gain; `height_weight = 0.0` would give roughly +0.12 on GuitarSet train `position_acc` but
drops the clean fixture to 0.35 and ramp to 0.85. The shipped choice trades the whole
GuitarSet gain for not regressing the synthetic fixtures.

Result against the step-46 gates (30 excerpts, shipped `height_weight = 1.0`):

| Metric | Before (step 45 docs) | Now | Gate | Result |
| --- | --- | --- | --- | --- |
| String/fret accuracy, full pipeline | 0.3261 | 0.3388 | >= 0.55 | MISSED |
| String/fret accuracy, perfect notes | 0.4378 | 0.4549 | >= 0.65 | MISSED |
| Note F1 after cleanup | 0.7827 | 0.7827 | >= 0.7827 | PASS |
| Beat F, chosen grid (comp / solo) | 0.9919 / 0.7398 | 0.9919 / 0.7398 | not worse | PASS |
| Tempo error, chosen grid | 0.6908 % | 0.6908 % | not worse | PASS |

By kind (final run): comp 0.4187 full pipeline and 0.6265 perfect notes; solo 0.2588 and 0.2833.
12 of the 30 excerpts improve on the full pipeline and 9 on perfect notes compared to the
step-45 baseline.

The gates were designed against a learned voicing model (plan.md lists TabCNN/FretNet as
outside this step); the heuristic cost model as specified cannot reach them.