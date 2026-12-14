"""Tests for tabstudio.transcription: stem mixing, raw note storage and Basic Pitch transcription.

Fast tests replace ``basic_pitch.inference.predict`` with a fake. The slow tests run the
real offline Basic Pitch ONNX model on a short synthetic guitar melody.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

import mir_eval.transcription as mir_transcription
import numpy as np
import pytest
import soundfile as sf
from basic_pitch import inference
from tabstudio.audio_io import read_audio, write_flac
from tabstudio.models import basic_pitch_model_path
from tabstudio.transcription import (
    FRAME_THRESHOLD,
    MIN_NOTE_LENGTH_MS,
    ONSET_THRESHOLD,
    RawNote,
    load_notes_raw,
    load_notes_raw_source,
    transcribe_raw,
)
from tests.support.synth import render

SR = 44100
MIN_LOUD_AMPLITUDE = 0.5
ShortEvents = list[tuple[float, float, int, float, None]]


def _write_stem(path: Path, samples: np.ndarray) -> None:
    """Write a mono signal as a stereo FLAC stem, creating parent folders."""
    path.parent.mkdir(parents=True, exist_ok=True)
    write_flac(path, np.stack([samples, samples], axis=1), SR)


def _make_song(tmp_path: Path, *, guitar: np.ndarray | None = None) -> Path:
    """Create a song folder with a guitar stem and return its path."""
    song = tmp_path / "song"
    rng = np.random.default_rng(0)
    if guitar is None:
        guitar = rng.uniform(-0.2, 0.2, size=SR // 4).astype(np.float32)
    _write_stem(song / "stems" / "guitar.flac", guitar)
    return song


def _install_fake_predict(
    monkeypatch: pytest.MonkeyPatch,
    events: ShortEvents,
    *,
    record: dict[str, Any] | None = None,
    raise_error: Exception | None = None,
) -> None:
    """Replace basic_pitch.inference.predict with a fake returning ``events``."""

    def fake_predict(audio_path: Path, model_or_model_path: Any, **kwargs: Any) -> Any:
        if record is not None:
            record["audio_path"] = Path(audio_path)
            record["args"] = (audio_path, model_or_model_path)
            record["kwargs"] = kwargs
            record["wav_exists"] = Path(audio_path).is_file()
            if Path(audio_path).is_file():
                record["wav_samples"], record["wav_rate"] = sf.read(
                    str(audio_path), dtype="float32", always_2d=False
                )
        if raise_error is not None:
            raise raise_error
        return {}, None, events

    monkeypatch.setattr(inference, "predict", fake_predict)


_OUT_OF_ORDER_EVENTS: ShortEvents = [
    (1.0, 1.5, 64, 0.5, None),
    (0.2, 0.6, 40, 0.9, None),
    (0.2, 0.4, 52, 0.7, None),
]


def test_transcribe_sorts_notes_and_writes_json(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path)
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS)

    notes = transcribe_raw(song, guitar_source="guitar")

    assert notes == [
        RawNote(start=0.2, end=0.6, midi=40, amplitude=0.9),
        RawNote(start=0.2, end=0.4, midi=52, amplitude=0.7),
        RawNote(start=1.0, end=1.5, midi=64, amplitude=0.5),
    ]
    payload = json.loads((song / "analysis" / "notes_raw.json").read_text(encoding="utf-8"))
    assert payload["format_version"] == 1
    assert payload["guitar_source"] == "guitar"
    assert payload["onset_threshold"] == ONSET_THRESHOLD
    assert payload["frame_threshold"] == FRAME_THRESHOLD
    assert payload["min_note_length_ms"] == MIN_NOTE_LENGTH_MS
    assert payload["notes"] == [
        {"start": 0.2, "end": 0.6, "midi": 40, "amplitude": 0.9},
        {"start": 0.2, "end": 0.4, "midi": 52, "amplitude": 0.7},
        {"start": 1.0, "end": 1.5, "midi": 64, "amplitude": 0.5},
    ]
    assert load_notes_raw(song) == notes


def test_predict_receives_thresholds_and_model_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path)
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS, record=record)

    transcribe_raw(song, guitar_source="guitar")

    assert record["args"][1] == basic_pitch_model_path()
    assert record["kwargs"]["onset_threshold"] == ONSET_THRESHOLD
    assert record["kwargs"]["frame_threshold"] == FRAME_THRESHOLD
    assert record["kwargs"]["minimum_note_length"] == 50.0
    assert record["kwargs"]["melodia_trick"] is True


def test_explicit_thresholds_reach_predict_and_the_notes_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path)
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS, record=record)

    transcribe_raw(song, guitar_source="guitar", onset_threshold=0.4, frame_threshold=0.3)

    assert record["kwargs"]["onset_threshold"] == 0.4
    assert record["kwargs"]["frame_threshold"] == 0.3
    payload = json.loads((song / "analysis" / "notes_raw.json").read_text(encoding="utf-8"))
    assert payload["onset_threshold"] == 0.4
    assert payload["frame_threshold"] == 0.3


@pytest.mark.parametrize(
    ("keyword", "value"),
    [("onset_threshold", 1.5), ("onset_threshold", -0.1), ("frame_threshold", 2.0)],
)
def test_invalid_thresholds_are_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, keyword: str, value: float
) -> None:
    song = _make_song(tmp_path)
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS)

    with pytest.raises(ValueError, match=keyword):
        transcribe_raw(song, guitar_source="guitar", **{keyword: value})
    assert not (song / "analysis" / "notes_raw.json").exists()


def test_temporary_wav_exists_during_predict_and_is_removed_after(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path)
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS, record=record)

    transcribe_raw(song, guitar_source="guitar")

    assert record["wav_exists"] is True
    assert record["audio_path"].parent == song
    # With chunked transcription, the temp file has a chunk index suffix (e.g., .wav.0)
    assert record["audio_path"].suffix in (".wav", ".0")
    assert list(song.rglob("*.wav")) == []
    assert list(song.rglob("*.tmp")) == []


def test_temporary_wav_is_removed_when_predict_raises(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path)
    record: dict[str, Any] = {}
    _install_fake_predict(
        monkeypatch, _OUT_OF_ORDER_EVENTS, record=record, raise_error=RuntimeError("boom")
    )

    with pytest.raises(RuntimeError, match="boom"):
        transcribe_raw(song, guitar_source="guitar")

    assert record["wav_exists"] is True
    assert list(song.rglob("*.wav")) == []
    assert list(song.rglob("*.tmp")) == []
    assert not (song / "analysis" / "notes_raw.json").exists()


def test_guitar_plus_other_transcribes_the_sum(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rng = np.random.default_rng(1)
    guitar = rng.uniform(-0.2, 0.2, size=SR // 4).astype(np.float32)
    other = rng.uniform(-0.3, 0.3, size=SR // 4).astype(np.float32)
    song = _make_song(tmp_path, guitar=guitar)
    _write_stem(song / "analysis" / "other.flac", other)
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS, record=record)

    transcribe_raw(song, guitar_source="guitar+other")

    guitar_read, _ = read_audio(song / "stems" / "guitar.flac")
    other_read, _ = read_audio(song / "analysis" / "other.flac")
    expected = (guitar_read + other_read).mean(axis=1)
    assert record["wav_rate"] == SR
    np.testing.assert_allclose(record["wav_samples"], expected, atol=1e-6)
    assert not np.allclose(record["wav_samples"], guitar_read.mean(axis=1), atol=1e-3)


def test_guitar_alone_ignores_other_stem(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    rng = np.random.default_rng(2)
    song = _make_song(tmp_path)
    _write_stem(song / "analysis" / "other.flac", rng.uniform(-0.9, 0.9, size=SR // 2))
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS, record=record)

    transcribe_raw(song, guitar_source="guitar")

    guitar_read, _ = read_audio(song / "stems" / "guitar.flac")
    np.testing.assert_allclose(record["wav_samples"], guitar_read.mean(axis=1), atol=1e-6)


def test_guitar_plus_other_requires_other_stem(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path)
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS)

    with pytest.raises(FileNotFoundError):
        transcribe_raw(song, guitar_source="guitar+other")


def test_invalid_guitar_source_raises_value_error(tmp_path: Path) -> None:
    song = _make_song(tmp_path)
    with pytest.raises(ValueError, match="guitar_source"):
        transcribe_raw(song, guitar_source="vocals")  # type: ignore[arg-type]


def test_notes_raw_is_written_without_leftover_tmp(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path)
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS)

    transcribe_raw(song, guitar_source="guitar")

    assert (song / "analysis" / "notes_raw.json").is_file()
    assert list((song / "analysis").glob("*.tmp")) == []


def _melody_spec() -> dict[str, Any]:
    """Return a 5-bar monophonic melody in 4/4 at 100 BPM (12 s) without overlaps."""
    bars: list[list[tuple[int, int, int]]] = [
        [(0, 4, 60), (4, 2, 62), (6, 2, 64), (8, 4, 65), (12, 4, 67)],
        [(0, 2, 69), (2, 2, 67), (4, 4, 64), (8, 2, 62), (10, 2, 60), (12, 4, 62)],
        [(0, 4, 64), (4, 4, 67), (8, 2, 69), (10, 2, 71), (12, 4, 72)],
        [(0, 2, 67), (2, 2, 65), (4, 4, 64), (8, 4, 62), (12, 4, 60)],
        [(0, 4, 57), (4, 4, 62), (8, 2, 64), (10, 2, 65), (12, 4, 67)],
    ]
    notes = [
        (bar, pos, dur, midi) for bar, pattern in enumerate(bars) for pos, dur, midi in pattern
    ]
    return {
        "start_bpm": 100.0,
        "end_bpm": 100.0,
        "beats_per_bar": 4,
        "pickup_beats": 0,
        "n_bars": len(bars),
        "notes": notes,
        "distortion": 0.0,
    }


def _midi_to_hz(midi: np.ndarray) -> np.ndarray:
    """Convert MIDI pitches to Hz with A4 = 440 Hz."""
    return 440.0 * 2.0 ** ((midi - 69.0) / 12.0)


def test_guitar_plus_other_scales_down_a_clipping_sum(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    loud = np.full(SR // 4, 0.9, dtype=np.float32)
    song = _make_song(tmp_path, guitar=loud)
    _write_stem(song / "analysis" / "other.flac", loud)
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, [], record=record)

    transcribe_raw(song, guitar_source="guitar+other")

    peak = float(np.max(np.abs(record["wav_samples"])))
    assert 0.99 <= peak <= 1.0


def test_guitar_plus_other_rejects_different_sample_rates(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path)
    low_rate = np.zeros((SR // 8, 2), dtype=np.float32)
    write_flac(song / "analysis" / "other.flac", low_rate, 22050)
    _install_fake_predict(monkeypatch, [])

    with pytest.raises(ValueError, match="sample rates differ"):
        transcribe_raw(song, guitar_source="guitar+other")
    assert not list(song.glob("*.wav"))


def test_melodic_sums_guitar_rest_and_vocals(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path, guitar=np.full(SR // 4, 0.1, dtype=np.float32))
    _write_stem(song / "stems" / "rest.flac", np.full(SR // 4, 0.2, dtype=np.float32))
    _write_stem(song / "stems" / "vocals.flac", np.full(SR // 4, 0.3, dtype=np.float32))
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, [], record=record)

    transcribe_raw(song, guitar_source="melodic")

    assert np.allclose(record["wav_samples"], 0.6, atol=1e-3)
    assert load_notes_raw_source(song) == "melodic"


def test_auto_resolves_and_records_concrete_source(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path, guitar=np.full(SR // 4, 0.01, dtype=np.float32))
    _write_stem(song / "audio" / "mix.flac", np.full(SR // 4, 0.5, dtype=np.float32))
    _write_stem(song / "analysis" / "other.flac", np.full(SR // 4, 0.01, dtype=np.float32))
    _write_stem(song / "stems" / "rest.flac", np.full(SR // 4, 0.1, dtype=np.float32))
    _write_stem(song / "stems" / "vocals.flac", np.full(SR // 4, 0.2, dtype=np.float32))
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, [], record=record)

    transcribe_raw(song, guitar_source="auto")

    assert load_notes_raw_source(song) == "melodic"
    assert np.allclose(record["wav_samples"], 0.31, atol=1e-3)


def test_load_notes_raw_rejects_bad_files(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_notes_raw(tmp_path)
    target = tmp_path / "analysis" / "notes_raw.json"
    target.parent.mkdir()
    target.write_text(json.dumps({"format_version": 2, "notes": []}), encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported"):
        load_notes_raw(tmp_path)
    target.write_text(json.dumps({"format_version": 1, "notes": [{"start": 0}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed"):
        load_notes_raw(tmp_path)


def test_notes_raw_write_is_atomic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    song = _make_song(tmp_path)
    _install_fake_predict(monkeypatch, _OUT_OF_ORDER_EVENTS)
    old = transcribe_raw(song, guitar_source="guitar")
    target = song / "analysis" / "notes_raw.json"
    before = target.read_bytes()
    _install_fake_predict(monkeypatch, [(5.0, 6.0, 60, 0.8, None)])

    def failing_replace(src: Any, dst: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError, match="disk full"):
        transcribe_raw(song, guitar_source="guitar")

    assert target.read_bytes() == before
    assert load_notes_raw(song) == old
    assert not list((song / "analysis").glob("*.tmp"))


@pytest.mark.slow
def test_real_model_transcribes_clean_melody(tmp_path: Path) -> None:
    stems, truth = render(_melody_spec(), SR)
    song = tmp_path / "song"
    _write_stem(song / "stems" / "guitar.flac", stems["guitar"])

    estimated = transcribe_raw(song, guitar_source="guitar")

    assert "tensorflow" not in sys.modules
    ref_notes = truth["notes"]
    ref_intervals = np.array([[n["t_onset"], n["t_offset"]] for n in ref_notes])
    ref_pitches = _midi_to_hz(np.array([n["midi"] for n in ref_notes], dtype=float))
    # Basic Pitch also emits quiet octave "ghost" notes (amplitude 0.2-0.3) on harmonic-rich
    # tones; removing them is cleanup.py's job (Step 12). The raw output must still contain
    # every real note, and F1 is measured after a minimal amplitude floor that stands in
    # for that cleanup.
    assert _f1(ref_notes, estimated, ref_intervals, ref_pitches)[1] >= 0.95
    loud = [n for n in estimated if n.amplitude >= MIN_LOUD_AMPLITUDE]
    f1 = _f1(ref_notes, loud, ref_intervals, ref_pitches)[0]
    assert f1 >= 0.8


def _f1(
    ref_notes: list[dict[str, Any]],
    estimated: list[RawNote],
    ref_intervals: np.ndarray,
    ref_pitches: np.ndarray,
) -> tuple[float, float]:
    """Return (F1, recall) of ``estimated`` against the reference (onset +-50 ms, exact pitch)."""
    est_intervals = np.array([[n.start, n.end] for n in estimated]).reshape(-1, 2)
    est_pitches = _midi_to_hz(np.array([n.midi for n in estimated], dtype=float))
    _, recall, f1, _ = mir_transcription.precision_recall_f1_overlap(
        ref_intervals,
        ref_pitches,
        est_intervals,
        est_pitches,
        onset_tolerance=0.05,
        pitch_tolerance=50.0,
        offset_ratio=None,
    )
    return f1, recall


def test_mix_source_transcribes_the_full_mix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path, guitar=np.full(SR // 4, 0.01, dtype=np.float32))
    _write_stem(song / "audio" / "mix.flac", np.full(SR // 4, 0.4, dtype=np.float32))
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, [], record=record)

    transcribe_raw(song, guitar_source="mix")

    assert np.allclose(record["wav_samples"], 0.4, atol=1e-3)
    assert load_notes_raw_source(song) == "mix"


def test_auto_picks_the_full_mix_when_the_energy_sits_outside_the_guitar_stems(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    song = _make_song(tmp_path, guitar=np.full(SR // 4, 0.01, dtype=np.float32))
    _write_stem(song / "audio" / "mix.flac", np.full(SR // 4, 0.5, dtype=np.float32))
    _write_stem(song / "analysis" / "other.flac", np.full(SR // 4, 0.01, dtype=np.float32))
    _write_stem(song / "stems" / "rest.flac", np.full(SR // 4, 0.001, dtype=np.float32))
    _write_stem(song / "stems" / "vocals.flac", np.full(SR // 4, 0.001, dtype=np.float32))
    record: dict[str, Any] = {}
    _install_fake_predict(monkeypatch, [], record=record)

    transcribe_raw(song, guitar_source="auto")

    assert load_notes_raw_source(song) == "mix"
    assert np.allclose(record["wav_samples"], 0.5, atol=1e-3)


# --- Tests for chunked transcription with progress callback (Step 50) ---


def _install_fake_predict_chunked(
    monkeypatch: pytest.MonkeyPatch,
    events_per_chunk: list[ShortEvents],
    *,
    record: dict[str, Any] | None = None,
) -> None:
    """Replace basic_pitch.inference.predict with a fake that returns different events per call."""
    call_count = {"n": 0}

    def fake_predict(audio_path: Path, model_or_model_path: Any, **kwargs: Any) -> Any:
        idx = call_count["n"]
        call_count["n"] += 1
        events = events_per_chunk[idx] if idx < len(events_per_chunk) else []
        if record is not None:
            record.setdefault("calls", []).append(
                {
                    "audio_path": Path(audio_path),
                    "args": (audio_path, model_or_model_path),
                    "kwargs": kwargs,
                    "events": events,
                }
            )
        return {}, None, events

    monkeypatch.setattr(inference, "predict", fake_predict)


def test_transcribe_raw_chunks_and_reports_progress(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Chunked transcription calls progress with monotone fractions ending at 1.0."""
    # Create a song with ~25 s of audio at 44.1 kHz → 2 chunks with default 20 s / 1 s overlap
    # Chunk 0: ownership [0, 19s), inference window [0, 21s]
    # Chunk 1: ownership [19s, 25s), inference window [18s, 25s]
    song = _make_song(tmp_path, guitar=np.zeros(int(25 * SR), dtype=np.float32))
    # Note at 0.5s absolute → local 0.5s in chunk 0 inference window
    # Note at 20.5s absolute → local 20.5 - 18 = 2.5s in chunk 1 inference window
    events_chunk1: ShortEvents = [(0.5, 1.0, 60, 0.8, None)]
    events_chunk2: ShortEvents = [(2.5, 3.0, 62, 0.7, None)]
    record: dict[str, Any] = {}
    _install_fake_predict_chunked(monkeypatch, [events_chunk1, events_chunk2], record=record)

    fractions: list[float] = []

    def progress_cb(frac: float) -> None:
        fractions.append(frac)

    notes = transcribe_raw(song, guitar_source="guitar", progress=progress_cb)

    # Two chunks → two progress calls, last must be 1.0
    assert fractions == pytest.approx([0.5, 1.0], rel=1e-6)
    # Notes from both chunks, shifted by chunk offset
    assert len(notes) == 2
    assert notes[0].start == pytest.approx(0.5)
    assert notes[1].start == pytest.approx(20.5)
    # Verify predict was called twice
    assert len(record["calls"]) == 2


