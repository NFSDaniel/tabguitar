"""Tests for the GuitarSet evaluation support (annotation parsing, selection, rendering)."""

from __future__ import annotations

import json
import random
from dataclasses import asdict
from pathlib import Path

import pytest
from tabstudio.beats import BeatChoiceParams, RawBeats
from tabstudio.cleanup import CleanupParams, NoteGroup
from tabstudio.fretboard import FretCost
from tabstudio.transcription import FRAME_THRESHOLD, ONSET_THRESHOLD, RawNote
from tests.support import guitarset
from tests.support.guitarset import (
    BEAT_SECTION,
    CLEANUP_SECTION,
    FRETBOARD_SECTION,
    TRANSCRIPTION_SECTION,
    TUNING_HEADING,
    ExcerptSource,
    GuitarSetExcerpt,
    GuitarSetNote,
    ResolvedParams,
    aggregate,
    evaluate_all,
    excerpt_parts,
    parse_annotation,
    render_section,
    render_tuning_section,
    replace_doc_section,
    select_subset,
    split_excerpts,
    tempo_error_pct,
    truth_groups,
    tune_on_train,
    validate_params,
)

_STYLES = [
    "BN1",
    "BN2",
    "BN3",
    "Funk1",
    "Funk2",
    "Funk3",
    "Jazz1",
    "Jazz2",
    "Jazz3",
    "Rock1",
    "Rock2",
    "Rock3",
    "SS1",
    "SS2",
    "SS3",
]
_KINDS = ("comp", "solo")


def _annotation(
    namespace: str,
    data: list[dict[str, object]],
    *,
    source: int | None = None,
) -> dict[str, object]:
    """Build one JAMS annotation entry."""
    entry: dict[str, object] = {
        "namespace": namespace,
        "data": data,
        "annotation_metadata": ({} if source is None else {"data_source": str(source)}),
    }
    return entry


