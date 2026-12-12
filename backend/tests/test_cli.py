"""Tests for tabstudio.cli. Every test uses a temporary data directory and a fake pipeline."""

from __future__ import annotations

import errno
import io
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from tabstudio import __version__, cli, library, paths, song_model
from tabstudio.ascii_tab import render_ascii
from tabstudio.pipeline import STAGE_ORDER, PipelineError, PipelineOptions, run_pipeline
from tabstudio.song_model import (
    TUNINGS,
    Audio,
    Beat,
    BeatMap,
    Event,
    Measure,
    Note,
    Song,
    SongMeta,
    Tuning,
)
from tests.test_pipeline import _write_real_mix

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the data directory at a temporary folder and return it."""
    base = tmp_path / "data"
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(base))
    return base


@pytest.fixture
def audio_file(tmp_path: Path) -> Path:
    """Return the path of an existing input file. Its content is never read by the fake."""
    path = tmp_path / "riff.wav"
    path.write_bytes(b"RIFF")
    return path


def _beats() -> tuple[Beat, ...]:
    """Return four quarter-note beats, enough for one 4/4 measure."""
    return tuple(Beat(t=i * 0.5, downbeat=i == 0, extrapolated=False) for i in range(4))


def _song(song_id: str = "aaaa1111", title: str = "Riff", artist: str = "Band") -> Song:
    """Return a song with one measure containing a single note."""
    note = Note(string=1, fret=0, midi=64, t_onset=0.0, confidence=0.9, palm_mute=False)
    measure = Measure(
        index=0,
        start_beat=0,
        events=(Event(pos16=0, dur16=16, chord_name=None, notes=(note,)),),
    )
    return Song(
        format_version=1,
        pipeline_version="0.1.0",
        song_id=song_id,
        meta=SongMeta(
            title=title,
            artist=artist,
            duration_sec=10.0,
            source_filename="riff.wav",
            created_at="2026-12-12T10:00:00Z",
        ),
        tuning=Tuning(name="standard", midi=TUNINGS["standard"]),
        audio=Audio(sample_rate=44100, stems=()),
        time_signature=(4, 4),
        beat_map=BeatMap(tempo_bpm_median=120.0, beats=_beats()),
        measures=(measure,),
    )


def _progress_messages(song: Song) -> list[dict[str, Any]]:
    """Return a realistic sequence of protocol messages for one successful run."""
    return [
        {"type": "stage", "stage": "decode", "state": "start"},
        {"type": "stage", "stage": "decode", "state": "done", "seconds": 0.4},
        {"type": "stage", "stage": "separate", "state": "start"},
        {"type": "progress", "stage": "separate", "fraction": 0.42, "overall": 0.3},
        {"type": "stage", "stage": "separate", "state": "skipped"},
        {"type": "done", "song_id": song.song_id},
    ]


class FakePipeline:
    """Stand-in for run_pipeline that emits fixed messages and returns a fixed song."""

    def __init__(
        self,
        song: Song | None = None,
        messages: list[dict[str, Any]] | None = None,
        error: tuple[str, str, Path | None] | None = None,
    ) -> None:
        """Store the song to return, the messages to emit and an optional failure.

        ``error`` is ``(code, message, log_path)``: the fake emits an ``error`` message
        and raises PipelineError, as the real pipeline does.
        """
        self.song = song if song is not None else _song()
        self.messages = messages if messages is not None else _progress_messages(self.song)
        self.error = error
        self.calls: list[tuple[Path, PipelineOptions]] = []

    def __call__(self, input_path: Path | str, opts: PipelineOptions, emit: Any) -> Song:
        """Emit the configured messages, then return the song or raise the failure."""
        self.calls.append((Path(input_path), opts))
        for message in self.messages:
            emit(message)
        if self.error is not None:
            code, message, log_path = self.error
            emit(
                {
                    "type": "error",
                    "code": code,
                    "message": message,
                    "log": None if log_path is None else str(log_path),
                }
            )
            raise PipelineError(code, message, log_path)
        return self.song


def _write_song_folder(song: Song) -> None:
    """Create the song folder with a song.json file, without indexing it."""
    folder = paths.song_dir(song.song_id)
    folder.mkdir(parents=True, exist_ok=True)
    song_model.save_song(song, folder / "song.json")


def _json_lines(text: str) -> list[dict[str, Any]]:
    """Parse every line of ``text`` as a JSON object, failing on any other line."""
    return [json.loads(line) for line in text.splitlines()]


def test_version_prints_version_and_exits_0(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["--version"], pipeline=FakePipeline()) == 0
    assert capsys.readouterr().out == f"{__version__}\n"


def test_no_command_exits_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main([], pipeline=FakePipeline()) == 2
    assert capsys.readouterr().out == ""


def test_unknown_command_exits_2() -> None:
    assert cli.main(["explode"], pipeline=FakePipeline()) == 2


def test_invalid_tuning_exits_2(audio_file: Path) -> None:
    fake = FakePipeline()
    assert cli.main(["process", str(audio_file), "--tuning", "open-g"], pipeline=fake) == 2
    assert fake.calls == []


def test_invalid_guitar_source_exits_2(audio_file: Path) -> None:
    assert (
        cli.main(["process", str(audio_file), "--guitar-source", "vocals"], pipeline=FakePipeline())
        == 2
    )


def test_show_with_invalid_id_exits_2() -> None:
    assert cli.main(["show", "../escape"], pipeline=FakePipeline()) == 2


def test_process_success_registers_song_and_exits_0(data_dir: Path, audio_file: Path) -> None:
    song = _song("bbbb2222")
    assert cli.main(["process", str(audio_file)], pipeline=FakePipeline(song)) == 0
    row = library.get("bbbb2222")
    assert row is not None
    assert row["title"] == "Riff"


def test_process_forwards_options_to_pipeline(data_dir: Path, audio_file: Path) -> None:
    fake = FakePipeline()
    argv = [
        "process",
        str(audio_file),
        "--tuning",
        "eb",
        "--guitar-source",
        "guitar+other",
        "--beat-source",
        "drums",
        "--title",
        "Ploaia",
        "--artist",
        "Trupa",
        "--force",
    ]
    assert cli.main(argv, pipeline=fake) == 0
    path, opts = fake.calls[0]
    assert path == audio_file
    assert opts == PipelineOptions(
        tuning="eb",
        guitar_source="guitar+other",
        beat_source="drums",
        title="Ploaia",
        artist="Trupa",
        force=True,
    )


def test_process_defaults(data_dir: Path, audio_file: Path) -> None:
    fake = FakePipeline()
    assert cli.main(["process", str(audio_file)], pipeline=fake) == 0
    _, opts = fake.calls[0]
    assert opts == PipelineOptions()


def test_json_progress_stdout_contains_only_json_lines(
    data_dir: Path, audio_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    song = _song("cccc3333", title="Ploaia ușoară")
    fake = FakePipeline(song)
    assert cli.main(["process", str(audio_file), "--json-progress"], pipeline=fake) == 0
    out = capsys.readouterr().out
    assert _json_lines(out) == fake.messages


def test_json_progress_error_is_emitted_once(
    data_dir: Path, audio_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    log = data_dir / "logs" / "worker-x.log"
    fake = FakePipeline(error=("decode_failed", "bad audio", log))
    assert cli.main(["process", str(audio_file), "--json-progress"], pipeline=fake) == 1
    captured = capsys.readouterr()
    messages = _json_lines(captured.out)
    assert [m["type"] for m in messages].count("error") == 1
    assert messages[-1] == {
        "type": "error",
        "code": "decode_failed",
        "message": "bad audio",
        "log": str(log),
    }
    assert str(log) in captured.err


@pytest.mark.parametrize("log_path", [None, Path("C:/logs/worker-a.log")])
def test_pipeline_error_exits_1_with_or_without_log(
    data_dir: Path,
    audio_file: Path,
    log_path: Path | None,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake = FakePipeline(error=("input_not_found", "missing", log_path))
    assert cli.main(["process", str(audio_file)], pipeline=fake) == 1
    err = capsys.readouterr().err
    assert "Processing failed (input_not_found)." in err
    assert ("Log:" in err) == (log_path is not None)
    assert library.list_songs() == []


def test_human_mode_keeps_stdout_empty(
    data_dir: Path, audio_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["process", str(audio_file)], pipeline=FakePipeline()) == 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "separate: started" in captured.err
    assert "separate: 40%" in captured.err
    assert "decode: done in 0.4 s" in captured.err
    assert "Done: song aaaa1111" in captured.err


def test_print_writes_tab_to_stdout(
    data_dir: Path, audio_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    song = _song()
    assert cli.main(["process", str(audio_file), "--print"], pipeline=FakePipeline(song)) == 0
    assert capsys.readouterr().out == render_ascii(song)


def test_print_with_json_progress_keeps_stdout_json(
    data_dir: Path, audio_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    song = _song()
    fake = FakePipeline(song)
    argv = ["process", str(audio_file), "--json-progress", "--print"]
    assert cli.main(argv, pipeline=fake) == 0
    captured = capsys.readouterr()
    assert _json_lines(captured.out) == fake.messages
    assert captured.err == render_ascii(song)


def test_list_prints_indexed_songs(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    library.register(_song("aaaa1111", title="First"))
    library.register(_song("bbbb2222", title="Second"))
    assert cli.main(["list"], pipeline=FakePipeline()) == 0
    out = capsys.readouterr().out
    assert "aaaa1111" in out
    assert "bbbb2222" in out


def test_list_empty_library_exits_0(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["list"], pipeline=FakePipeline()) == 0
    assert capsys.readouterr().out == ""


def test_show_prints_tab(data_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    song = _song("dddd4444")
    _write_song_folder(song)
    library.register(song)
    assert cli.main(["show", "dddd4444"], pipeline=FakePipeline()) == 0
    assert capsys.readouterr().out == render_ascii(song)


def test_show_unknown_song_exits_1(data_dir: Path) -> None:
    assert cli.main(["show", "eeee5555"], pipeline=FakePipeline()) == 1


def test_show_broken_song_json_exits_1(data_dir: Path) -> None:
    folder = paths.song_dir("ffff6666")
    folder.mkdir(parents=True)
    (folder / "song.json").write_text("{not json", encoding="utf-8")
    library.register(_song("ffff6666"))
    assert cli.main(["show", "ffff6666"], pipeline=FakePipeline()) == 1


def test_delete_with_yes_removes_song(data_dir: Path) -> None:
    song = _song("gggg7777")
    _write_song_folder(song)
    library.register(song)
    assert cli.main(["delete", "gggg7777", "--yes"], pipeline=FakePipeline()) == 0
    assert library.get("gggg7777") is None
    assert not paths.song_dir("gggg7777").exists()


def test_delete_refuses_without_yes_when_not_interactive(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    song = _song("hhhh8888")
    _write_song_folder(song)
    library.register(song)
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    assert cli.main(["delete", "hhhh8888"], pipeline=FakePipeline()) == 1
    assert library.get("hhhh8888") is not None
    assert paths.song_dir("hhhh8888").is_dir()
    assert "Refusing" in capsys.readouterr().err


class _Terminal(io.StringIO):
    """A stdin replacement that claims to be a terminal and returns a fixed answer."""

    def __init__(self, answer: str) -> None:
        super().__init__(answer)

    def isatty(self) -> bool:
        return True


@pytest.mark.parametrize(("answer", "deleted"), [("y\n", True), ("n\n", False), ("\n", False)])
def test_delete_asks_when_interactive(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, answer: str, deleted: bool
) -> None:
    song = _song("iiii9999")
    _write_song_folder(song)
    library.register(song)
    monkeypatch.setattr(sys, "stdin", _Terminal(answer))
    code = cli.main(["delete", "iiii9999"], pipeline=FakePipeline())
    assert code == (0 if deleted else 1)
    assert (library.get("iiii9999") is None) == deleted


def test_delete_unknown_song_exits_1(data_dir: Path) -> None:
    assert cli.main(["delete", "jjjj0000", "--yes"], pipeline=FakePipeline()) == 1


def test_delete_invalid_id_exits_2(data_dir: Path) -> None:
    assert cli.main(["delete", "../x", "--yes"], pipeline=FakePipeline()) == 2


def test_rebuild_index_indexes_song_folders(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write_song_folder(_song("kkkk1111"))
    assert cli.main(["rebuild-index"], pipeline=FakePipeline()) == 0
    assert capsys.readouterr().out == "1 songs indexed\n"
    assert library.get("kkkk1111") is not None


def test_keyboard_interrupt_exits_130(data_dir: Path, audio_file: Path) -> None:
    def interrupted(input_path: Path | str, opts: PipelineOptions, emit: Any) -> Song:
        raise KeyboardInterrupt

    assert cli.main(["process", str(audio_file)], pipeline=interrupted) == 130


def test_broken_pipe_exits_1(
    data_dir: Path, audio_file: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(cli, "_silence_stdout", lambda: None)

    def closed(input_path: Path | str, opts: PipelineOptions, emit: Any) -> Song:
        raise BrokenPipeError

    assert cli.main(["process", str(audio_file), "--json-progress"], pipeline=closed) == 1


def test_python_m_tabstudio_version() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "tabstudio", "--version"],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert result.stdout == f"{__version__}\n"


class _RecordingStream:
    """A text stream that records every write and flush call."""

    def __init__(self) -> None:
        self.writes: list[str] = []
        self.flushes = 0

    def write(self, text: str) -> int:
        self.writes.append(text)
        return len(text)

    def flush(self) -> None:
        self.flushes += 1


class _ClosedStream(io.StringIO):
    """A stdout replacement whose reader has gone away."""

    def __init__(self, error_number: int) -> None:
        super().__init__()
        self._error_number = error_number

    def write(self, text: str) -> int:
        raise OSError(self._error_number, "closed")


class _ReconfigurableStream(io.StringIO):
    """A stream that records the keyword arguments of reconfigure."""

    def __init__(self) -> None:
        super().__init__()
        self.reconfigure_kwargs: dict[str, Any] | None = None

    def reconfigure(self, **kwargs: Any) -> None:
        self.reconfigure_kwargs = kwargs


def test_invalid_pipeline_options_exit_2(monkeypatch: pytest.MonkeyPatch, audio_file: Path) -> None:
    def reject(**kwargs: Any) -> None:
        raise ValueError("bad option")

    monkeypatch.setattr(cli, "PipelineOptions", reject)
    fake = FakePipeline()
    assert cli.main(["process", str(audio_file)], pipeline=fake) == 2
    assert fake.calls == []


def test_json_emitter_flushes_after_each_line() -> None:
    stream = _RecordingStream()
    emit = cli._json_emitter(stream)  # type: ignore[arg-type]
    for index in range(3):
        emit({"type": "progress", "stage": "separate", "fraction": index / 3})
    assert stream.flushes == 3
    assert len(stream.writes) == 3
    assert all(text.endswith("\n") and text.count("\n") == 1 for text in stream.writes)


def test_register_failure_exits_1(
    data_dir: Path,
    audio_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def locked(song: Song) -> None:
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(library, "register", locked)
    assert cli.main(["process", str(audio_file)], pipeline=FakePipeline()) == 1
    err = capsys.readouterr().err
    assert "could not be added to the library" in err
    assert "database is locked" in err


@pytest.mark.parametrize("error_number", [errno.EPIPE, errno.EINVAL])
def test_closed_stdout_exits_1_and_silences_stdout(
    data_dir: Path,
    audio_file: Path,
    error_number: int,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    silenced: list[bool] = []
    monkeypatch.setattr(cli, "_silence_stdout", lambda: silenced.append(True))
    monkeypatch.setattr(sys, "stdout", _ClosedStream(error_number))
    code = cli.main(["process", str(audio_file), "--json-progress"], pipeline=FakePipeline())
    assert code == 1
    assert silenced == [True]


def test_closed_stdout_is_not_reported_as_pipeline_error(
    data_dir: Path,
    audio_file: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Through the real run_pipeline, a closed stdout must not turn into an error message."""
    silenced: list[bool] = []
    monkeypatch.setattr(cli, "_silence_stdout", lambda: silenced.append(True))
    monkeypatch.setattr(sys, "stdout", _ClosedStream(errno.EINVAL))
    stages = {name: (lambda ctx: None) for name in STAGE_ORDER}

    def pipeline(path: Path | str, opts: PipelineOptions, emit: Any) -> Song:
        return run_pipeline(path, opts, emit, stages=stages)

    code = cli.main(["process", str(audio_file), "--json-progress"], pipeline=pipeline)
    assert code == 1
    assert silenced == [True]
    assert '"type": "error"' not in capsys.readouterr().err