def test_transcribe_raw_single_chunk_calls_progress_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A file shorter than one chunk still calls progress once with 1.0."""
    song = _make_song(tmp_path, guitar=np.zeros(int(5 * SR), dtype=np.float32))
    events: ShortEvents = [(1.0, 1.5, 60, 0.9, None)]
    record: dict[str, Any] = {}
    _install_fake_predict_chunked(monkeypatch, [events], record=record)

    fractions: list[float] = []

    def progress_cb(frac: float) -> None:
        fractions.append(frac)

    notes = transcribe_raw(song, guitar_source="guitar", progress=progress_cb)

    assert fractions == [1.0]
    assert len(notes) == 1
    assert notes[0].start == pytest.approx(1.0)


def test_transcribe_raw_deduplicates_overlap_notes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A note detected in both chunks' inference windows is kept only once (owning chunk)."""
    # Create a song with ~25 s of audio → 2 chunks with 1 s overlap
    # Chunk 0: ownership [0, 19s), inference window [0, 21s]
    # Chunk 1: ownership [19s, 25s), inference window [18s, 25s]
    # Note at 19.8s absolute → local 19.8s in chunk 0 inference, local 1.8s in chunk 1 inference
    # Ownership: 19.8s >= 19s, so chunk 1 owns this onset
    song = _make_song(tmp_path, guitar=np.zeros(int(25 * SR), dtype=np.float32))
    events_chunk1: ShortEvents = [(19.8, 20.3, 60, 0.8, None)]
    events_chunk2: ShortEvents = [(1.8, 2.3, 60, 0.7, None)]  # Same pitch, same absolute onset
    record: dict[str, Any] = {}
    _install_fake_predict_chunked(monkeypatch, [events_chunk1, events_chunk2], record=record)

    notes = transcribe_raw(song, guitar_source="guitar")

    # Should keep only one copy, from the owning chunk (chunk 1 for 19.8s)
    assert len(notes) == 1
    assert notes[0].start == pytest.approx(19.8)
    assert notes[0].amplitude == pytest.approx(0.7)  # Owning chunk's amplitude


