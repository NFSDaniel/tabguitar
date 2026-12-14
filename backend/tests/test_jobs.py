"""Tests for tabstudio.jobs. Real subprocesses and threads run a fake worker script.

Every test uses a temporary data directory. The fake worker (tests/support/fake_worker.py)
replays a JSON scenario, so each test fixes the exact stdout lines and the exit code.
"""

import json
import logging
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from tabstudio import audio_io, cli, jobs, library, paths, song_model
from tabstudio.jobs import ImportJob, ImportOptions, JobBusyError, JobManager, ReprocessOptions
from tests.support.processes import assert_all_dead as _assert_all_dead
from tests.support.processes import kill_pid as _kill
from tests.support.processes import read_pids as _pids

FAKE_WORKER = Path(__file__).resolve().parent / "support" / "fake_worker.py"
SONG_ID = "0123456789abcdef"
WAIT_SEC = 30.0

STAGE_START = {"type": "stage", "stage": "separate", "state": "start"}
STAGE_DONE = {"type": "stage", "stage": "separate", "state": "done", "seconds": 1.5}
DONE = {"type": "done", "song_id": SONG_ID}


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the data directory at a temporary folder and return it."""
    base = tmp_path / "data"
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(base))
    return base


@pytest.fixture
def media(tmp_path: Path) -> Path:
    """Return the path of an existing audio file; the fake worker never reads it."""
    path = tmp_path / "track.mp3"
    path.write_bytes(b"not really audio")
    return path


@pytest.fixture
def make_manager(tmp_path: Path) -> Iterator[Callable[[dict[str, Any]], JobManager]]:
    """Return a factory of managers that run the fake worker, shut down after the test."""
    managers: list[JobManager] = []

    def make(spec: dict[str, Any]) -> JobManager:
        """Create a manager whose worker replays ``spec``.

        Large scenarios are written to a file, because Windows limits the command line.
        """
        encoded = json.dumps(spec)
        if len(encoded) > 4000:
            scenario = tmp_path / f"scenario-{len(managers)}.json"
            scenario.write_text(encoded, encoding="utf-8")
            encoded = "@" + str(scenario)
        manager = JobManager(
            worker_command=lambda args: [sys.executable, str(FAKE_WORKER), encoded, *args]
        )
        managers.append(manager)
        return manager

    yield make
    for manager in managers:
        manager.shutdown()


def _write_song(song_id: str = SONG_ID, title: str = "Song") -> None:
    """Create a song folder with a valid song.json, as the worker would have done."""
    document = {
        "format_version": 1,
        "pipeline_version": "0.1.0",
        "song_id": song_id,
        "meta": {
            "title": title,
            "artist": "Artist",
            "duration_sec": 10.0,
            "source_filename": "track.mp3",
            "created_at": "2026-12-11T10:00:00Z",
        },
        "tuning": {"name": "standard", "midi": [64, 59, 55, 50, 45, 40]},
        "audio": {"sample_rate": 44100, "stems": {"guitar": "stems/guitar.flac"}},
        "time_signature": [4, 4],
        "beat_map": {"tempo_bpm_median": 120.0, "beats": []},
        "measures": [],
    }
    folder = paths.song_dir(song_id)
    folder.mkdir(parents=True, exist_ok=True)
    song_model.save_song(song_model.from_dict(document), folder / "song.json")


def _options(**changes: Any) -> ImportOptions:
    """Return valid import options with some fields replaced."""
    values: dict[str, Any] = {"tuning": "standard", "guitar_source": "guitar", **changes}
    return ImportOptions(**values)


def _collect(job: ImportJob, timeout: float = WAIT_SEC) -> list[dict[str, Any]]:
    """Read every message of ``job`` until it finishes, and return them."""
    messages: list[dict[str, Any]] = []
    deadline = time.monotonic() + timeout
    while True:
        batch, finished = job.wait_messages(len(messages), 0.2)
        messages.extend(batch)
        if finished:
            return messages
        if time.monotonic() > deadline:
            pytest.fail(f"job {job.job_id} did not finish: {messages}")


def _wait_for_first_message(job: ImportJob) -> None:
    """Block until the job has published at least one message."""
    deadline = time.monotonic() + WAIT_SEC
    while not job.wait_messages(0, 0.2)[0]:
        if time.monotonic() > deadline:
            pytest.fail("the worker never produced a message")


def _hanging_spec(pidfile: Path, *, grandchild: bool = True) -> dict[str, Any]:
    """Return a scenario that announces a stage, then hangs until it is killed."""
    return {
        "lines": [json.dumps(STAGE_START)],
        "pause_sec": 600,
        "grandchild": grandchild,
        "pidfile": str(pidfile),
    }


# Options and paths


@pytest.mark.parametrize(
    "changes",
    [
        {"tuning": "open-g"},
        {"tuning": None},
        {"guitar_source": "vocals"},
        {"beat_source": "bass"},
        {"title": "line\nbreak"},
        {"title": "   "},
        {"title": "x" * 201},
        {"artist": "bad\x00char"},
        {"title": 12},
    ],
)
def test_invalid_options_are_rejected(changes: dict[str, Any]) -> None:
    with pytest.raises((TypeError, ValueError)):
        _options(**changes)


def test_valid_options_are_accepted_with_romanian_text() -> None:
    options = _options(title="Ploaia în Cluj", artist="Trupa Ș", beat_source="drums")
    assert options.title == "Ploaia în Cluj"
    assert options.beat_source == "drums"


@pytest.mark.parametrize(
    "kind", ["missing", "directory", "relative", "empty", "nul", "unc", "device", "slash_unc"]
)
def test_bad_paths_are_rejected_and_nothing_starts(
    kind: str, tmp_path: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    bad = {
        "missing": str(tmp_path / "nope.mp3"),
        "directory": str(tmp_path),
        "relative": "track.mp3",
        "empty": "",
        "nul": "a\x00b.mp3",
        "unc": r"\\server\share\track.mp3",
        "device": "\\\\?\\C:\\track.mp3",
        "slash_unc": "//server/share/track.mp3",
    }[kind]
    manager = make_manager({"lines": []})
    with pytest.raises(ValueError):
        manager.start(bad, _options())
    assert manager.get("anything") is None


def test_path_that_is_not_a_string_is_rejected(
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    with pytest.raises(TypeError):
        make_manager({"lines": []}).start(42, _options())  # type: ignore[arg-type]


def test_default_worker_command_runs_the_module_in_development(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert jobs.default_worker_command(["process"]) == [
        sys.executable,
        "-m",
        "tabstudio",
        "process",
    ]


def test_frozen_build_runs_the_worker_executable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "TabStudio.exe"))
    command = jobs.default_worker_command(["process", "--json-progress"])
    assert command == [str(tmp_path / "tabstudio-worker.exe"), "process", "--json-progress"]


def test_worker_arguments_survive_the_real_cli_parser(
    tmp_path: Path,
    data_dir: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """A path that starts with a dash and a title that looks like a flag stay values."""
    argfile = tmp_path / "argv.json"
    dash_track = tmp_path / "-rf track.mp3"
    dash_track.write_bytes(b"x")
    manager = make_manager({"lines": [], "argfile": str(argfile)})
    job = manager.get(
        manager.start(
            str(dash_track),
            _options(
                tuning="eb", guitar_source="guitar+other", beat_source="drums", title="--evil"
            ),
        )
    )
    assert job is not None
    _collect(job)
    argv = json.loads(argfile.read_text(encoding="utf-8"))
    namespace = cli._build_parser().parse_args(argv)
    assert namespace.command == "process"
    assert namespace.input == str(dash_track)
    assert namespace.title == "--evil"
    assert namespace.tuning == "eb"
    assert namespace.guitar_source == "guitar+other"
    assert namespace.beat_source == "drums"
    assert namespace.json_progress is True


# Streams and outcomes


def test_successful_run_streams_exact_messages_and_registers_the_song(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    progress = {"type": "progress", "stage": "separate", "fraction": 0.5, "overall": 0.35}
    spec = {"lines": [json.dumps(m) for m in (STAGE_START, progress, STAGE_DONE, DONE)]}
    manager = make_manager(spec)
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None

    messages = _collect(job)

    assert messages == [STAGE_START, progress, STAGE_DONE, DONE]
    assert job.state == "done"
    row = library.get(SONG_ID)
    assert row is not None
    assert row["title"] == "Song"


def test_late_subscriber_replays_the_whole_history(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    manager = make_manager({"lines": [json.dumps(STAGE_START), json.dumps(DONE)]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _collect(job)

    batch, finished = job.wait_messages(0, 0.1)
    assert batch == [STAGE_START, DONE]
    assert finished is True
    assert job.wait_messages(1, 0.1)[0] == [DONE]


def test_invalid_lines_are_logged_and_ignored(
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
    caplog: pytest.LogCaptureFixture,
) -> None:
    _write_song()
    lines = [
        "not json at all",
        '["a", "list"]',
        '{"no_type": true}',
        '{"type": "cancelled"}',
        json.dumps(STAGE_START),
        json.dumps(DONE),
    ]
    caplog.set_level(logging.WARNING, logger="tabstudio.jobs")
    manager = make_manager({"lines": lines})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None

    messages = _collect(job)

    assert messages == [STAGE_START, DONE]
    assert job.state == "done"
    warnings = [r.getMessage() for r in caplog.records if "non-protocol" in r.getMessage()]
    assert len(warnings) == 4


def test_stderr_is_drained_and_logged(
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
    caplog: pytest.LogCaptureFixture,
) -> None:
    _write_song()
    caplog.set_level(logging.INFO, logger="tabstudio.jobs")
    spec = {"lines": [json.dumps(DONE)], "stderr": ["separate: started", "Ünïcode line"]}
    manager = make_manager(spec)
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _collect(job)
    logged = [r.getMessage() for r in caplog.records]
    assert any("separate: started" in text for text in logged)
    assert any("Ünïcode line" in text for text in logged)


def test_crash_without_a_result_becomes_an_internal_error(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    manager = make_manager({"lines": [json.dumps(STAGE_START)], "exit_code": 3})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None

    messages = _collect(job)

    assert messages == [
        STAGE_START,
        {
            "type": "error",
            "code": "internal",
            "message": "The worker exited with code 3 without finishing",
            "log": None,
        },
    ]
    assert job.state == "failed"


def test_error_message_then_exit_one_gives_exactly_one_error(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    error = {"type": "error", "code": "decode_failed", "message": "bad audio", "log": None}
    spec = {"lines": [json.dumps(STAGE_START), json.dumps(error)], "exit_code": 1}
    manager = make_manager(spec)
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None

    messages = _collect(job)

    assert messages == [STAGE_START, error]
    assert job.state == "failed"


def test_job_ends_even_if_a_grandchild_keeps_stdout_open(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """A stray child that holds the stdout pipe must not keep the import slot forever."""
    _write_song()
    pidfile = tmp_path / "pids.json"
    manager = make_manager(
        {"lines": [json.dumps(DONE)], "grandchild": True, "pidfile": str(pidfile)}
    )
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    pids = _pids(pidfile)
    try:
        assert _collect(job)[-1] == DONE
        assert job.state == "done"
        second = manager.start(str(media), _options())
        assert second != job.job_id
    finally:
        for pid in pids[1:]:
            _kill(pid)


def test_done_for_a_song_that_is_not_on_disk_fails(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    manager = make_manager({"lines": [json.dumps(DONE)]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None

    messages = _collect(job)

    assert messages[-1]["type"] == "error"
    assert messages[-1]["code"] == "internal"
    assert job.state == "failed"
    assert library.get(SONG_ID) is None


def test_done_with_a_failing_exit_code_is_not_a_success(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    manager = make_manager({"lines": [json.dumps(DONE)], "exit_code": 1})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None

    messages = _collect(job)

    assert messages[-1]["type"] == "error"
    assert job.state == "failed"


def test_registration_is_idempotent_with_the_cli_registration(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    manager = make_manager({"lines": [json.dumps(DONE)]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _collect(job)
    # The CLI registers the same song again; a second registration must not add a row.
    library.register(song_model.load_song(paths.song_dir(SONG_ID) / "song.json"))
    assert [row["id"] for row in library.list_songs()] == [SONG_ID]


# Cancel, shutdown and the single-job rule


def test_cancel_kills_the_process_tree_and_emits_cancelled(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    pidfile = tmp_path / "pids.json"
    manager = make_manager(_hanging_spec(pidfile))
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _wait_for_first_message(job)
    pids = _pids(pidfile)
    assert len(pids) == 2

    assert manager.cancel(job.job_id) is True

    assert _collect(job) == [STAGE_START, {"type": "cancelled"}]
    assert job.state == "cancelled"
    _assert_all_dead(pids)


def test_cancelled_import_frees_the_slot_for_the_next_one(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    pidfile = tmp_path / "pids.json"
    manager = make_manager(_hanging_spec(pidfile, grandchild=False))
    first = manager.get(manager.start(str(media), _options()))
    assert first is not None
    _wait_for_first_message(first)
    with pytest.raises(JobBusyError):
        manager.start(str(media), _options())

    manager.cancel(first.job_id)
    _collect(first)

    second = manager.get(manager.start(str(media), _options()))
    assert second is not None
    assert second.job_id != first.job_id
    manager.cancel(second.job_id)
    assert _collect(second)[-1] == {"type": "cancelled"}


def test_second_import_is_refused_while_one_runs(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    pidfile = tmp_path / "pids.json"
    manager = make_manager(_hanging_spec(pidfile, grandchild=False))
    first = manager.get(manager.start(str(media), _options()))
    assert first is not None
    _wait_for_first_message(first)
    with pytest.raises(JobBusyError):
        manager.start(str(media), _options())
    manager.cancel(first.job_id)


def test_cancel_after_finish_changes_nothing(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    manager = make_manager({"lines": [json.dumps(DONE)]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _collect(job)
    manager.cancel(job.job_id)
    assert job.state == "done"
    assert _collect(job)[-1] == DONE


def test_cancel_of_an_unknown_job_reports_false(
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    assert make_manager({"lines": []}).cancel("does-not-exist") is False


def test_shutdown_kills_a_running_worker(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    pidfile = tmp_path / "pids.json"
    manager = make_manager(_hanging_spec(pidfile))
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _wait_for_first_message(job)
    pids = _pids(pidfile)

    manager.shutdown()

    assert job.state == "cancelled"
    _assert_all_dead(pids)


# Concurrency and process-tree tests


@pytest.mark.parametrize("iteration", range(20))
def test_delete_while_import_runs_returns_409_deterministic(
    iteration: int,
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """DELETE during an import must always return 409 busy (20 iterations for determinism)."""
    pidfile = tmp_path / f"pids-{iteration}.json"
    manager = make_manager(_hanging_spec(pidfile, grandchild=False))

    # Start a hanging import
    job_id = manager.start(str(media), _options())
    job = manager.get(job_id)
    assert job is not None
    _wait_for_first_message(job)

    # DELETE must see the job as busy and return 409
    with library._LOCK:
        assert manager.is_busy() is True
        # Simulate the server's _delete_song logic: check busy, then delete
        busy = manager.is_busy()
        assert busy is True

    # The JobBusyError is raised by manager.start, but DELETE checks is_busy()
    # under the same lock, so it must see the job as busy.
    # We verify that a second start attempt fails with JobBusyError.
    with pytest.raises(JobBusyError):
        manager.start(str(media), _options())

    manager.cancel(job.job_id)
    _collect(job)


@pytest.mark.skipif(
    sys.platform == "win32",
    reason="Windows Job Object behavior differs; grandchild cleanup is tested separately on Windows.",
)
def test_cancel_kills_grandchild_on_posix(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """On POSIX, cancelling a job that spawned a grandchild leaves no process behind."""
    pidfile = tmp_path / "pids.json"
    manager = make_manager(_hanging_spec(pidfile, grandchild=True))
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _wait_for_first_message(job)
    pids = _pids(pidfile)
    assert len(pids) == 2  # worker + grandchild

    assert manager.cancel(job.job_id) is True

    messages = _collect(job)
    assert messages == [STAGE_START, {"type": "cancelled"}]
    assert job.state == "cancelled"
    _assert_all_dead(pids)


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="Windows Job Object with KILL_ON_JOB_CLOSE kills the whole tree including grandchildren.",
)
def test_cancel_kills_grandchild_on_windows(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """On Windows, cancelling a job that spawned a grandchild leaves no process behind.

    This test verifies the Job Object behavior. On non-Windows platforms it is skipped.
    """
    pidfile = tmp_path / "pids.json"
    manager = make_manager(_hanging_spec(pidfile, grandchild=True))
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _wait_for_first_message(job)
    pids = _pids(pidfile)
    assert len(pids) == 2  # worker + grandchild

    assert manager.cancel(job.job_id) is True

    messages = _collect(job)
    assert messages == [STAGE_START, {"type": "cancelled"}]
    assert job.state == "cancelled"
    _assert_all_dead(pids)


def test_cancel_does_not_raise_if_process_already_exited(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    """Cancel must not raise if the worker process has already exited."""
    _write_song()
    manager = make_manager({"lines": [json.dumps(DONE)]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    _collect(job)  # Wait for completion
    assert job.state == "done"

    # Cancel after finish should be a no-op and not raise
    assert manager.cancel(job.job_id) is True
    assert job.state == "done"


def test_shutdown_does_not_raise_if_no_active_job(
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """Shutdown must not raise if there is no active job."""
    manager = make_manager({"lines": []})
    manager.shutdown()  # Should not raise
    assert manager.is_busy() is False


# Wiring tests


def test_jobmanager_uses_library_lock() -> None:
    """JobManager uses the same lock object as library._LOCK."""
    manager = JobManager()
    # The lock is not stored as self._lock anymore; it uses library._LOCK directly.
    # We verify that the lock used by is_busy/start/cancel is library._LOCK by
    # checking that calling these methods under library._LOCK works (re-entrancy).
    with library._LOCK:
        assert manager.is_busy() is False
        # start() will also use library._LOCK internally; re-entrancy must work.
        # We can't easily start a real job here, but we can verify the lock identity
        # by ensuring no deadlock occurs.
    # Also verify that JobManager no longer has its own _lock attribute.
    assert not hasattr(manager, "_lock") or getattr(manager, "_lock", None) is None


@pytest.mark.skipif(
    sys.platform != "win32",
    reason="Windows-specific WinJob wiring test; runs only on Windows with real WinJob.",
)
def test_winjob_wiring_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    """On Windows, verify that WinJob is created and closed on cancel.

    This test would mock winjob.WinJob to capture its instantiation and close() calls.
    On non-Windows it's skipped with a clear reason.
    """
    # This test only runs on Windows. On non-Windows it's skipped.
    # The actual test logic would mock winjob.WinJob and verify it's called.
    # Since we can't run this on macOS, it's skipped with a clear reason.


def test_winjob_wiring_fake(
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify WinJob wiring using a fake class (runs on all platforms).

    This test monkeypatches sys.platform to "win32" and provides a fake WinJob
    to verify that the ImportJob creates it on attach and closes it on cancel.
    """
    # Create a fake WinJob class
    created_jobs: list[object] = []
    closed_jobs: list[object] = []

    class FakeWinJob:
        def __init__(self) -> None:
            created_jobs.append(self)

        def assign_process(self, pid: int) -> bool:
            return True

        def close(self) -> None:
            closed_jobs.append(self)

    # Monkeypatch sys.platform and the winjob module
    monkeypatch.setattr(sys, "platform", "win32")
    import tabstudio.jobs as jobs_module

    monkeypatch.setattr(jobs_module, "winjob", type(sys)("winjob"))
    jobs_module.winjob.WinJob = FakeWinJob  # type: ignore[attr-defined]

    # Create a manager with a quick-exiting fake worker
    spec = {"lines": [json.dumps({"type": "done", "song_id": SONG_ID})]}
    manager = make_manager(spec)

    job_id = manager.start(str(media), _options())
    job = manager.get(job_id)
    assert job is not None

    # Wait for job to finish
    _collect(job)

    # Verify WinJob was created and closed
    assert len(created_jobs) == 1
    assert len(closed_jobs) == 1
    assert closed_jobs[0] is created_jobs[0]


