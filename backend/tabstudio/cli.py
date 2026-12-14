"""Command-line interface of TabStudio, used by ``python -m tabstudio``.

``main`` takes the arguments and the pipeline runner as parameters, so tests can
run it with a fake pipeline. Output follows these rules:

- ``process --json-progress`` writes only the protocol JSON lines of plan.md
  section 4.5 to stdout. ``--print`` then writes the ASCII TAB to stderr, so that
  stdout stays valid JSON Lines.
- Human-readable progress, messages and errors go to stderr.
- Results of ``list``, ``show`` and ``rebuild-index`` go to stdout.

Exit codes: 0 success, 1 runtime or pipeline failure, 2 invalid arguments, and
130 when interrupted with Ctrl+C.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import sqlite3
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO, get_args

from tabstudio import __version__, library, paths
from tabstudio.ascii_tab import render_ascii
from tabstudio.beats import BeatSource
from tabstudio.pipeline import Emit, PipelineError, PipelineOptions, run_pipeline, run_reprocess
from tabstudio.song_model import TUNINGS, Song, load_song
from tabstudio.transcription import GuitarSource

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130

DEFAULT_TUNING = "standard"
DEFAULT_GUITAR_SOURCE = "auto"
DEFAULT_BEAT_SOURCE = "mix"

PipelineRunner = Callable[[Path | str, PipelineOptions, Emit], Song]

# errno values that mean the reader of stdout has gone (EINVAL is what Windows reports).
_CLOSED_PIPE_ERRNOS = frozenset({errno.EPIPE, errno.EINVAL})


class _StdoutClosed(BaseException):
    """Raised when stdout is closed while protocol lines are being written.

    It derives from BaseException so that ``run_pipeline``, which catches Exception
    and reports it as an error message, cannot swallow it.
    """


class _HumanProgress:
    """Write readable progress lines to stderr.

    A ``progress`` message is printed only when the stage reaches another 10 percent.
    Messages that carry nothing to show, such as ``progress`` within the same
    decile, are silent.
    """

    def __init__(self, stream: TextIO) -> None:
        """Store the stream that receives the lines."""
        self._stream = stream
        self._last_decile: dict[str, int] = {}

    def __call__(self, message: dict[str, Any]) -> None:
        """Format one protocol message and write it if it has a readable form."""
        line = self._format(message)
        if line is not None:
            self._stream.write(line + "\n")
            self._stream.flush()

    def _format(self, message: dict[str, Any]) -> str | None:
        """Return the readable form of ``message``, or None to print nothing."""
        kind = message.get("type")
        if kind == "stage":
            return self._format_stage(message)
        if kind == "progress":
            return self._format_progress(message)
        if kind == "done":
            return f"Done: song {message.get('song_id')}"
        if kind == "error":
            return f"Error ({message.get('code')}): {message.get('message')}"
        return None

    @staticmethod
    def _format_stage(message: dict[str, Any]) -> str:
        """Return the line for a ``stage`` message."""
        stage = message.get("stage")
        state = message.get("state")
        if state == "done":
            return f"{stage}: done in {float(message.get('seconds', 0.0)):.1f} s"
        if state == "skipped":
            return f"{stage}: skipped (cached)"
        return f"{stage}: started"

    def _format_progress(self, message: dict[str, Any]) -> str | None:
        """Return the line for a ``progress`` message, or None within the same decile."""
        stage = str(message.get("stage"))
        decile = min(10, max(0, int(float(message.get("fraction", 0.0)) * 10)))
        if decile <= self._last_decile.get(stage, -1):
            return None
        self._last_decile[stage] = decile
        return f"{stage}: {decile * 10}%"


def _json_emitter(stream: TextIO) -> Emit:
    """Return an emitter that writes each message as one JSON line to ``stream``.

    Each line is flushed at once. If the reader has closed the stream, ``_StdoutClosed``
    is raised instead of an OSError.
    """

    def emit(message: dict[str, Any]) -> None:
        line = json.dumps(message, ensure_ascii=False) + "\n"
        try:
            stream.write(line)
            stream.flush()
        except OSError as exc:
            if isinstance(exc, BrokenPipeError) or exc.errno in _CLOSED_PIPE_ERRNOS:
                raise _StdoutClosed from exc
            raise

    return emit


def _err(text: str) -> None:
    """Write one line of human-readable text to stderr."""
    sys.stderr.write(text + "\n")
    sys.stderr.flush()


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with all subcommands."""
    parser = argparse.ArgumentParser(
        prog="tabstudio", description="Turn an audio recording into a guitar tab."
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", metavar="command", required=True)

    process = commands.add_parser("process", help="process an audio file into a song")
    process.add_argument("input", help="audio file to process")
    process.add_argument(
        "--print",
        dest="print_tab",
        action="store_true",
        help="print the ASCII TAB after processing (stderr with --json-progress)",
    )
    process.add_argument(
        "--json-progress",
        action="store_true",
        help="emit the worker protocol as JSON lines on stdout",
    )
    process.add_argument(
        "--tuning",
        choices=tuple(TUNINGS),
        default=DEFAULT_TUNING,
        help="guitar tuning (default: %(default)s)",
    )
    process.add_argument(
        "--guitar-source",
        choices=get_args(GuitarSource),
        default=DEFAULT_GUITAR_SOURCE,
        help="stems used for guitar notes (default: %(default)s)",
    )
    process.add_argument(
        "--beat-source",
        choices=get_args(BeatSource),
        default=DEFAULT_BEAT_SOURCE,
        help="audio used for the beat grid (default: %(default)s)",
    )
    process.add_argument("--title", default=None, help="song title")
    process.add_argument("--artist", default="", help="artist name")
    process.add_argument(
        "--force", action="store_true", help="ignore cached stage outputs and run all stages"
    )

    commands.add_parser("list", help="list the songs in the library")

    show = commands.add_parser("show", help="print the ASCII TAB of a song")
    show.add_argument("song_id")

    delete = commands.add_parser("delete", help="delete a song from the library")
    delete.add_argument("song_id")
    delete.add_argument("--yes", action="store_true", help="delete without asking")

    commands.add_parser("rebuild-index", help="rebuild the library index from song folders")

    reprocess = commands.add_parser("reprocess", help="reprocess an existing song with new options")
    reprocess.add_argument("song_id", help="16-character song id")
    reprocess.add_argument(
        "--json-progress",
        action="store_true",
        help="emit the worker protocol as JSON lines on stdout",
    )
    reprocess.add_argument(
        "--tuning",
        choices=tuple(TUNINGS),
        default=DEFAULT_TUNING,
        help="guitar tuning (default: %(default)s)",
    )
    reprocess.add_argument(
        "--guitar-source",
        choices=get_args(GuitarSource),
        default=DEFAULT_GUITAR_SOURCE,
        help="stems used for guitar notes (default: %(default)s)",
    )
    reprocess.add_argument(
        "--force", action="store_true", help="ignore cached stage outputs and run all stages"
    )

    return parser


def _cmd_process(args: argparse.Namespace, pipeline: PipelineRunner) -> int:
    """Run the pipeline for one file and register the resulting song."""
    try:
        opts = PipelineOptions(
            tuning=args.tuning,
            guitar_source=args.guitar_source,
            beat_source=args.beat_source,
            title=args.title,
            artist=args.artist,
            force=args.force,
        )
    except ValueError as exc:
        _err(f"Invalid options: {exc}")
        return EXIT_USAGE

    emit: Emit
    if args.json_progress:
        emit = _json_emitter(sys.stdout)
    else:
        emit = _HumanProgress(sys.stderr)

    try:
        # Anything printed by third-party code during the run goes to stderr, so stdout
        # carries only the protocol lines.
        with contextlib.redirect_stdout(sys.stderr):
            song = pipeline(args.input, opts, emit)
    except PipelineError as exc:
        # The pipeline has already emitted the error message; only a short note remains.
        location = f" Log: {exc.log_path}" if exc.log_path is not None else ""
        _err(f"Processing failed ({exc.code}).{location}")
        return EXIT_FAILURE

    try:
        library.register(song)
    except (OSError, sqlite3.Error) as exc:
        _err(f"Song was processed but could not be added to the library: {exc}")
        return EXIT_FAILURE

    if args.print_tab:
        tab_stream = sys.stderr if args.json_progress else sys.stdout
        tab_stream.write(render_ascii(song))
        tab_stream.flush()
    return EXIT_OK


def _cmd_list() -> int:
    """Print one line per indexed song: id, artist and title."""
    rows = library.list_songs()
    if not rows:
        _err("No songs in the library.")
        return EXIT_OK
    lines = [f"{row['id']}\t{row['artist']}\t{row['title']}" for row in rows]
    sys.stdout.write("\n".join(lines) + "\n")
    return EXIT_OK


def _cmd_show(args: argparse.Namespace) -> int:
    """Print the ASCII TAB of one song."""
    try:
        row = library.get(args.song_id)
    except ValueError as exc:
        _err(str(exc))
        return EXIT_USAGE
    if row is None:
        _err(f"Song not found: {args.song_id}")
        return EXIT_FAILURE
    try:
        song = load_song(paths.song_dir(args.song_id) / "song.json")
        text = render_ascii(song)
    except (OSError, ValueError) as exc:
        _err(f"Cannot read song {args.song_id}: {exc}")
        return EXIT_FAILURE
    sys.stdout.write(text)
    return EXIT_OK


def _confirm(question: str) -> bool:
    """Ask a yes/no question on stderr and read the answer from stdin."""
    sys.stderr.write(question)
    sys.stderr.flush()
    answer = sys.stdin.readline()
    return answer.strip().lower() in {"y", "yes"}


def _stdin_is_interactive() -> bool:
    """Return True if stdin is a terminal that can answer a question."""
    stdin = sys.stdin
    return stdin is not None and stdin.isatty()


def _cmd_delete(args: argparse.Namespace) -> int:
    """Delete one song after confirmation, unless ``--yes`` is given."""
    try:
        row = library.get(args.song_id)
        folder_exists = paths.song_dir(args.song_id).is_dir()
    except ValueError as exc:
        _err(str(exc))
        return EXIT_USAGE
    if row is None and not folder_exists:
        _err(f"Song not found: {args.song_id}")
        return EXIT_FAILURE

    title = row["title"] if row is not None else args.song_id
    if not args.yes:
        if not _stdin_is_interactive():
            _err("Refusing to delete without --yes when not running interactively.")
            return EXIT_FAILURE
        if not _confirm(f"Delete '{title}' ({args.song_id})? This cannot be undone. [y/N] "):
            _err("Not deleted.")
            return EXIT_FAILURE

    library.delete(args.song_id)
    _err(f"Deleted '{title}'.")
    return EXIT_OK


def _cmd_rebuild_index() -> int:
    """Rebuild the library index and print how many songs it holds."""
    count = library.rebuild_index()
    sys.stdout.write(f"{count} songs indexed\n")
    return EXIT_OK


def _cmd_reprocess(args: argparse.Namespace, pipeline: PipelineRunner) -> int:
    """Reprocess an existing song with new options."""
    try:
        opts = PipelineOptions(
            tuning=args.tuning,
            guitar_source=args.guitar_source,
            beat_source="mix",  # preserved from original song
            title=None,  # preserved from original song
            artist="",  # preserved from original song
            force=args.force,
        )
    except ValueError as exc:
        _err(f"Invalid options: {exc}")
        return EXIT_USAGE

    emit: Emit
    if args.json_progress:
        emit = _json_emitter(sys.stdout)
    else:
        emit = _HumanProgress(sys.stderr)

    try:
        # Use run_reprocess which takes a song_id instead of an input file
        with contextlib.redirect_stdout(sys.stderr):
            song = run_reprocess(args.song_id, opts, emit)
    except PipelineError as exc:
        location = f" Log: {exc.log_path}" if exc.log_path is not None else ""
        _err(f"Reprocess failed ({exc.code}).{location}")
        return EXIT_FAILURE

    try:
        library.register(song)
    except (OSError, sqlite3.Error) as exc:
        _err(f"Song was processed but could not be added to the library: {exc}")
        return EXIT_FAILURE

    return EXIT_OK


def _dispatch(argv: Sequence[str] | None, pipeline: PipelineRunner) -> int:
    """Parse the arguments and run the chosen subcommand."""
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        # argparse exits for --help, --version (0) and invalid arguments (2).
        return exc.code if isinstance(exc.code, int) else EXIT_OK

    if args.command == "process":
        return _cmd_process(args, pipeline)
    if args.command == "list":
        return _cmd_list()
    if args.command == "show":
        return _cmd_show(args)
    if args.command == "delete":
        return _cmd_delete(args)
    if args.command == "reprocess":
        return _cmd_reprocess(args, pipeline)
    return _cmd_rebuild_index()


def _configure_streams() -> None:
    """Make stdout and stderr UTF-8, so Romanian titles survive redirection on Windows."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            # newline="\n" keeps JSON lines ending in LF on Windows.
            with contextlib.suppress(ValueError, OSError):
                reconfigure(encoding="utf-8", errors="replace", newline="\n")


def _silence_stdout() -> None:
    """Point stdout at the null device, so the interpreter does not fail on a closed pipe."""
    with contextlib.suppress(OSError, ValueError, AttributeError):
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())


def main(argv: Sequence[str] | None = None, *, pipeline: PipelineRunner = run_pipeline) -> int:
    """Run the command line and return the process exit code.

    Args:
        argv: The arguments without the program name. Defaults to ``sys.argv[1:]``.
        pipeline: The function that runs the pipeline. Tests pass a fake.

    Returns:
        0 on success, 1 on a runtime or pipeline failure, 2 on invalid arguments,
        and 130 when interrupted.
    """
    _configure_streams()
    try:
        return _dispatch(argv, pipeline)
    except KeyboardInterrupt:
        _err("Interrupted.")
        return EXIT_INTERRUPTED
    except (_StdoutClosed, BrokenPipeError):
        _silence_stdout()
        return EXIT_FAILURE