def test_transcribe_raw_deduplicates_same_pitch_class_in_overlap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Notes with same pitch class (midi % 12) in overlap are deduplicated."""
    # Chunk 0: ownership [0, 19s), inference window [0, 21s]
    # Chunk 1: ownership [19s, 25s), inference window [18s, 25s]
    # Overlap region for ownership: 19-20s absolute
    song = _make_song(tmp_path, guitar=np.zeros(int(25 * SR), dtype=np.float32))
    # MIDI 60 (C4) and MIDI 72 (C5) have same pitch class (0)
    # Note at 19.5s absolute → local 19.5s in chunk 0 inference window
    # Note at 19.5s absolute → local 19.5 - 18 = 1.5s in chunk 1 inference window
    events_chunk1: ShortEvents = [(19.5, 20.0, 60, 0.8, None)]
    events_chunk2: ShortEvents = [
        (1.5, 2.0, 72, 0.7, None)
    ]  # Same pitch class, same absolute onset
    record: dict[str, Any] = {}
    _install_fake_predict_chunked(monkeypatch, [events_chunk1, events_chunk2], record=record)

    notes = transcribe_raw(song, guitar_source="guitar")

    # Should keep only one copy, from the owning chunk (chunk 1 for 19.5s)
    assert len(notes) == 1
    assert notes[0].midi == 72  # Owning chunk's MIDI
    assert notes[0].start == pytest.approx(19.5)


def test_transcribe_raw_keeps_distinct_notes_in_overlap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Notes with different onsets in different ownership regions are both kept."""
    # Chunk 0: ownership [0, 19s), inference window [0, 21s]
    # Chunk 1: ownership [19s, 25s), inference window [18s, 25s]
    song = _make_song(tmp_path, guitar=np.zeros(int(25 * SR), dtype=np.float32))
    # Note at 18.5s absolute → local 18.5s in chunk 0 inference, local 0.5s in chunk 1 inference
    #   Ownership: 18.5s < 19s, so chunk 0 owns this
    # Note at 20.5s absolute → local 20.5s in chunk 0 inference, local 2.5s in chunk 1 inference
    #   Ownership: 20.5s >= 19s, so chunk 1 owns this
    # Both chunks' inference windows cover both times, so provide both notes in both chunks
    events_chunk1: ShortEvents = [(18.5, 19.0, 60, 0.8, None), (20.5, 21.0, 62, 0.7, None)]
    events_chunk2: ShortEvents = [(0.5, 1.0, 60, 0.6, None), (2.5, 3.0, 62, 0.9, None)]
    record: dict[str, Any] = {}
    _install_fake_predict_chunked(monkeypatch, [events_chunk1, events_chunk2], record=record)

    notes = transcribe_raw(song, guitar_source="guitar")

    # Both notes should be kept, each from its owning chunk
    assert len(notes) == 2
    midis = {n.midi for n in notes}
    assert midis == {60, 62}
    # Check they have the owning chunk's amplitude
    for note in notes:
        if note.midi == 60:
            assert note.amplitude == pytest.approx(0.8)  # chunk 0's amplitude
            assert note.start == pytest.approx(18.5)
        else:
            assert note.amplitude == pytest.approx(0.9)  # chunk 1's amplitude
            assert note.start == pytest.approx(20.5)