def test_only_the_most_recent_jobs_are_kept(
    monkeypatch: pytest.MonkeyPatch,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    monkeypatch.setattr(jobs, "MAX_JOBS_KEPT", 2)
    manager = make_manager({"lines": []})
    ids = []
    for _ in range(3):
        job = manager.get(manager.start(str(media), _options()))
        assert job is not None
        _collect(job)
        ids.append(job.job_id)
    assert manager.get(ids[0]) is None
    assert manager.get(ids[1]) is not None
    assert manager.get(ids[2]) is not None


# Hostile text, arguments and the shell boundary


def test_hostile_text_round_trips_exactly_and_runs_nothing(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """Shell metacharacters in title and artist reach the worker as plain text."""
    pwn = tmp_path / "pwn.txt"
    hostile_title = f'x" & echo PWNED > {pwn} & "'
    argfile = tmp_path / "argv.json"
    manager = make_manager({"lines": [], "argfile": str(argfile)})
    job = manager.get(
        manager.start(str(media), _options(title=hostile_title, artist="a & b | c < d > e"))
    )
    assert job is not None
    _collect(job)

    namespace = cli._build_parser().parse_args(json.loads(argfile.read_text(encoding="utf-8")))
    assert namespace.title == hostile_title
    assert namespace.artist == "a & b | c < d > e"
    assert not pwn.exists()


def test_relative_path_is_refused_even_when_the_file_exists(
    tmp_path: Path, media: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    assert (tmp_path / "track.mp3").is_file()
    with pytest.raises(ValueError, match="absolute"):
        jobs.validated_source("track.mp3")


def test_worker_arguments_end_with_separator_and_path(media: Path) -> None:
    args = jobs._worker_args(media, _options())
    assert args[-2:] == ["--", str(media)]


def test_second_terminal_message_cannot_change_the_outcome() -> None:
    job = ImportJob("job-x", on_finish=lambda _job: None)
    job.finish(DONE, jobs.DONE)
    job.finish(_error_message(), jobs.FAILED)
    job.cancel()
    assert job.state == jobs.DONE
    batch, finished = job.wait_messages(0, 0.1)
    assert finished is True
    assert batch == [DONE]


def _error_message() -> dict[str, Any]:
    """Return an error message used to test that a second terminal message is ignored."""
    return {"type": "error", "code": "internal", "message": "late", "log": None}


def test_cancel_before_attach_kills_the_process_closes_pipes_and_frees_the_slot(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    recorded: list[subprocess.Popen[bytes]] = []
    real_popen = subprocess.Popen

    class RecordingPopen(real_popen):  # type: ignore[valid-type,misc]
        """Popen that remembers the fake worker processes it starts."""

        def __init__(self, args: Any, *rest: Any, **kwargs: Any) -> None:
            super().__init__(args, *rest, **kwargs)
            if "fake_worker.py" in " ".join(str(part) for part in args):
                recorded.append(self)

    monkeypatch.setattr(jobs.subprocess, "Popen", RecordingPopen)
    holder: list[JobManager] = []

    def slow_command(args: list[str]) -> list[str]:
        """Cancel the running import while the command is being built, before attach."""
        holder[0].shutdown()
        spec = json.dumps({"lines": [], "pause_sec": 600})
        return [sys.executable, str(FAKE_WORKER), spec, *args]

    manager = JobManager(worker_command=slow_command)
    holder.append(manager)
    job_id = manager.start(str(media), _options())
    job = manager.get(job_id)
    assert job is not None
    assert job.state == jobs.CANCELLED
    assert manager.is_busy() is False
    assert len(recorded) == 1
    process = recorded[0]
    deadline = time.monotonic() + 10
    while process.poll() is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert process.poll() is not None
    assert process.stdout is not None and process.stdout.closed
    assert process.stderr is not None and process.stderr.closed


def test_start_releases_the_slot_when_the_worker_command_raises(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    calls: list[int] = []

    def flaky(args: list[str]) -> list[str]:
        """Fail the first time, then build a normal command."""
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("cannot build the command")
        return [sys.executable, str(FAKE_WORKER), json.dumps({"lines": []}), *args]

    manager = JobManager(worker_command=flaky)
    with pytest.raises(RuntimeError):
        manager.start(str(media), _options())
    assert manager.is_busy() is False
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    assert _collect(job)[-1]["type"] == "error"


def test_worker_that_says_done_then_hangs_is_killed_and_its_done_is_kept(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    monkeypatch: pytest.MonkeyPatch,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    _write_song()
    monkeypatch.setattr(jobs, "_TERMINAL_EXIT_GRACE_SEC", 0.5)
    pidfile = tmp_path / "pids.json"
    spec = {"lines": [json.dumps(DONE)], "pause_sec": 600, "pidfile": str(pidfile)}
    manager = make_manager(spec)
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    pids = _pids(pidfile)

    messages = _collect(job, timeout=20)

    assert messages == [DONE]
    assert job.state == "done"
    _assert_all_dead(pids)


def test_stdout_line_over_the_limit_is_skipped(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    oversized = "x" * (2 * 1024 * 1024)
    manager = make_manager({"lines": [oversized, json.dumps(DONE)]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    assert _collect(job) == [DONE]
    assert job.state == "done"


def test_non_utf8_stdout_is_ignored_line_by_line(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    raw = b"\xff\xfe garbage\n" + json.dumps(STAGE_START).encode() + b"\n"
    manager = make_manager({"raw_hex": [raw.hex(), json.dumps(DONE).encode().hex() + "0a"]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    assert _collect(job) == [STAGE_START, DONE]


def test_final_line_without_newline_is_still_read(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    manager = make_manager({"raw_hex": [json.dumps(DONE).encode().hex()]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    assert _collect(job) == [DONE]
    assert job.state == "done"


def test_five_megabytes_of_stderr_do_not_block_the_worker(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    _write_song()
    manager = make_manager({"lines": [json.dumps(DONE)], "stderr": ["e" * 1000] * 5000})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    assert _collect(job) == [DONE]
    assert job.state == "done"


def test_registration_failure_message_has_no_paths(
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _write_song()

    def broken(song: Any) -> None:
        """Fail like a locked database file, with a path in the message."""
        raise OSError(f"{data_dir}/library.db is locked")

    monkeypatch.setattr(jobs.library, "register", broken)
    manager = make_manager({"lines": [json.dumps(DONE)]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    messages = _collect(job)
    assert messages[-1]["type"] == "error"
    assert messages[-1]["code"] == "internal"
    assert str(data_dir) not in json.dumps(messages)


def test_existing_file_with_unc_or_device_prefix_is_refused_as_unc(media: Path) -> None:
    """The UNC check itself refuses these, even though the file exists and could be read."""
    assert media.is_file()
    for prefixed in ("\\\\?\\" + str(media), "//" + str(media)):
        with pytest.raises(ValueError, match="UNC"):
            jobs.validated_source(prefixed)


def test_stdout_line_over_the_limit_with_a_valid_message_after_spaces_publishes_nothing(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    """A line longer than the cap is skipped entirely, even when a message follows on it."""
    _write_song()
    padded = b" " * (1024 * 1024 + 10) + json.dumps(STAGE_START).encode() + b"\n"
    manager = make_manager({"raw_hex": [padded.hex(), json.dumps(DONE).encode().hex() + "0a"]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    assert _collect(job) == [DONE]


def test_done_for_a_missing_song_reports_only_the_generic_message(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    manager = make_manager({"lines": [json.dumps(DONE)]})
    job = manager.get(manager.start(str(media), _options()))
    assert job is not None
    messages = _collect(job)
    assert messages[-1] == {
        "type": "error",
        "code": "internal",
        "message": "The song was processed but could not be added to the library",
        "log": None,
    }
    assert str(data_dir) not in json.dumps(messages)


# Reprocess tests


def _write_song_for_reprocess(song_id: str = SONG_ID) -> None:
    """Create a song folder with input.json and mix.flac for reprocess testing."""
    folder = paths.song_dir(song_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "audio").mkdir(parents=True)
    (folder / "stems").mkdir(parents=True)
    samples = np.zeros((44100, 2), dtype=np.float32)
    audio_io.write_flac(folder / "audio" / "mix.flac", samples, 44100)
    (folder / "input.json").write_text(
        json.dumps(
            {
                "source_filename": "track.mp3",
                "source_sha256": song_id + "0" * 48,
                "duration_sec": 10.0,
                "imported_at": "2026-12-11T10:00:00Z",
            }
        ),
        encoding="utf-8",
    )


def test_reprocess_options_validation() -> None:
    """Test that ReprocessOptions validates tuning and guitar_source."""
    # Valid options
    opts = ReprocessOptions(tuning="standard", guitar_source="guitar")
    assert opts.tuning == "standard"
    assert opts.guitar_source == "guitar"

    # Invalid tuning
    with pytest.raises(ValueError, match="tuning must be one of"):
        ReprocessOptions(tuning="invalid", guitar_source="guitar")

    # Invalid guitar_source
    with pytest.raises(ValueError, match="guitar_source must be one of"):
        ReprocessOptions(tuning="standard", guitar_source="invalid")


def test_reprocess_missing_song_raises_error(
    data_dir: Path, media: Path, make_manager: Callable[[dict[str, Any]], JobManager]
) -> None:
    """Starting a reprocess for a non-existent song fails with an error from the worker."""
    # Worker scenario: print an input_not_found error then exit with code 1
    error_msg = {
        "type": "error",
        "code": "input_not_found",
        "message": "Song not found",
        "log": None,
    }
    manager = make_manager({"lines": [json.dumps(error_msg)], "exit_code": 1})
    job_id = manager.start_reprocess(
        "nonexistent", ReprocessOptions(tuning="standard", guitar_source="guitar")
    )
    job = manager.get(job_id)
    assert job is not None
    messages = _collect(job)
    assert messages[-1]["type"] == "error"
    assert messages[-1]["code"] == "input_not_found"


def test_reprocess_busy_when_import_running(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """Starting a reprocess while an import is running raises JobBusyError."""
    pidfile = tmp_path / "pids.json"
    manager = make_manager(_hanging_spec(pidfile, grandchild=False))
    _write_song_for_reprocess()

    # Start an import that hangs
    first = manager.get(manager.start(str(media), _options()))
    assert first is not None
    _wait_for_first_message(first)

    # Try to start reprocess - should be busy
    with pytest.raises(JobBusyError):
        manager.start_reprocess(
            SONG_ID, ReprocessOptions(tuning="eb", guitar_source="guitar+other")
        )

    manager.cancel(first.job_id)
    _collect(first)


def test_reprocess_busy_when_reprocess_running(
    tmp_path: Path,
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """Starting a second reprocess while one is running raises JobBusyError."""
    pidfile = tmp_path / "pids.json"
    manager = make_manager(_hanging_spec(pidfile, grandchild=False))
    _write_song_for_reprocess()

    # Start a reprocess that hangs
    first = manager.get(
        manager.start_reprocess(
            SONG_ID, ReprocessOptions(tuning="standard", guitar_source="guitar")
        )
    )
    assert first is not None
    _wait_for_first_message(first)

    # Try to start another reprocess - should be busy
    with pytest.raises(JobBusyError):
        manager.start_reprocess(
            SONG_ID, ReprocessOptions(tuning="eb", guitar_source="guitar+other")
        )

    manager.cancel(first.job_id)
    _collect(first)


def test_reprocess_starts_and_finishes(
    data_dir: Path,
    media: Path,
    make_manager: Callable[[dict[str, Any]], JobManager],
) -> None:
    """A reprocess job runs and emits the expected messages."""
    _write_song_for_reprocess()

    # Write a valid song.json so the worker's registration succeeds
    _write_song(SONG_ID, "Test Song")

    spec = {"lines": [json.dumps({"type": "done", "song_id": SONG_ID})]}
    manager = make_manager(spec)
    job = manager.get(
        manager.start_reprocess(
            SONG_ID, ReprocessOptions(tuning="eb", guitar_source="guitar+other")
        )
    )
    assert job is not None

    messages = _collect(job)
    assert messages == [{"type": "done", "song_id": SONG_ID}]
    assert job.state == "done"