def _write_jams(path: Path) -> None:
    """Write a small JAMS file with one note per string, two beats and a tempo."""
    annotations = [
        _annotation(
            "note_midi",
            [
                {"time": 0.5, "duration": 0.4, "value": 40.0, "confidence": None},
                {"time": 1.0, "duration": 0.4, "value": 43.02, "confidence": None},
            ],
            source=0,
        ),
        _annotation("note_midi", [{"time": 0.5, "duration": 0.4, "value": 45.0}], source=1),
        _annotation("note_midi", [{"time": 0.5, "duration": 0.4, "value": 50.0}], source=2),
        _annotation("note_midi", [{"time": 0.5, "duration": 0.4, "value": 55.0}], source=3),
        _annotation("note_midi", [{"time": 0.5, "duration": 0.4, "value": 59.0}], source=4),
        _annotation("note_midi", [{"time": 0.5, "duration": 0.4, "value": 64.0}], source=5),
        _annotation(
            "note_midi",
            [{"time": 2.0, "duration": 0.4, "value": 25.0}],  # below the low E: skipped
            source=0,
        ),
        _annotation(
            "beat_position",
            [
                {"time": 0.0, "value": {"position": 1, "num_beats": 4}},
                {"time": 0.465, "value": {"position": 2, "num_beats": 4}},
                {"time": 0.93, "value": {"position": 1, "num_beats": 4}},
            ],
        ),
        _annotation("tempo", [{"time": 0.0, "duration": 2.0, "value": 129.0}]),
    ]
    payload = {
        "annotations": annotations,
        "file_metadata": {"title": path.stem, "duration": 2.0},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_parse_annotation_maps_strings_and_frets(tmp_path: Path) -> None:
    path = tmp_path / "00_Rock1-90-C_comp.jams"
    _write_jams(path)
    excerpt = parse_annotation(path)
    assert excerpt.name == "00_Rock1-90-C_comp"
    assert excerpt.duration_sec == 2.0
    assert excerpt.tempo_bpm == 129.0
    assert excerpt.skipped_notes == 1
    open_notes = [(n.string, n.fret, n.midi) for n in excerpt.notes if n.t == 0.5]
    assert open_notes == [
        (6, 0, 40),
        (5, 0, 45),
        (4, 0, 50),
        (3, 0, 55),
        (2, 0, 59),
        (1, 0, 64),
    ]
    assert [(n.string, n.fret) for n in excerpt.notes if n.t == 1.0] == [(6, 3)]
    assert excerpt.beats == (0.0, 0.465, 0.93)
    assert excerpt.downbeats == (0.0, 0.93)


def test_parse_annotation_skips_unplayable_pitch(tmp_path: Path) -> None:
    path = tmp_path / "one.jams"
    _write_jams(path)
    excerpt = parse_annotation(path)
    assert all(0 <= note.fret <= 24 for note in excerpt.notes)
    assert len(excerpt.notes) == 7


def _all_names() -> list[str]:
    names = [
        f"{player:02d}_{style}-100-C_{kind}"
        for player in range(6)
        for style in _STYLES
        for kind in _KINDS
    ]
    names += [
        f"{player:02d}_{style}-120-D_{kind}"
        for player in range(6)
        for style in _STYLES
        for kind in _KINDS
    ]
    return names


def test_select_subset_covers_every_style_and_kind_once() -> None:
    chosen = select_subset(_all_names(), limit=30)
    assert len(chosen) == 30
    pairs = {excerpt_parts(name)[1:] for name in chosen}
    assert len(pairs) == 30
    players = [excerpt_parts(name)[0] for name in chosen]
    assert sorted(players) == sorted(["00", "01", "02", "03", "04", "05"] * 5)
    for kind in _KINDS:
        kind_players = {excerpt_parts(name)[0] for name in chosen if excerpt_parts(name)[2] == kind}
        assert kind_players == {"00", "01", "02", "03", "04", "05"}


def test_select_subset_ignores_input_order() -> None:
    names = _all_names()
    assert select_subset(names) == select_subset(list(reversed(names)))


def test_select_subset_honours_limit() -> None:
    assert len(select_subset(_all_names(), limit=3)) == 3


def test_excerpt_parts_splits_player_style_kind() -> None:
    assert excerpt_parts("03_SS2-68-Eb_solo") == ("03", "SS2", "solo")


def test_tempo_error_pct_compares_median_interval() -> None:
    assert tempo_error_pct(120.0, (0.0, 0.5, 1.0, 1.5)) == pytest.approx(0.0)
    assert tempo_error_pct(120.0, (0.0, 1.0, 2.0)) == pytest.approx(50.0)
    assert tempo_error_pct(120.0, ()) == 100.0
    assert tempo_error_pct(0.0, (0.0, 0.5)) == 100.0


def test_truth_groups_merges_strummed_chord_notes() -> None:
    notes = (
        GuitarSetNote(0.0, 0.3, 40, 6, 0),
        GuitarSetNote(0.02, 0.3, 45, 5, 0),
        GuitarSetNote(0.03, 0.3, 50, 4, 0),
        GuitarSetNote(0.5, 0.3, 43, 6, 3),
    )
    groups = truth_groups(notes)
    assert len(groups) == 2
    assert [note.midi for note in groups[0].notes] == [40, 45, 50]
    assert groups[0].t == 0.0
    assert [note.midi for note in groups[1].notes] == [43]


def _excerpt(name: str = "00_Rock1-90-C_comp") -> GuitarSetExcerpt:
    return GuitarSetExcerpt(
        name=name,
        notes=(GuitarSetNote(0.0, 0.5, 40, 6, 0),),
        beats=(0.0, 0.465, 0.93),
        downbeats=(0.0,),
        tempo_bpm=129.0,
        duration_sec=2.0,
        skipped_notes=0,
    )


def test_aggregate_skips_string_diagnostics() -> None:
    results = {
        "00_Rock1-90-C_comp": {"beat_f": 0.5, "beat_choice": "tracker"},
        "01_Rock1-90-C_solo": {"beat_f": 1.0, "beat_choice": "constant"},
    }

    assert aggregate(results) == {"beat_f": 0.75}


def test_render_section_lists_excerpts_and_mean() -> None:
    metrics = {
        "note_f1_raw": 0.5,
        "note_f1_clean": 0.6,
        "beat_f": 0.9,
        "beat_f_tracker": 0.8,
        "tempo_error_pct": 1.5,
        "tempo_error_pct_tracker": 3.0,
        "position_acc": 0.4,
        "position_acc_perfect_notes": 0.8,
    }
    section = render_section(
        {
            "00_Rock1-90-C_comp": metrics,
            "01_Rock1-90-C_solo": metrics,
        }
    )
    assert section.startswith("## GuitarSet subset")
    assert "00_Rock1-90-C_comp" in section
    assert "Rock1 / comp" in section
    assert "| **Mean (comp)** |" in section
    assert "| **Mean (solo)** |" in section
    assert "| **Mean** |" in section


def test_replace_doc_section_keeps_later_sections() -> None:
    document = "## Synthetic\n\nold\n\n## GuitarSet subset\n\nold text\n\n## Real songs\n\nkeep\n"
    section = "## GuitarSet subset\n\nnew text\n\n"
    updated = replace_doc_section(document, section)
    assert "old text" not in updated
    assert "new text" in updated
    assert "## Real songs" in updated
    assert "## Synthetic" in updated


def test_replace_doc_section_appends_missing_heading() -> None:
    updated = replace_doc_section(
        "## Real songs\n\nkeep\n", "## Tuning protocol\n\nnew\n\n", heading=TUNING_HEADING
    )
    assert updated.startswith("## Real songs")
    assert updated.endswith("## Tuning protocol\n\nnew\n\n")


def _split_names() -> list[str]:
    return select_subset(_all_names(), limit=30)


def test_split_is_identical_across_runs_and_input_order() -> None:
    names = _split_names()
    first = split_excerpts(names)
    assert split_excerpts(names) == first
    assert split_excerpts(list(reversed(names))) == first
    shuffled = list(names)
    random.Random(7).shuffle(shuffled)
    assert split_excerpts(shuffled) == first


def test_split_depends_on_seed() -> None:
    names = _split_names()
    assert split_excerpts(names, seed=1) != split_excerpts(names, seed=2)


def test_split_halves_are_disjoint_and_cover_all_excerpts() -> None:
    names = _split_names()
    halves = split_excerpts(names)
    assert set(halves["train"]).isdisjoint(halves["holdout"])
    assert sorted(halves["train"] + halves["holdout"]) == sorted(names)
    assert len(halves["train"]) == len(halves["holdout"]) == 15


def test_split_halves_contain_comp_and_solo() -> None:
    halves = split_excerpts(_split_names())
    for half in halves.values():
        assert {excerpt_parts(name)[2] for name in half} == set(_KINDS)


def test_split_balances_every_kind_and_player_cell() -> None:
    halves = split_excerpts(_split_names())
    for kind in _KINDS:
        for player in range(6):
            cell = f"{player:02d}"
            counts = [
                sum(1 for name in half if excerpt_parts(name)[::2] == (cell, kind))
                for half in halves.values()
            ]
            assert abs(counts[0] - counts[1]) <= 1


def test_tune_on_train_never_touches_holdout_inside_the_loop() -> None:
    candidates = [{"gain": 1.0}, {"gain": 2.0}, {"gain": 3.0}]
    train_calls: list[dict[str, float]] = []
    holdout_calls: list[dict[str, float]] = []

    def evaluate_train(params: dict[str, float]) -> dict[str, dict[str, float]]:
        train_calls.append(params)
        return {"00_Rock1-90-C_comp": {"note_f1_clean": params["gain"] / 10}}

    def evaluate_holdout(params: dict[str, float]) -> dict[str, dict[str, float]]:
        if len(train_calls) != len(candidates):
            raise AssertionError("holdout touched before the search finished")
        holdout_calls.append(params)
        return {"01_Rock1-90-C_comp": {"note_f1_clean": 0.5}}

    report = tune_on_train(candidates, evaluate_train, evaluate_holdout)
    assert train_calls == candidates
    assert holdout_calls == [{"gain": 3.0}]
    assert report["params"] == {"gain": 3.0}
    assert report["train"]["mean"]["note_f1_clean"] == pytest.approx(0.3)
    assert report["holdout"]["mean"] == {"note_f1_clean": 0.5}


def test_tune_on_train_rejects_empty_candidates() -> None:
    with pytest.raises(ValueError):
        tune_on_train([], lambda _: {}, lambda _: {})


def test_validate_params_accepts_the_defaults() -> None:
    resolved = validate_params({})

    assert resolved == ResolvedParams(
        beat=BeatChoiceParams(),
        cleanup=CleanupParams(),
        fretboard=FretCost(),
        onset_threshold=ONSET_THRESHOLD,
        frame_threshold=FRAME_THRESHOLD,
    )


def test_validate_params_resolves_beat_knobs() -> None:
    resolved = validate_params({"beat": {"margin": 0.05, "tempo_candidates": [0.5, 2.0]}})

    assert resolved.beat == BeatChoiceParams(margin=0.05, tempo_candidates=(0.5, 2.0))


def test_validate_params_resolves_cleanup_knobs_as_tuples() -> None:
    resolved = validate_params({"cleanup": {"min_duration_sec": 0.10, "ghost_intervals": [12, 19]}})

    assert resolved.cleanup.min_duration_sec == pytest.approx(0.10)
    assert resolved.cleanup.ghost_intervals == (12, 19)
    assert resolved.cleanup.min_amplitude == CleanupParams().min_amplitude


def test_validate_params_resolves_transcription_knobs() -> None:
    resolved = validate_params({"transcription": {"onset_threshold": 0.4, "frame_threshold": 0.3}})

    assert resolved.onset_threshold == pytest.approx(0.4)
    assert resolved.frame_threshold == pytest.approx(0.3)
    assert resolved.transcription_key() == (0.4, 0.3)


def test_validate_params_resolves_fretboard_knobs() -> None:
    resolved = validate_params({"fretboard": {"string_weight": 0.5, "max_span": 3}})

    assert resolved.fretboard.string_weight == pytest.approx(0.5)
    assert resolved.fretboard.max_span == 3
    assert resolved.fretboard.bass_root_weight == FretCost().bass_root_weight


def test_validate_params_keeps_sections_independent() -> None:
    resolved = validate_params(
        {"cleanup": {"min_amplitude": 0.0}, "transcription": {"onset_threshold": 0.4}}
    )

    assert resolved.cleanup.min_amplitude == pytest.approx(0.0)
    assert resolved.beat == BeatChoiceParams()
    assert resolved.onset_threshold == pytest.approx(0.4)


def test_validate_params_refuses_an_unknown_section() -> None:
    with pytest.raises(ValueError, match="unknown parameter section"):
        validate_params({"fingering": {"max_fret": 19}})


def test_validate_params_refuses_an_unknown_knob() -> None:
    with pytest.raises(ValueError, match="unknown beat parameter"):
        validate_params({"beat": {"gain": 2.0}})
    with pytest.raises(ValueError, match="unknown cleanup parameter"):
        validate_params({"cleanup": {"gain": 2.0}})
    with pytest.raises(ValueError, match="unknown fretboard parameter"):
        validate_params({"fretboard": {"unknown_fretboard_knob": 1.0}})
    with pytest.raises(ValueError, match="unknown transcription parameter"):
        validate_params({"transcription": {"gain": 2.0}})


def test_tune_on_train_refuses_an_unknown_candidate_before_reporting() -> None:
    def evaluate(params: dict[str, float]) -> dict[str, dict[str, float]]:
        validate_params(params)
        return {"00_Rock1-90-C_comp": {"note_f1_clean": 0.5}}

    with pytest.raises(ValueError, match="unknown parameter"):
        tune_on_train([{"gain": 2.0}], evaluate, evaluate)


def test_evaluate_all_reuses_the_transcription_across_cleanup_candidates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepared: list[tuple[str, float, float]] = []
    evaluated: list[object] = []

    def fake_prepare(
        excerpt: GuitarSetExcerpt,
        audio_path: Path,
        work_dir: Path,
        *,
        onset_threshold: float,
        frame_threshold: float,
    ) -> ExcerptSource:
        prepared.append((excerpt.name, onset_threshold, frame_threshold))
        return ExcerptSource(
            excerpt=excerpt,
            song_dir=work_dir / excerpt.name,
            raw=(),
            raw_beats=RawBeats(beats=(), downbeats=()),
            onset_threshold=onset_threshold,
            frame_threshold=frame_threshold,
        )

    def fake_evaluate(source: ExcerptSource, params: object = None) -> dict[str, float]:
        evaluated.append(params)
        return {"note_f1_clean": 0.5}

    monkeypatch.setattr(guitarset, "prepare_excerpt", fake_prepare)
    monkeypatch.setattr(guitarset, "evaluate_prepared", fake_evaluate)
    cache: dict[tuple[str, float, float], ExcerptSource] = {}
    excerpt = _excerpt()

    first = evaluate_all([excerpt], tmp_path, tmp_path, {"cleanup": {"min_amplitude": 0.1}}, cache)
    second = evaluate_all([excerpt], tmp_path, tmp_path, {"cleanup": {"min_amplitude": 0.2}}, cache)

    assert first == second == {"00_Rock1-90-C_comp": {"note_f1_clean": 0.5}}
    assert len(prepared) == 1
    assert len(evaluated) == 2
    assert set(cache) == {(excerpt.name, ONSET_THRESHOLD, FRAME_THRESHOLD)}


def test_evaluate_all_re_transcribes_when_the_thresholds_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepared: list[tuple[float, float]] = []

    def fake_prepare(
        excerpt: GuitarSetExcerpt,
        audio_path: Path,
        work_dir: Path,
        *,
        onset_threshold: float,
        frame_threshold: float,
    ) -> ExcerptSource:
        prepared.append((onset_threshold, frame_threshold))
        return ExcerptSource(
            excerpt=excerpt,
            song_dir=work_dir / excerpt.name,
            raw=(),
            raw_beats=RawBeats(beats=(), downbeats=()),
            onset_threshold=onset_threshold,
            frame_threshold=frame_threshold,
        )

    monkeypatch.setattr(guitarset, "prepare_excerpt", fake_prepare)
    monkeypatch.setattr(guitarset, "evaluate_prepared", lambda source, params=None: {})
    cache: dict[tuple[str, float, float], ExcerptSource] = {}

    evaluate_all([_excerpt()], tmp_path, tmp_path, {}, cache)
    evaluate_all([_excerpt()], tmp_path, tmp_path, {}, cache)
    evaluate_all(
        [_excerpt()], tmp_path, tmp_path, {"transcription": {"onset_threshold": 0.4}}, cache
    )

    assert prepared == [(ONSET_THRESHOLD, FRAME_THRESHOLD), (0.4, FRAME_THRESHOLD)]


def test_evaluate_all_refuses_a_cache_without_a_work_dir(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="cache needs a work_dir"):
        evaluate_all([_excerpt()], tmp_path, cache={})


def test_prepare_excerpt_passes_the_thresholds_to_transcription(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict[str, float]] = []

    def fake_decode(src: Path, dst_flac: Path, max_duration_sec: float = 0.0) -> None:
        dst_flac.parent.mkdir(parents=True, exist_ok=True)
        dst_flac.write_bytes(b"fake audio")

    def fake_transcribe(song: Path, *, guitar_source: str, **kwargs: float) -> list[RawNote]:
        seen.append({"guitar_source": guitar_source, **kwargs})
        return [RawNote(0.0, 0.2, 60, 0.9)]

    monkeypatch.setattr(guitarset, "decode_to_canonical", fake_decode)
    monkeypatch.setattr(guitarset, "transcribe_raw", fake_transcribe)
    monkeypatch.setattr(guitarset, "detect_beats", lambda song: RawBeats((), ()))

    source = guitarset.prepare_excerpt(
        _excerpt(), tmp_path / "mic.wav", tmp_path, onset_threshold=0.4, frame_threshold=0.3
    )

    assert seen == [{"guitar_source": "guitar", "onset_threshold": 0.4, "frame_threshold": 0.3}]
    assert source.onset_threshold == 0.4
    assert source.frame_threshold == 0.3


def test_evaluate_prepared_applies_cleanup_params() -> None:
    source = ExcerptSource(
        excerpt=GuitarSetExcerpt(
            name="00_Rock1-90-C_comp",
            notes=(GuitarSetNote(0.0, 0.3, 60, 5, 1), GuitarSetNote(0.5, 0.3, 62, 5, 3)),
            beats=(0.0, 0.5),
            downbeats=(0.0,),
            tempo_bpm=120.0,
            duration_sec=1.0,
            skipped_notes=0,
        ),
        song_dir=Path("unused"),
        raw=(
            RawNote(0.0, 0.3, 60, 0.9),
            RawNote(0.5, 0.53, 62, 0.9),
        ),
        raw_beats=RawBeats(beats=(0.0, 0.5), downbeats=(0.0,)),
        onset_threshold=ONSET_THRESHOLD,
        frame_threshold=FRAME_THRESHOLD,
    )

    short_kept = guitarset.evaluate_prepared(source, {"cleanup": {"min_duration_sec": 0.02}})
    short_dropped = guitarset.evaluate_prepared(source, {"cleanup": {"min_duration_sec": 0.06}})

    assert short_kept["estimated_notes"] == 2
    assert short_dropped["estimated_notes"] == 1
    assert short_dropped["note_f1_clean"] < short_kept["note_f1_clean"]


def test_evaluate_excerpt_beat_params_change_the_measured_grid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_decode(src: Path, dst_flac: Path, max_duration_sec: float = 0.0) -> None:
        dst_flac.parent.mkdir(parents=True, exist_ok=True)
        dst_flac.write_bytes(b"fake audio")

    groups = [
        NoteGroup(t=0.5 * k, notes=(RawNote(0.5 * k, 0.5 * k + 0.2, 60, 0.9),), chord_name=None)
        for k in range(16)
    ]
    tracker = RawBeats(beats=tuple(float(k) for k in range(9)), downbeats=(0.0, 4.0))
    monkeypatch.setattr(guitarset, "decode_to_canonical", fake_decode)
    monkeypatch.setattr(guitarset, "transcribe_raw", lambda song, guitar_source, **kwargs: [])
    monkeypatch.setattr(guitarset, "clean_notes", lambda raw, tuning, params=None: groups)
    monkeypatch.setattr(guitarset, "detect_beats", lambda song: tracker)
    excerpt = GuitarSetExcerpt(
        name="00_Rock1-90-C_comp",
        notes=(GuitarSetNote(0.0, 0.4, 60, 5, 1),),
        beats=tuple(0.5 * k for k in range(16)),
        downbeats=(0.0, 2.0, 4.0, 6.0),
        tempo_bpm=120.0,
        duration_sec=8.0,
        skipped_notes=0,
    )

    kept = guitarset.evaluate_excerpt(
        excerpt, tmp_path / "mic.wav", tmp_path / "kept", {"beat": {"margin": 0.9}}
    )
    doubling = guitarset.evaluate_excerpt(
        excerpt, tmp_path / "mic.wav", tmp_path / "doubling", {"beat": {"margin": 0.0}}
    )

    assert kept["tempo_error_pct"] == pytest.approx(50.0)
    assert doubling["tempo_error_pct"] == pytest.approx(0.0)
    assert doubling["beat_f"] > kept["beat_f"]
    assert kept["tempo_error_pct_tracker"] == pytest.approx(50.0)
    assert kept["beat_f_tracker"] == doubling["beat_f_tracker"]
    assert kept["beat_choice"] == "tracker"
    assert doubling["beat_choice"] == "x2"


def test_render_tuning_section_lists_both_halves() -> None:
    metrics = {
        "note_f1_raw": 0.5,
        "note_f1_clean": 0.6,
        "beat_f": 0.9,
        "beat_f_tracker": 0.8,
        "tempo_error_pct": 1.5,
        "tempo_error_pct_tracker": 3.0,
        "position_acc": 0.4,
        "position_acc_perfect_notes": 0.8,
    }
    report = {
        "split_seed": 20261214,
        "candidates": 2,
        "objective": "beat_f",
        "params": {"gain": 2.0},
        "train": {"mean": metrics, "excerpts": {"00_Rock1-90-C_comp": metrics}},
        "holdout": {"mean": metrics, "excerpts": {"01_Rock1-90-C_solo": metrics}},
    }
    section = render_tuning_section(report)
    assert section.startswith(TUNING_HEADING)
    assert "seed 20261214" in section
    assert "highest train mean of `beat_f`" in section
    assert "| train | 1 |" in section
    assert "| holdout | 1 |" in section
    assert 'The candidate space has 2 candidate(s); the chosen parameters are `{"gain": 2.0}`' in (
        section
    )
    assert "only knobs that differ from the typed defaults" in section


def _script_module():
    """Import ``scripts/evaluate_guitarset.py`` as a module without running ``main``."""
    import importlib.util

    path = Path(__file__).parents[2] / "scripts" / "evaluate_guitarset.py"
    spec = importlib.util.spec_from_file_location("evaluate_guitarset_script", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_tuning_objective_follows_the_candidate_sections() -> None:
    script = _script_module()

    assert script.tuning_objective([{}]) == "beat_f"
    assert script.tuning_objective([{}, {"beat": {"margin": 0.1}}]) == "beat_f"
    assert script.tuning_objective([{"cleanup": {"min_amplitude": 0.2}}]) == "note_f1_clean"
    assert script.tuning_objective([{"transcription": {"onset_threshold": 0.4}}]) == (
        "note_f1_clean"
    )
    assert script.tuning_objective([{"beat": {"margin": 0.1}, "cleanup": {}}]) == "note_f1_clean"
    assert script.tuning_objective([{}, {"fretboard": {"string_weight": 0.5}}]) == "position_acc"


def test_render_tuning_section_lists_only_changed_knobs() -> None:
    resolved = {
        BEAT_SECTION: asdict(BeatChoiceParams()),
        CLEANUP_SECTION: asdict(CleanupParams()),
        FRETBOARD_SECTION: asdict(FretCost()),
        TRANSCRIPTION_SECTION: {
            "onset_threshold": ONSET_THRESHOLD,
            "frame_threshold": FRAME_THRESHOLD,
        },
    }
    metrics = {
        "note_f1_raw": 0.5,
        "note_f1_clean": 0.6,
        "beat_f": 0.9,
        "beat_f_tracker": 0.8,
        "tempo_error_pct": 1.5,
        "tempo_error_pct_tracker": 3.0,
        "position_acc": 0.4,
        "position_acc_perfect_notes": 0.8,
    }
    report = {
        "split_seed": 20261214,
        "candidates": 1,
        "objective": "note_f1_clean",
        "params": {},
        "resolved": resolved,
        "train": {"mean": metrics, "excerpts": {"00_Rock1-90-C_comp": metrics}},
        "holdout": {"mean": metrics, "excerpts": {"01_Rock1-90-C_solo": metrics}},
    }

    section = render_tuning_section(report)

    assert "the chosen parameters are `{}`" in section