def test_print_from_pipeline_goes_to_stderr_not_stdout(
    data_dir: Path, audio_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakePipeline()

    def noisy(path: Path | str, opts: PipelineOptions, emit: Any) -> Song:
        print("noise")  # simulates a third-party print() during the run
        return fake(path, opts, emit)

    assert cli.main(["process", str(audio_file), "--json-progress"], pipeline=noisy) == 0
    captured = capsys.readouterr()
    assert _json_lines(captured.out) == fake.messages
    assert "noise" in captured.err


def test_reconfigure_uses_utf8_and_lf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out_stream = _ReconfigurableStream()
    err_stream = _ReconfigurableStream()
    monkeypatch.setattr(sys, "stdout", out_stream)
    monkeypatch.setattr(sys, "stderr", err_stream)
    assert cli.main(["--version"], pipeline=FakePipeline()) == 0
    for stream in (out_stream, err_stream):
        assert stream.reconfigure_kwargs is not None
        assert stream.reconfigure_kwargs["encoding"] == "utf-8"
        assert stream.reconfigure_kwargs["newline"] == "\n"


def test_missing_standard_streams_are_replaced(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert cli.main(["--version"], pipeline=FakePipeline()) == 0
    assert sys.stdout is not None
    assert sys.stderr is not None


def test_non_ascii_text_is_written_unescaped(
    data_dir: Path, audio_file: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    messages = [{"type": "done", "song_id": "aaaa1111", "title": "Ștefan"}]
    assert (
        cli.main(
            ["process", str(audio_file), "--json-progress"],
            pipeline=FakePipeline(messages=messages),
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "Ștefan" in out
    assert "\\u0218" not in out


def test_list_prints_exact_tab_separated_row(
    data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    library.register(_song("aaaa1111", title="Riff", artist="Trupa"))
    assert cli.main(["list"], pipeline=FakePipeline()) == 0
    assert capsys.readouterr().out == "aaaa1111\tTrupa\tRiff\n"


def test_invalid_id_message_is_not_duplicated(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["show", "../x"], pipeline=FakePipeline()) == 2
    assert capsys.readouterr().err.count("Invalid song id") == 1


@pytest.mark.slow
def test_process_json_progress_real_subprocess(tmp_path: Path) -> None:
    source = tmp_path / "synthetic.flac"
    _write_real_mix(source)
    env = {**os.environ, "TABSTUDIO_DATA_DIR": str(tmp_path / "data")}
    result = subprocess.run(
        [sys.executable, "-m", "tabstudio", "process", str(source), "--json-progress"],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        check=False,
        timeout=900,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", "replace")
    assert b"\r" not in result.stdout
    messages = [json.loads(line) for line in result.stdout.decode("utf-8").splitlines()]
    assert messages
    assert messages[-1]["type"] == "done"


def test_other_oserror_is_reraised_not_treated_as_closed_stdout() -> None:
    class _FullStream(io.StringIO):
        def write(self, text: str) -> int:
            raise OSError(errno.ENOSPC, "x")

    emit = cli._json_emitter(_FullStream())  # type: ignore[arg-type]
    with pytest.raises(OSError) as info:
        emit({"type": "done", "song_id": "aaaa1111"})
    assert info.value.errno == errno.ENOSPC
    assert not isinstance(info.value, cli._StdoutClosed)
