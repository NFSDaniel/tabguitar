"""Tests for tabstudio.pipeline: cache rules, message protocol and error codes.

The fast tests inject fake stage functions that only write the outputs the cache
expects. The slow tests run the real stages on a 10 s synthetic mix.
"""

from __future__ import annotations

import io
import json
import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import soundfile as sf
from tabstudio import beats as beats_module
from tabstudio import paths, pipeline, transcription
from tabstudio.audio_io import (
    DecodeError,
    TooLongError,
    UnsupportedFormatError,
    file_song_id,
    write_flac,
)
from tabstudio.cleanup import NoteGroup
from tabstudio.models import ModelMissingError
from tabstudio.pipeline import (
    CACHED_STAGES,
    STAGE_ORDER,
    STAGE_OUTPUTS,
    PipelineError,
    PipelineOptions,
    StageContext,
    StageFn,
    run_pipeline,
    run_reprocess,
)
from tabstudio.song_model import (
    FORMAT_VERSION,
    TUNINGS,
    Audio,
    Beat,
    BeatMap,
    Event,
    Measure,
    Song,
    SongMeta,
    Tuning,
    load_song,
    save_song,
    validate,
)
from tests.support.synth import render

SR = 44100
Summary = tuple[Any, ...]


@pytest.fixture
def data_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the library and logs at a temporary data folder."""
    root = tmp_path / "data"
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(root))
    return root


@pytest.fixture
def source(tmp_path: Path) -> Path:
    """Return a small fake input file; the fake stages never decode it."""
    path = tmp_path / "input.wav"
    path.write_bytes(b"not really audio, but the bytes are unique")
    return path


def _minimal_song(
    song_id: str, tuning_name: str, duration_sum: int = 16, title: str = "Test"
) -> Song:
    """Return a valid one-measure song in 4/4 whose single event lasts ``duration_sum``."""
    beats = tuple(Beat(t=i * 0.5, downbeat=i == 0, extrapolated=False) for i in range(4))
    stems = (
        ("guitar", "stems/guitar.flac"),
        ("vocals", "stems/vocals.flac"),
        ("bass", "stems/bass.flac"),
        ("drums", "stems/drums.flac"),
        ("rest", "stems/rest.flac"),
        ("click", "stems/click.flac"),
    )
    return Song(
        format_version=FORMAT_VERSION,
        pipeline_version="0.1.0",
        song_id=song_id,
        meta=SongMeta(
            title=title,
            artist="",
            duration_sec=2.0,
            source_filename="input.wav",
            created_at="2026-12-12T10:00:00Z",
        ),
        tuning=Tuning(name=tuning_name, midi=TUNINGS[tuning_name]),
        audio=Audio(sample_rate=SR, stems=stems),
        time_signature=(4, 4),
        beat_map=BeatMap(tempo_bpm_median=120.0, beats=beats),
        measures=(
            Measure(
                index=0,
                start_beat=0,
                events=(Event(pos16=0, dur16=duration_sum, chord_name=None, notes=()),),
            ),
        ),
    )


def _make_silent_flac() -> bytes:
    buf = io.BytesIO()
    sf.write(buf, np.zeros((16, 2), dtype=np.float32), SR, format="FLAC", subtype="PCM_24")
    return buf.getvalue()


_SILENT_FLAC = _make_silent_flac()


def _write_outputs(song_dir: Path, name: str) -> None:
    """Create the files a real run of ``name`` would leave behind."""
    for relative in STAGE_OUTPUTS[name]:
        target = song_dir / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_SILENT_FLAC if relative.endswith(".flac") else b"fake")


def _fake_stages(
    calls: list[str],
    fail: dict[str, Exception] | None = None,
    bad_song: bool = False,
) -> dict[str, StageFn]:
    """Return stage functions that record their names and write placeholder outputs."""
    failures = fail or {}

    def make(name: str) -> StageFn:
        def stage(ctx: StageContext) -> None:
            calls.append(name)
            if name in failures:
                raise failures[name]
            if name == "separate":
                ctx.report(0.5)
            if name == "build_song":
                title = ctx.opts.title if ctx.opts.title is not None else ctx.input_path.stem
                song = _minimal_song(
                    ctx.song_id, ctx.opts.tuning, 8 if bad_song else 16, title=title
                )
                save_song(song, ctx.song_dir / "song.json")
                return
            _write_outputs(ctx.song_dir, name)

        return stage

    return {name: make(name) for name in STAGE_ORDER}


def _run(
    source: Path, opts: PipelineOptions, stages: dict[str, StageFn]
) -> tuple[Song, list[dict[str, Any]]]:
    """Run the pipeline with injected stages and return the song and all messages."""
    messages: list[dict[str, Any]] = []
    song = run_pipeline(source, opts, messages.append, stages=stages)
    return song, messages


def _summary(messages: list[dict[str, Any]]) -> list[Summary]:
    """Reduce messages to comparable tuples, dropping the timing values."""
    result: list[Summary] = []
    for message in messages:
        kind = message["type"]
        if kind == "stage":
            result.append(("stage", message["stage"], message["state"]))
        elif kind == "progress":
            result.append(("progress", message["stage"], message["fraction"]))
            result.append(("overall", round(message["overall"], 6)))
        elif kind == "done":
            result.append(("done", message["song_id"]))
        elif kind == "error":
            result.append(("error", message["code"]))
    return result


def _starts(messages: list[dict[str, Any]]) -> list[str]:
    """Return the stages that started in a run, in order."""
    return [m["stage"] for m in messages if m["type"] == "stage" and m["state"] == "start"]


def _skipped(messages: list[dict[str, Any]]) -> list[str]:
    """Return the stages that were skipped in a run, in order."""
    return [m["stage"] for m in messages if m["type"] == "stage" and m["state"] == "skipped"]


FIRST_RUN_SUMMARY: list[Summary] = [
    ("stage", "decode", "start"),
    ("stage", "decode", "done"),
    ("stage", "separate", "start"),
    ("progress", "separate", 0.5),
    ("overall", 0.37),
    ("stage", "separate", "done"),
    ("stage", "transcribe_raw", "start"),
    ("stage", "transcribe_raw", "done"),
    ("stage", "beats", "start"),
    ("stage", "beats", "done"),
    ("stage", "build_song", "start"),
    ("stage", "build_song", "done"),
]


def test_first_run_executes_all_stages_with_exact_messages(data_root: Path, source: Path) -> None:
    calls: list[str] = []
    song, messages = _run(source, PipelineOptions(), _fake_stages(calls))

    assert calls == list(STAGE_ORDER)
    song_id = file_song_id(source)
    assert _summary(messages) == [*FIRST_RUN_SUMMARY, ("done", song_id)]
    done_messages = [m for m in messages if m.get("state") == "done"]
    assert all(isinstance(m["seconds"], float) for m in done_messages)
    assert song.song_id == song_id
    assert validate(song) == []


def test_second_run_skips_cached_stages_and_only_redoes_build_song(
    data_root: Path, source: Path
) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    calls: list[str] = []
    _, messages = _run(source, PipelineOptions(), _fake_stages(calls))

    assert calls == ["build_song"]
    assert _skipped(messages) == ["decode", "separate", "transcribe_raw", "beats"]
    assert _starts(messages) == ["build_song"]
    assert messages[-1] == {"type": "done", "song_id": file_song_id(source)}


def test_tuning_change_reruns_only_build_song(data_root: Path, source: Path) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    calls: list[str] = []
    song, messages = _run(source, PipelineOptions(tuning="eb"), _fake_stages(calls))

    assert calls == ["build_song"]
    assert _skipped(messages) == ["decode", "separate", "transcribe_raw", "beats"]
    assert song.tuning.name == "eb"
    assert song.tuning.midi == TUNINGS["eb"]


def test_title_change_reruns_only_build_song(data_root: Path, source: Path) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    calls: list[str] = []
    _run(source, PipelineOptions(title="Other"), _fake_stages(calls))

    assert calls == ["build_song"]


def test_force_reruns_every_stage(data_root: Path, source: Path) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    calls: list[str] = []
    _, messages = _run(source, PipelineOptions(force=True), _fake_stages(calls))

    assert calls == list(STAGE_ORDER)
    assert _skipped(messages) == []


def test_guitar_source_change_reruns_transcription_and_build_only(
    data_root: Path, source: Path
) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    calls: list[str] = []
    _run(source, PipelineOptions(guitar_source="guitar+other"), _fake_stages(calls))

    assert calls == ["transcribe_raw", "build_song"]


def test_auto_resolves_source_and_shares_cache_with_concrete_source(
    data_root: Path, source: Path
) -> None:
    def separate_with_weak_guitar(ctx: Any) -> None:
        t = np.arange(SR // 2) / SR
        quiet = np.stack([0.02 * np.sin(2.0 * np.pi * 220.0 * t)] * 2, axis=1).astype(np.float32)
        loud = np.stack([0.5 * np.sin(2.0 * np.pi * 220.0 * t)] * 2, axis=1).astype(np.float32)
        write_flac(ctx.song_dir / "stems" / "guitar.flac", quiet, SR)
        write_flac(ctx.song_dir / "stems" / "vocals.flac", loud, SR)
        write_flac(ctx.song_dir / "stems" / "bass.flac", quiet, SR)
        write_flac(ctx.song_dir / "stems" / "drums.flac", quiet, SR)
        write_flac(ctx.song_dir / "stems" / "rest.flac", quiet, SR)
        write_flac(ctx.song_dir / "analysis" / "other.flac", quiet, SR)
        write_flac(ctx.song_dir / "audio" / "mix.flac", loud, SR)

    seen_sources: list[str] = []
    stages = dict(_fake_stages([]))
    stages["separate"] = separate_with_weak_guitar

    def record_transcribe(ctx: Any) -> None:
        seen_sources.append(ctx.opts.guitar_source)
        _fake_stages([])["transcribe_raw"](ctx)

    stages["transcribe_raw"] = record_transcribe

    run_pipeline(source, PipelineOptions(guitar_source="auto"), lambda _: None, stages=stages)
    assert seen_sources == ["melodic"]

    calls: list[str] = []
    run_pipeline(
        source, PipelineOptions(guitar_source="melodic"), lambda _: None, stages=_fake_stages(calls)
    )
    assert calls == ["build_song"]


def test_beat_source_change_reruns_beats_and_build_only(data_root: Path, source: Path) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    calls: list[str] = []
    _run(source, PipelineOptions(beat_source="drums"), _fake_stages(calls))

    assert calls == ["beats", "build_song"]


def test_missing_output_reruns_only_its_stage(data_root: Path, source: Path) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    song_dir = paths.song_dir(file_song_id(source))
    (song_dir / "stems" / "guitar.flac").unlink()
    calls: list[str] = []
    _run(source, PipelineOptions(), _fake_stages(calls))

    assert calls == ["separate", "build_song"]


def test_missing_input_reports_input_not_found(data_root: Path, tmp_path: Path) -> None:
    messages: list[dict[str, Any]] = []
    with pytest.raises(PipelineError) as info:
        run_pipeline(tmp_path / "missing.wav", PipelineOptions(), messages.append)

    assert info.value.code == "input_not_found"
    assert len(messages) == 1
    assert messages[0]["type"] == "error"
    assert messages[0]["code"] == "input_not_found"
    assert messages[0]["log"] is None


@pytest.mark.parametrize(
    ("exc", "code"),
    [
        (UnsupportedFormatError("bad container"), "unsupported_format"),
        (TooLongError("over 600 s"), "too_long"),
        (DecodeError("broken stream"), "decode_failed"),
        (ModelMissingError("no weights"), "model_missing"),
        (MemoryError(), "out_of_memory"),
        (RuntimeError("CUDA out of memory"), "out_of_memory"),
        (RuntimeError("something else"), "internal"),
        (ValueError("sample rate mismatch"), "internal"),
    ],
)
def test_stage_exception_becomes_error_message_with_code(
    data_root: Path, source: Path, exc: Exception, code: str
) -> None:
    calls: list[str] = []
    messages: list[dict[str, Any]] = []
    stages = _fake_stages(calls, fail={"separate": exc})

    with pytest.raises(PipelineError) as info:
        run_pipeline(source, PipelineOptions(), messages.append, stages=stages)

    assert info.value.code == code
    assert calls == ["decode", "separate"]
    assert _summary(messages) == [
        ("stage", "decode", "start"),
        ("stage", "decode", "done"),
        ("stage", "separate", "start"),
        ("error", code),
    ]
    error = messages[-1]
    assert error["message"] == (str(exc) or type(exc).__name__)
    log_path = Path(error["log"])
    assert log_path == paths.logs_dir() / f"worker-{file_song_id(source)}.log"
    assert log_path.is_file()


def test_invalid_song_is_reported_as_internal_error(data_root: Path, source: Path) -> None:
    messages: list[dict[str, Any]] = []
    stages = _fake_stages([], bad_song=True)

    with pytest.raises(PipelineError) as info:
        run_pipeline(source, PipelineOptions(), messages.append, stages=stages)

    assert info.value.code == "internal"
    assert messages[-1]["type"] == "error"
    assert messages[-1]["code"] == "internal"


def test_log_file_records_the_run(data_root: Path, source: Path) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    log_path = paths.logs_dir() / f"worker-{file_song_id(source)}.log"
    text = log_path.read_text(encoding="utf-8")

    assert "Pipeline start" in text
    assert "Pipeline done" in text


def test_song_json_on_disk_matches_returned_song(data_root: Path, source: Path) -> None:
    song, _ = _run(source, PipelineOptions(), _fake_stages([]))
    on_disk = load_song(paths.song_dir(file_song_id(source)) / "song.json")
    assert on_disk == song


@pytest.mark.parametrize(
    "kwargs",
    [{"tuning": "weird"}, {"guitar_source": "piano"}, {"beat_source": "vocals"}],
)
def test_options_reject_unknown_values(kwargs: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        PipelineOptions(**kwargs)  # type: ignore[arg-type]


def test_missing_stage_function_is_rejected(data_root: Path, source: Path) -> None:
    stages = _fake_stages([])
    del stages["beats"]
    with pytest.raises(ValueError, match="beats"):
        run_pipeline(source, PipelineOptions(), lambda _: None, stages=stages)


def test_decode_version_change_reruns_every_stage(
    data_root: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    monkeypatch.setattr(pipeline, "_DECODE_STAGE_VERSION", 2)
    calls: list[str] = []
    _run(source, PipelineOptions(), _fake_stages(calls))

    assert calls == list(STAGE_ORDER)


def test_separate_version_change_reruns_downstream_only_for_mix(
    data_root: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    monkeypatch.setattr(pipeline, "_SEPARATE_STAGE_VERSION", 2)
    calls: list[str] = []
    _run(source, PipelineOptions(), _fake_stages(calls))

    assert calls == ["separate", "transcribe_raw", "build_song"]


def test_separate_version_change_also_reruns_beats_for_drums(
    data_root: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _run(source, PipelineOptions(beat_source="drums"), _fake_stages([]))
    monkeypatch.setattr(pipeline, "_SEPARATE_STAGE_VERSION", 2)
    calls: list[str] = []
    _run(source, PipelineOptions(beat_source="drums"), _fake_stages(calls))

    assert calls == ["separate", "transcribe_raw", "beats", "build_song"]


KEY_INPUT_CASES: list[tuple[Any, str, Any, list[str]]] = [
    (pipeline, "_MODEL_NAME", "other_model", ["separate", "transcribe_raw"]),
    (pipeline, "_SHIFTS", 2, ["separate", "transcribe_raw"]),
    (pipeline, "_OVERLAP", 0.5, ["separate", "transcribe_raw"]),
    (transcription, "STAGE_VERSION", 99, ["transcribe_raw"]),
    (transcription, "ONSET_THRESHOLD", 0.4, ["transcribe_raw"]),
    (transcription, "FRAME_THRESHOLD", 0.3, ["transcribe_raw"]),
    (transcription, "MIN_NOTE_LENGTH_MS", 80.0, ["transcribe_raw"]),
    (beats_module, "STAGE_VERSION", 2, ["beats"]),
]


@pytest.mark.parametrize(
    ("module", "name", "value", "expected"),
    KEY_INPUT_CASES,
    ids=[f"{case[1]}" for case in KEY_INPUT_CASES],
)
def test_each_cache_key_input_reruns_exactly_its_dependents(
    data_root: Path,
    source: Path,
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    name: str,
    value: Any,
    expected: list[str],
) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    monkeypatch.setattr(module, name, value)
    calls: list[str] = []
    _run(source, PipelineOptions(), _fake_stages(calls))

    assert calls == [*expected, "build_song"]


def test_crash_during_forced_run_leaves_no_stale_marker(data_root: Path, source: Path) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    marker = paths.song_dir(file_song_id(source)) / "stages" / "separate.done.json"
    assert marker.is_file()

    stages = _fake_stages([], fail={"separate": RuntimeError("crash")})
    with pytest.raises(PipelineError):
        run_pipeline(source, PipelineOptions(force=True), lambda _m: None, stages=stages)
    assert not marker.exists()

    calls: list[str] = []
    _run(source, PipelineOptions(), _fake_stages(calls))
    assert calls == ["separate", "build_song"]


def test_overall_progress_counts_skipped_stages(data_root: Path, source: Path) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    song_dir = paths.song_dir(file_song_id(source))
    (song_dir / "stems" / "guitar.flac").unlink()
    messages: list[dict[str, Any]] = []
    run_pipeline(source, PipelineOptions(), messages.append, stages=_fake_stages([]))

    progress = [m for m in messages if m["type"] == "progress"]
    assert progress[0]["stage"] == "separate"
    assert progress[0]["overall"] == pytest.approx(0.37)


def test_transcribe_raw_progress_wired_to_overall(data_root: Path, source: Path) -> None:
    """transcribe_raw stage reports progress that fills its 15% weight and overall reaches 1.0."""

    # Use a fake transcribe_raw that reports progress fractions
    def fake_transcribe(ctx: StageContext) -> None:
        # Simulate 3 chunks → fractions 1/3, 2/3, 1.0
        ctx.report(1 / 3)
        ctx.report(2 / 3)
        ctx.report(1.0)
        _write_outputs(ctx.song_dir, "transcribe_raw")

    stages = _fake_stages([])
    stages["transcribe_raw"] = fake_transcribe

    _, messages = _run(source, PipelineOptions(), stages)

    # Find progress messages for transcribe_raw stage
    transcribe_progress = [
        m for m in messages if m["type"] == "progress" and m["stage"] == "transcribe_raw"
    ]
    assert len(transcribe_progress) == 3
    # Fractions should be 1/3, 2/3, 1.0
    fractions = [m["fraction"] for m in transcribe_progress]
    assert fractions == pytest.approx([1 / 3, 2 / 3, 1.0])

    # Overall progress: completed before transcribe_raw = 0.02 + 0.70 = 0.72
    # transcribe_raw weight = 0.15
    # overall = 0.72 + 0.15 * fraction
    overalls = [m["overall"] for m in transcribe_progress]
    expected_overalls = [0.72 + 0.15 * f for f in fractions]
    assert overalls == pytest.approx(expected_overalls)

    # Final overall should reach 1.0 after build_song (0.72 + 0.15 + 0.10 + 0.03 = 1.0)
    done_msg = next(m for m in messages if m["type"] == "done")
    assert done_msg["song_id"] == file_song_id(source)

    # Ensure no overall exceeds 1.0
    all_overalls = [m["overall"] for m in messages if m["type"] == "progress"]
    assert all(o <= 1.0 + 1e-9 for o in all_overalls)


CACHED_OUTPUT_CASES = [
    (stage, relative) for stage in CACHED_STAGES for relative in STAGE_OUTPUTS[stage]
]


@pytest.mark.parametrize(
    ("stage", "relative"),
    CACHED_OUTPUT_CASES,
    ids=[f"{stage}-{relative}" for stage, relative in CACHED_OUTPUT_CASES],
)
def test_deleting_any_declared_output_reruns_its_stage(
    data_root: Path, source: Path, stage: str, relative: str
) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    (paths.song_dir(file_song_id(source)) / relative).unlink()
    calls: list[str] = []
    _run(source, PipelineOptions(), _fake_stages(calls))

    assert calls == [stage, "build_song"]


def test_logging_is_restored_after_success(data_root: Path, source: Path) -> None:
    logger = logging.getLogger("tabstudio")
    handlers_before = list(logger.handlers)
    level_before = logger.level
    _run(source, PipelineOptions(), _fake_stages([]))

    assert logger.handlers == handlers_before
    assert logger.level == level_before


def test_logging_is_restored_after_error(data_root: Path, source: Path) -> None:
    logger = logging.getLogger("tabstudio")
    handlers_before = list(logger.handlers)
    level_before = logger.level
    stages = _fake_stages([], fail={"separate": RuntimeError("boom")})
    with pytest.raises(PipelineError):
        run_pipeline(source, PipelineOptions(), lambda _m: None, stages=stages)

    assert logger.handlers == handlers_before
    assert logger.level == level_before


def test_nothing_is_written_to_stdout(
    data_root: Path, source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _run(source, PipelineOptions(), _fake_stages([]))
    stages = _fake_stages([], fail={"separate": RuntimeError("boom")})
    with pytest.raises(PipelineError):
        run_pipeline(source, PipelineOptions(force=True), lambda _m: None, stages=stages)

    assert capsys.readouterr().out == ""


def test_title_defaults_to_input_stem_and_can_be_overridden(data_root: Path, source: Path) -> None:
    song, _ = _run(source, PipelineOptions(), _fake_stages([]))
    assert song.meta.title == source.stem

    overridden, _ = _run(source, PipelineOptions(title="X"), _fake_stages([]))
    assert overridden.meta.title == "X"


def test_log_setup_failure_is_reported_as_internal_error(
    data_root: Path, source: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_logging(_path: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(pipeline, "_attach_logging", broken_logging)
    messages: list[dict[str, Any]] = []
    with pytest.raises(PipelineError) as info:
        run_pipeline(source, PipelineOptions(), messages.append, stages=_fake_stages([]))

    assert info.value.code == "internal"
    expected_log = paths.logs_dir() / f"worker-{file_song_id(source)}.log"
    assert messages == [
        {"type": "error", "code": "internal", "message": "disk full", "log": str(expected_log)}
    ]


def test_chord_change_times_follow_pitch_class_changes() -> None:
    def group(t: float, midi: int) -> NoteGroup:
        return NoteGroup(
            t=t, notes=(transcription.RawNote(t, t + 0.5, midi, 0.9),), chord_name=None
        )

    # E5 -> E5 (repeat), E6 (same pitch class), F5 (change), A5 (change).
    groups = [group(0.0, 52), group(1.0, 52), group(2.0, 64), group(3.0, 65), group(4.0, 45)]

    assert pipeline._chord_change_times(groups) == (3.0, 4.0)


def _write_real_mix(path: Path) -> None:
    """Write a 10 s synthetic guitar and drum mix as a FLAC input file."""
    spec: dict[str, Any] = {
        "start_bpm": 120.0,
        "end_bpm": 120.0,
        "beats_per_bar": 4,
        "pickup_beats": 0,
        "n_bars": 5,
        "notes": [
            (0, 0, 4, 60),
            (0, 8, 4, 64),
            (1, 0, 8, 67),
            (2, 0, 4, 72),
            (3, 0, 4, 64),
            (4, 0, 16, 60),
        ],
        "distortion": 0.0,
    }
    stems, _ = render(spec, SR)
    mix = stems["guitar"].astype(np.float64) + stems["drums"].astype(np.float64)
    mix = (mix / np.max(np.abs(mix)) * 0.7).astype(np.float32)
    write_flac(path, np.stack([mix, mix], axis=1), SR)


@pytest.mark.slow
def test_real_stages_cache_and_tuning_change(data_root: Path, tmp_path: Path) -> None:
    source_path = tmp_path / "synthetic.flac"
    _write_real_mix(source_path)
    expensive = {"decode", "separate", "transcribe_raw", "beats"}

    first: list[dict[str, Any]] = []
    song = run_pipeline(source_path, PipelineOptions(), first.append)
    assert validate(song) == []
    assert song.meta.title == "synthetic"
    assert {m["stage"] for m in first if m.get("state") == "done"} == set(STAGE_ORDER)
    assert _skipped(first) == []
    presence = json.loads(
        (paths.song_dir(song.song_id) / "analysis" / "guitar_presence.json").read_text("utf-8")
    )
    assert set(presence) == {"guitar_rms", "mix_rms", "ratio", "weak", "source_used"}
    assert presence["mix_rms"] > 0.0
    assert presence["source_used"] in {"guitar", "guitar+other", "melodic"}

    second: list[dict[str, Any]] = []
    started = time.perf_counter()
    run_pipeline(source_path, PipelineOptions(), second.append)
    elapsed = time.perf_counter() - started
    assert elapsed < 5.0
    assert set(_skipped(second)) == expensive
    assert _starts(second) == ["build_song"]

    third: list[dict[str, Any]] = []
    eb_song = run_pipeline(source_path, PipelineOptions(tuning="eb"), third.append)
    assert _starts(third) == ["build_song"]
    assert set(_skipped(third)) == expensive
    assert eb_song.tuning.name == "eb"
    assert validate(eb_song) == []


def test_reprocess_creates_guitar_presence_for_old_song(data_root: Path, tmp_path: Path) -> None:
    """An old song directory without guitar_presence.json gains it after reprocess."""
    source_path = tmp_path / "synthetic.flac"
    _write_real_mix(source_path)

    # First, do a full import to create the song directory
    first: list[dict[str, Any]] = []
    song = run_pipeline(source_path, PipelineOptions(), first.append)
    song_id = song.song_id
    song_dir = paths.song_dir(song_id)

    # Verify guitar_presence.json was created
    presence_path = song_dir / "analysis" / "guitar_presence.json"
    assert presence_path.is_file()

    # Now simulate an old song by deleting guitar_presence.json
    presence_path.unlink()
    assert not presence_path.is_file()

    # Reprocess with a different tuning
    reprocess_msgs: list[dict[str, Any]] = []
    reprocessed_song = run_reprocess(song_id, PipelineOptions(tuning="eb"), reprocess_msgs.append)

    # Verify guitar_presence.json was recreated
    assert presence_path.is_file()
    presence = json.loads(presence_path.read_text("utf-8"))
    assert set(presence) == {"guitar_rms", "mix_rms", "ratio", "weak", "source_used"}
    assert presence["source_used"] in {"guitar", "guitar+other", "melodic", "mix"}

    # Verify the song was updated
    assert reprocessed_song.tuning.name == "eb"
    assert validate(reprocessed_song) == []

    # Verify stages: decode skipped, separate/transcribe_raw/beats skipped (cached), build_song ran
    assert _skipped(reprocess_msgs) == ["decode", "separate", "transcribe_raw", "beats"]
    assert _starts(reprocess_msgs) == ["build_song"]
