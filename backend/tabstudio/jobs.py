"""Import jobs: run the worker process, keep its messages and register the finished song.

``JobManager`` runs at most one import at a time. Each job starts the worker (the CLI
command ``process --json-progress``) as a subprocess, reads its stdout line by line and
stores the protocol messages of plan.md section 4.5 in an in-memory log. Subscribers
read that log from any index, so a late subscriber gets the whole history first.

The terminal message (``done``, ``error`` or ``cancelled``) is published only after the
worker process has exited. A ``done`` message is accepted only when the worker exits
with code 0; then the song is registered in the library before the message is shown,
so a client that reacts to ``done`` already finds the song in the list.

Cancelling kills the whole process tree. The stage cache stays on disk, so a restarted
import continues from the last finished stage.

On Windows the worker is placed in a Job Object with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
so that closing the job handle kills the entire process tree including grandchildren.
On POSIX the worker runs in a new process group (start_new_session=True) and the group
is killed with SIGKILL.

Synchronization: all public methods of ``JobManager`` and ``library.delete`` use
``library._LOCK`` (an ``RLock``). This single lock covers:
  - ``JobManager.is_busy()`` / ``start()`` / ``start_reprocess()`` / ``cancel()`` / ``shutdown()``
  - ``library.delete()`` (called from ``_delete_song``)
Using an RLock allows re-entrancy (e.g. ``_delete_song`` holds the lock while calling
``library.delete`` which also acquires it). It also prevents a race where a DELETE
arrives during an import: the lock serializes the busy check and the folder removal
with the job start, so either the delete sees the job as busy (409) or the job sees
the song as missing (JobBusyError on next start).
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any, cast, get_args

from tabstudio import library, paths, song_model
from tabstudio.beats import BeatSource
from tabstudio.song_model import TUNINGS
from tabstudio.transcription import GuitarSource

logger = logging.getLogger(__name__)

# Lazy import of Windows Job Object support (only on Windows, never at import time on POSIX)
if sys.platform == "win32":
    from tabstudio import winjob
else:
    winjob = None  # type: ignore[assignment]

RUNNING = "running"
DONE = "done"
FAILED = "failed"
CANCELLED = "cancelled"

MAX_JOBS_KEPT = 20
MAX_TEXT_LENGTH = 200
WORKER_EXE_NAME = "tabstudio-worker.exe"

_CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_TASKKILL_TIMEOUT_SEC = 15.0
_KILL_WAIT_SEC = 10.0
_STDOUT_GRACE_SEC = 5.0
# Seconds a worker may keep running after it has printed done or error. Tests lower it.
_TERMINAL_EXIT_GRACE_SEC = 30.0
_EXIT_POLL_SEC = 0.1
# Longest stdout line accepted; longer lines are logged, skipped and never buffered whole.
_MAX_LINE_BYTES = 1024 * 1024

WorkerCommand = Callable[[list[str]], list[str]]
"""Maps the worker arguments (``["process", ...]``) to the full command line."""


class JobBusyError(RuntimeError):
    """Raised when an import is requested while another import is still running."""


def default_worker_command(args: list[str]) -> list[str]:
    """Return the command line of the worker for ``args``.

    In a frozen build the worker is ``tabstudio-worker.exe`` next to the application
    executable. In development it is the interpreter running ``python -m tabstudio``.
    """
    if paths.is_frozen():
        return [str(paths.app_dir() / WORKER_EXE_NAME), *args]
    return [sys.executable, "-m", "tabstudio", *args]


def _check_text(name: str, value: object) -> str:
    """Return ``value`` if it is a short plain text without control characters.

    Raises:
        ValueError: If the value is not a string, is too long, contains control
            characters, or is not valid UTF-8 text.
    """
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if len(value) > MAX_TEXT_LENGTH:
        raise ValueError(f"{name} must be at most {MAX_TEXT_LENGTH} characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{name} must not contain control characters")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError(f"{name} must be valid text") from exc
    return value


@dataclass(frozen=True)
class ImportOptions:
    """The options of one import, validated before any process starts.

    Attributes:
        tuning: A tuning name from ``song_model.TUNINGS``.
        guitar_source: ``"auto"``, ``"guitar"``, ``"guitar+other"``, ``"melodic"`` or ``"mix"``.
        beat_source: ``"mix"`` or ``"drums"``.
        title: Optional song title; None lets the worker use the file name.
        artist: Optional artist name; empty by default.

    Raises:
        ValueError: If an option is outside its allowed set or a text is invalid.
    """

    tuning: str
    guitar_source: str
    beat_source: str = "mix"
    title: str | None = None
    artist: str = ""

    def __post_init__(self) -> None:
        """Check every option against its allowed set and the text rules."""
        if not isinstance(self.tuning, str) or self.tuning not in TUNINGS:
            raise ValueError(f"tuning must be one of: {', '.join(TUNINGS)}")
        if self.guitar_source not in get_args(GuitarSource):
            raise ValueError(f"guitar_source must be one of: {', '.join(get_args(GuitarSource))}")
        if self.beat_source not in get_args(BeatSource):
            raise ValueError(f"beat_source must be one of: {', '.join(get_args(BeatSource))}")
        if self.title is not None and not _check_text("title", self.title).strip():
            raise ValueError("title must not be blank")
        _check_text("artist", self.artist)


@dataclass(frozen=True)
class ReprocessOptions:
    """The options for reprocessing an existing song.

    Only tuning and guitar_source can be changed; beat_source, title, and artist
    are preserved from the original song.
    """

    tuning: str
    guitar_source: str

    def __post_init__(self) -> None:
        """Validate the options."""
        if not isinstance(self.tuning, str) or self.tuning not in TUNINGS:
            raise ValueError(f"tuning must be one of: {', '.join(TUNINGS)}")
        if self.guitar_source not in get_args(GuitarSource):
            raise ValueError(f"guitar_source must be one of: {', '.join(get_args(GuitarSource))}")


def validated_source(path: object) -> Path:
    """Return ``path`` as an absolute path to an existing regular file.

    Only the file status is read; the file content is not touched. UNC and device paths
    (anything starting with two backslashes or two slashes, such as ``\\\\server\\share``,
    ``\\\\?\\`` or ``\\\\.\\``) are refused, so the worker never reaches the network or a
    device name.

    Raises:
        TypeError: If the path is not a string.
        ValueError: If the path is empty, contains NUL, is relative, is a UNC or device
            path, or does not name an existing file.
    """
    if not isinstance(path, str):
        raise TypeError("path must be a string")
    if not path or "\x00" in path:
        raise ValueError("path must be a non-empty string")
    if path.startswith(("\\\\", "//")):
        raise ValueError("UNC and device paths are not allowed")
    candidate = Path(path)
    if not candidate.is_absolute():
        raise ValueError("path must be absolute")
    try:
        is_file = candidate.is_file()
    except OSError as exc:
        raise ValueError(f"path cannot be read: {exc}") from exc
    if not is_file:
        raise ValueError("path does not exist or is not a file")
    return candidate


def _worker_args(source: Path, options: ImportOptions) -> list[str]:
    """Return the worker arguments. Options use ``--name=value`` so no value is read as a flag.

    The input path follows ``--``, so a file name that starts with a dash is still a path.
    """
    args = [
        "process",
        "--json-progress",
        f"--tuning={options.tuning}",
        f"--guitar-source={options.guitar_source}",
        f"--beat-source={options.beat_source}",
        f"--artist={options.artist}",
    ]
    if options.title is not None:
        args.append(f"--title={options.title}")
    args.extend(["--", str(source)])
    return args


def _reprocess_worker_args(song_id: str, options: ReprocessOptions) -> list[str]:
    """Return the worker arguments for reprocessing an existing song."""
    args = [
        "reprocess",
        "--json-progress",
        f"--tuning={options.tuning}",
        f"--guitar-source={options.guitar_source}",
        "--",
        song_id,
    ]
    return args


def _parse_message(raw: bytes) -> dict[str, Any] | None:
    """Return the protocol object of one stdout line, or None if it is not usable.

    ``cancelled`` is reserved for the server, so a worker that prints it is ignored.
    """
    text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
    if not text.strip():
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("type"), str):
        return None
    if data["type"] == CANCELLED:
        return None
    return data


def _internal_error(message: str) -> dict[str, Any]:
    """Return an ``error`` message with the ``internal`` code and no log path."""
    return {"type": "error", "code": "internal", "message": message, "log": None}


def _register_song(song_id: str) -> None:
    """Read ``song.json`` of a finished song and add it to the library index.

    The registration is idempotent: the CLI registers the same song too.

    Raises:
        ValueError, TypeError: If the id is invalid or ``song.json`` does not match it.
        OSError, sqlite3.Error: If the file or the index cannot be read or written.
    """
    folder = paths.song_dir(song_id)
    song = song_model.load_song(folder / "song.json")
    if song.song_id != song_id:
        raise ValueError("song.json belongs to another song")
    library.register(song)


def _kill_process_tree(proc: subprocess.Popen[bytes]) -> None:
    """Kill ``proc`` and every process it started, then wait for it to exit.

    On Windows the process is assigned to a Job Object with
    JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE when the job starts. Closing the job handle
    (which happens here) kills the entire tree including grandchildren. If the process
    already exited, assigning it to the job is a no-op and closing the handle is safe.
    On POSIX the whole process group is killed with SIGKILL, which also reaches
    children that outlived their leader.
    """
    if sys.platform == "win32" and winjob is not None:
        if proc.poll() is None:
            with contextlib.suppress(OSError):
                job = winjob.WinJob()
                job.assign_process(proc.pid)
                job.close()
        else:
            # Process already exited; on Windows a Job Object cannot reach children
            # of a process that has already exited. This is acceptable because the
            # real worker's children exit with it. We still try to clean up the handle.
            with contextlib.suppress(OSError):
                job = winjob.WinJob()
                job.assign_process(proc.pid)
                job.close()
    else:
        with contextlib.suppress(OSError):
            os.killpg(proc.pid, signal.SIGKILL)
    if proc.poll() is None:
        with contextlib.suppress(OSError):
            proc.kill()
    try:
        proc.wait(timeout=_KILL_WAIT_SEC)
    except subprocess.TimeoutExpired:
        logger.error("Worker process %s did not exit after being killed", proc.pid)


def _close_pipes(process: subprocess.Popen[bytes]) -> None:
    """Close the stdout and stderr pipes of a process that will not be read."""
    for stream in (process.stdout, process.stderr):
        if stream is not None:
            with contextlib.suppress(OSError):
                stream.close()


def _skip_to_newline(stream: IO[bytes]) -> None:
    """Read and discard bytes up to and including the next newline, in bounded chunks."""
    while True:
        chunk = stream.readline(_MAX_LINE_BYTES)
        if not chunk or chunk.endswith(b"\n"):
            return


def _drain_stderr(job_id: str, stream: IO[bytes]) -> None:
    """Log every stderr line of the worker, so the pipe never fills up and blocks it."""
    try:
        for raw in stream:
            text = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if text:
                logger.info("worker %s: %s", job_id, text)
    except (OSError, ValueError):
        logger.debug("Stderr of worker %s closed", job_id)


class ImportJob:
    """One import: its process, its message log and its final state.

    Messages are only appended, never removed, so any subscriber can replay them from
    index 0. A job is finished once its terminal message is in the log.

    On Windows, a WinJob handle is created when the worker process is attached and
    closed when the job is cancelled or finishes, which kills the entire process tree.
    """

    def __init__(self, job_id: str, on_finish: Callable[[ImportJob], None]) -> None:
        """Create a running job with an empty message log."""
        self.job_id = job_id
        self._on_finish = on_finish
        self._cond = threading.Condition()
        self._messages: list[dict[str, Any]] = []
        self._state = RUNNING
        self._process: subprocess.Popen[bytes] | None = None
        self._cancel_requested = False
        self._winjob = None  # type: ignore[assignment]  # WinJob handle on Windows

    @property
    def state(self) -> str:
        """Return ``running``, ``done``, ``failed`` or ``cancelled``."""
        with self._cond:
            return self._state

    @property
    def cancel_requested(self) -> bool:
        """Return True once a cancel has been requested for this job."""
        with self._cond:
            return self._cancel_requested

    def publish(self, message: dict[str, Any]) -> None:
        """Append a non-terminal message, unless the job has already finished."""
        with self._cond:
            if self._state != RUNNING:
                return
            self._messages.append(message)
            self._cond.notify_all()

    def wait_messages(self, index: int, timeout: float) -> tuple[list[dict[str, Any]], bool]:
        """Wait until there are messages from ``index`` on, or the job finishes.

        Args:
            index: The number of messages the caller has already read.
            timeout: The longest time to wait, in seconds.

        Returns:
            The messages from ``index`` on (copies), and whether the job has finished.
            The list may be empty if the timeout passed first.
        """
        with self._cond:
            self._cond.wait_for(
                lambda: len(self._messages) > index or self._state != RUNNING, timeout
            )
            batch = [dict(message) for message in self._messages[index:]]
            return batch, self._state != RUNNING

    def attach(self, process: subprocess.Popen[bytes]) -> bool:
        """Record the worker process. Returns False, after killing it, if already cancelled."""
        with self._cond:
            if self._state == RUNNING and not self._cancel_requested:
                self._process = process
                # On Windows, create a Job Object and assign the process to it.
                # Closing the job handle (in cancel/finish) will kill the whole tree.
                if sys.platform == "win32" and winjob is not None:
                    self._winjob = winjob.WinJob()
                    self._winjob.assign_process(process.pid)
                return True
        _kill_process_tree(process)
        _close_pipes(process)
        return False

    def cancel(self) -> None:
        """Kill the worker tree, then publish ``cancelled``. Does nothing once finished."""
        with self._cond:
            if self._state != RUNNING or self._cancel_requested:
                return
            self._cancel_requested = True
            process = self._process
            winjob_handle = self._winjob
            self._winjob = None
        if winjob_handle is not None:
            # On Windows, closing the Job Object handle kills the entire tree.
            winjob_handle.close()
        elif process is not None:
            # POSIX fallback (or Windows if WinJob creation failed)
            _kill_process_tree(process)
        self.finish({"type": CANCELLED}, CANCELLED)

    def finish(self, message: dict[str, Any], state: str) -> None:
        """Publish the terminal message and set the final state, once.

        The manager is told first that the job is over, so a new import can start as
        soon as a subscriber sees the terminal message.
        """
        self._on_finish(self)
        with self._cond:
            if self._state != RUNNING:
                return
            self._state = state
            self._messages.append(message)
            self._cond.notify_all()
        # Close the WinJob handle if still open (normal completion or error).
        # On Windows this drops the Job Object; the worker has already exited.
        if self._winjob is not None:
            self._winjob.close()
            self._winjob = None


class JobManager:
    """Run imports one at a time and keep the most recent jobs for subscribers.

    All public methods are synchronized using ``library._LOCK`` (an RLock), which is
    also used by ``library.delete`` and ``library.update``. This ensures that a DELETE
    request and a job start/import/reprocess/cancel are mutually exclusive, preventing
    a race where a song is deleted while a job is running on it (or vice versa).

    The RLock allows re-entrancy (e.g. ``_delete_song`` holds the lock while calling
    ``library.delete`` which also acquires it).
    """

    def __init__(self, worker_command: WorkerCommand | None = None) -> None:
        """Create an idle manager.

        Args:
            worker_command: Builds the command line from the worker arguments. Defaults to
                ``default_worker_command``; tests pass a fake worker.
        """
        self._worker_command = worker_command or default_worker_command
        self._jobs: dict[str, ImportJob] = {}
        self._active: ImportJob | None = None

    def start(self, path: object, options: ImportOptions) -> str:
        """Start an import and return its job id.

        Raises:
            ValueError: If the path is not an existing file. Nothing is started.
            JobBusyError: If another import is still running.
        """
        source = validated_source(path)
        args = _worker_args(source, options)
        return self._start_job(args, "import")

    def start_reprocess(self, song_id: str, options: ReprocessOptions) -> str:
        """Start a reprocess of an existing song and return its job id.

        The caller must ensure the song directory exists.

        Raises:
            JobBusyError: If another import/reprocess is already running.
        """
        args = _reprocess_worker_args(song_id, options)
        return self._start_job(args, "reprocess")

    def _start_job(self, args: list[str], kind: str) -> str:
        """Start a worker process with the given args and return the job id.

        Args:
            args: The command-line arguments for the worker.
            kind: Either "import" or "reprocess", used in error messages.

        Raises:
            JobBusyError: If another job is already running.
        """
        job = ImportJob(uuid.uuid4().hex, on_finish=self._release)
        with library._LOCK:
            if self._active is not None:
                raise JobBusyError("An import is already running")
            self._active = job
            self._jobs[job.job_id] = job
            self._prune_locked()
        try:
            process = subprocess.Popen(
                self._worker_command(args),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=_CREATE_NO_WINDOW,
                start_new_session=sys.platform != "win32",
            )
        except OSError as exc:
            logger.error("Cannot start the worker for job %s: %s", job.job_id, exc)
            job.finish(_internal_error(f"Cannot start the worker: {exc}"), FAILED)
            return job.job_id
        except BaseException:
            # Any other failure must not leave the single import slot occupied.
            logger.exception("Cannot start the worker for job %s", job.job_id)
            job.finish(_internal_error(f"The {kind} could not be started"), FAILED)
            raise
        if not job.attach(process):
            return job.job_id
        try:
            self._start_threads(job, process)
        except BaseException:
            job.cancel()
            raise
        return job.job_id

    def _start_threads(self, job: ImportJob, process: subprocess.Popen[bytes]) -> None:
        """Start the reader, supervisor and stderr threads of an attached worker."""
        stdout = cast(IO[bytes], process.stdout)
        stderr = cast(IO[bytes], process.stderr)
        terminal: dict[str, dict[str, Any]] = {}
        reader = threading.Thread(
            target=self._read_stdout,
            args=(job, stdout, terminal),
            name="import-stdout",
            daemon=True,
        )
        threading.Thread(
            target=self._supervise,
            args=(job, process, reader, terminal),
            name="import-supervisor",
            daemon=True,
        ).start()
        threading.Thread(
            target=_drain_stderr, args=(job.job_id, stderr), name="import-stderr", daemon=True
        ).start()
        reader.start()

    def is_busy(self) -> bool:
        """Return True while an import is running."""
        with library._LOCK:
            return self._active is not None

    def get(self, job_id: str) -> ImportJob | None:
        """Return the job with ``job_id``, or None if it is unknown or was pruned."""
        with library._LOCK:
            return self._jobs.get(job_id)

    def cancel(self, job_id: str) -> bool:
        """Cancel a job. Returns False if the id is unknown."""
        with library._LOCK:
            job = self._jobs.get(job_id)
        if job is None:
            return False
        job.cancel()
        return True

    def shutdown(self) -> None:
        """Cancel the running import, if any, so no worker outlives the server."""
        with library._LOCK:
            job = self._active
        if job is not None:
            job.cancel()

    def _release(self, job: ImportJob) -> None:
        """Free the single import slot if ``job`` holds it."""
        with library._LOCK:
            if self._active is job:
                self._active = None

    def _prune_locked(self) -> None:
        """Forget the oldest finished jobs beyond ``MAX_JOBS_KEPT``. Lock must be held."""
        while len(self._jobs) > MAX_JOBS_KEPT:
            finished = next((jid for jid, job in self._jobs.items() if job.state != RUNNING), None)
            if finished is None:
                break
            del self._jobs[finished]

    @staticmethod
    def _read_stdout(
        job: ImportJob, stdout: IO[bytes], terminal: dict[str, dict[str, Any]]
    ) -> None:
        """Publish the protocol messages of the worker and keep its first done or error message.

        A ``done`` or ``error`` message is held back until the worker has exited, so that
        the song is registered before subscribers see the end of the stream. A line longer
        than ``_MAX_LINE_BYTES`` is logged and skipped up to its newline.
        """
        try:
            while True:
                raw = stdout.readline(_MAX_LINE_BYTES)
                if not raw:
                    break
                if not raw.endswith(b"\n") and len(raw) >= _MAX_LINE_BYTES:
                    logger.warning("Skipping an oversized stdout line from worker %s", job.job_id)
                    _skip_to_newline(stdout)
                    continue
                message = _parse_message(raw)
                if message is None:
                    logger.warning("Ignoring a non-protocol line from worker %s", job.job_id)
                    continue
                if message["type"] in (DONE, "error"):
                    terminal.setdefault("message", message)
                    continue
                job.publish(message)
        except (OSError, ValueError) as exc:
            logger.warning("Stdout of worker %s ended with an error: %s", job.job_id, exc)

    def _supervise(
        self,
        job: ImportJob,
        process: subprocess.Popen[bytes],
        reader: threading.Thread,
        terminal: dict[str, dict[str, Any]],
    ) -> None:
        """Wait for the worker to exit, then publish the terminal message.

        A worker that has printed done or error but does not exit is killed after
        ``_TERMINAL_EXIT_GRACE_SEC``, and the pending message is used. A grandchild that
        keeps the stdout pipe open cannot block the job either: after the worker exits, the
        reader gets a short grace period, then the process tree is killed (see
        ``_kill_process_tree`` for the Windows limitation) and the job ends.
        """
        return_code, killed_after_terminal = self._wait_for_exit(job, process, terminal)
        reader.join(_STDOUT_GRACE_SEC)
        if reader.is_alive():
            logger.warning("Stdout of worker %s stayed open after the worker exited", job.job_id)
            _kill_process_tree(process)
        if job.cancel_requested:
            return
        pending = terminal.get("message")
        if killed_after_terminal and pending is not None and pending["type"] == DONE:
            return_code = 0
        state, final = self._conclude(job, pending, return_code)
        job.finish(final, state)

    @staticmethod
    def _wait_for_exit(
        job: ImportJob, process: subprocess.Popen[bytes], terminal: dict[str, dict[str, Any]]
    ) -> tuple[int, bool]:
        """Wait for the worker to exit; kill it if it lingers after a terminal message.

        Returns:
            The exit code, and whether the worker had to be killed after its terminal message.
        """
        started: float | None = None
        while True:
            try:
                return process.wait(timeout=_EXIT_POLL_SEC), False
            except subprocess.TimeoutExpired:
                pass
            if "message" in terminal and started is None:
                started = time.monotonic()
            if started is not None and time.monotonic() - started >= _TERMINAL_EXIT_GRACE_SEC:
                logger.warning(
                    "Worker %s kept running after its final message; killing it", job.job_id
                )
                _kill_process_tree(process)
                return process.wait(), True

    @staticmethod
    def _conclude(
        job: ImportJob, pending: dict[str, Any] | None, return_code: int
    ) -> tuple[str, dict[str, Any]]:
        """Return the final state and terminal message of a worker that has exited.

        Raises nothing: every failure becomes a message.
        """
        if pending is not None and pending["type"] == DONE and return_code == 0:
            song_id = pending.get("song_id")
            try:
                _register_song(song_id)  # type: ignore[arg-type]
            except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error) as exc:
                logger.error("Song %s of job %s was not registered: %s", song_id, job.job_id, exc)
                message = "The song was processed but could not be added to the library"
                return FAILED, _internal_error(message)
            return DONE, pending
        if pending is not None and pending["type"] == "error":
            logger.error("Worker of job %s reported %s", job.job_id, pending.get("code"))
            return FAILED, pending
        message = f"The worker exited with code {return_code} without finishing"
        logger.error("Job %s: %s", job.job_id, message)
        return FAILED, _internal_error(message)


__all__ = [
    "CANCELLED",
    "DONE",
    "FAILED",
    "RUNNING",
    "ImportJob",
    "ImportOptions",
    "JobBusyError",
    "JobManager",
    "ReprocessOptions",
    "default_worker_command",
    "validated_source",
]