def test_transcribe_raw_notes_sorted_by_start_midi_end(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Output notes are sorted by (start, midi, end) regardless of chunk order."""
    # Chunk 0: ownership [0, 19s), inference window [0, 21s]
    # Chunk 1: ownership [19s, 25s), inference window [18s, 25s]
    song = _make_song(tmp_path, guitar=np.zeros(int(25 * SR), dtype=np.float32))
    # Note at 20.5s absolute (owned by chunk 1) - appears in both inference windows
    # Note at 19.5s absolute (owned by chunk 1) - appears in both inference windows
    events_chunk1: ShortEvents = [(20.5, 21.0, 64, 0.8, None), (19.5, 20.0, 60, 0.7, None)]
    events_chunk2: ShortEvents = [(2.5, 3.0, 64, 0.6, None), (1.5, 2.0, 60, 0.9, None)]
    record: dict[str, Any] = {}
    _install_fake_predict_chunked(monkeypatch, [events_chunk1, events_chunk2], record=record)

    notes = transcribe_raw(song, guitar_source="guitar")

    # Both notes owned by chunk 1
    assert len(notes) == 2
    # Earlier note (19.5) should come first
    assert notes[0].start == pytest.approx(19.5)
    assert notes[0].midi == 60
    assert notes[1].start == pytest.approx(20.5)
    assert notes[1].midi == 64


def test_transcribe_raw_thresholds_and_min_note_length_per_chunk(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Thresholds and minimum_note_length are passed to each chunk's predict call."""
    # Chunk 0: ownership [0, 19s), inference window [0, 21s]
    # Chunk 1: ownership [19s, 25s), inference window [18s, 25s]
    song = _make_song(tmp_path, guitar=np.zeros(int(25 * SR), dtype=np.float32))
    events_chunk1: ShortEvents = [(0.5, 1.0, 60, 0.8, None)]
    events_chunk2: ShortEvents = [(2.5, 3.0, 62, 0.7, None)]
    record: dict[str, Any] = {}
    _install_fake_predict_chunked(monkeypatch, [events_chunk1, events_chunk2], record=record)

    transcribe_raw(
        song,
        guitar_source="guitar",
        onset_threshold=0.6,
        frame_threshold=0.3,
    )

    # Both calls should receive the custom thresholds
    for call in record["calls"]:
        assert call["kwargs"]["onset_threshold"] == 0.6
        assert call["kwargs"]["frame_threshold"] == 0.3
        assert call["kwargs"]["minimum_note_length"] == MIN_NOTE_LENGTH_MS
        assert call["kwargs"]["melodia_trick"] is True
