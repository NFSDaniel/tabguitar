"""SQLite index of the song library, rebuildable from the song folders.

Each song folder holds a ``song.json`` that is the source of truth. The
``library.db`` file in the data directory only caches the fields the song list
needs. The playback position and speed live in the index *and* in a per-song
``playback.json`` file, so deleting ``library.db`` and rebuilding loses nothing.
A corrupt or unreadable ``playback.json`` falls back to the defaults (0 s, 1x)
and never raises.

Write operations run under one module-level lock, so threads of this process
never interleave a song.json read-modify-write or a rebuild with other writes.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import math
import os
import shutil
import sqlite3
import tempfile
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from tabstudio import paths, song_model
from tabstudio.song_model import Song

UPDATABLE_FIELDS = frozenset({"title", "artist", "last_position_sec", "last_speed"})

# Upper bounds that keep absurd values (for example 10**30) out of the index.
MAX_POSITION_SEC = 10_000_000.0
MAX_SPEED = 16.0

_LOCK = threading.RLock()
_BUSY_TIMEOUT_SEC = 30.0
logger = logging.getLogger(__name__)

# A song folder is renamed to this suffix before it is removed, so a removal that fails
# half way never leaves a folder that looks like a song. rebuild_index purges leftovers.
TRASH_SUFFIX = ".deleting"

# Per-song playback state file (position + speed). Written atomically.
PLAYBACK_FILE = "playback.json"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS songs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    artist TEXT NOT NULL,
    duration_sec REAL NOT NULL,
    created_at TEXT NOT NULL,
    tuning TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    last_position_sec REAL NOT NULL DEFAULT 0,
    last_speed REAL NOT NULL DEFAULT 1
)
"""

_UPSERT = """
INSERT INTO songs (id, title, artist, duration_sec, created_at, tuning, source_filename)
VALUES (:id, :title, :artist, :duration_sec, :created_at, :tuning, :source_filename)
ON CONFLICT(id) DO UPDATE SET
    title = excluded.title,
    artist = excluded.artist,
    duration_sec = excluded.duration_sec,
    created_at = excluded.created_at,
    tuning = excluded.tuning,
    source_filename = excluded.source_filename
"""

_INSERT_WITH_STATE = """
INSERT INTO songs (id, title, artist, duration_sec, created_at, tuning, source_filename,
                   last_position_sec, last_speed)
VALUES (:id, :title, :artist, :duration_sec, :created_at, :tuning, :source_filename,
        :last_position_sec, :last_speed)
"""

# None means "leave unchanged"; none of the updatable columns accept NULL.
_UPDATE = """
UPDATE songs SET
    title = COALESCE(:title, title),
    artist = COALESCE(:artist, artist),
    last_position_sec = COALESCE(:last_position_sec, last_position_sec),
    last_speed = COALESCE(:last_speed, last_speed)
WHERE id = :id
"""

_SEARCH = """
SELECT * FROM songs
WHERE :needle IS NULL
   OR instr(tabstudio_fold(title), :needle) > 0
   OR instr(tabstudio_fold(artist), :needle) > 0
ORDER BY created_at DESC, id
"""


def _fold(value: str | None) -> str | None:
    """Return the casefolded text, so matching ignores case for non-ASCII too."""
    return None if value is None else value.casefold()


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    """Open the library database, create its schema and commit on success."""
    path = paths.db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=_BUSY_TIMEOUT_SEC)
    try:
        conn.row_factory = sqlite3.Row
        conn.create_function("tabstudio_fold", 1, _fold, deterministic=True)
        with conn:
            conn.execute(_SCHEMA)
            yield conn
    finally:
        conn.close()


def _validated_id(song_id: str) -> str:
    """Return ``song_id`` unchanged if it names a valid song folder.

    Raises:
        ValueError: If the id could escape the library folder or is malformed.
    """
    paths.song_dir(song_id)
    return song_id


def _is_storable_text(value: str) -> bool:
    """Return True if ``value`` can be stored and bound as UTF-8 text."""
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _row_from_song(song: Song) -> dict[str, Any]:
    """Return the index columns that describe ``song``."""
    return {
        "id": song.song_id,
        "title": song.meta.title,
        "artist": song.meta.artist,
        "duration_sec": float(song.meta.duration_sec),
        "created_at": song.meta.created_at,
        "tuning": song.tuning.name,
        "source_filename": song.meta.source_filename,
    }


def _as_number(key: str, value: Any) -> float:
    """Return ``value`` as a finite float, rejecting bools and non-numbers.

    Raises:
        TypeError: If the value is not an int or float (bools are rejected).
        ValueError: If the value is NaN, infinite or too large for a float.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{key} must be a number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{key} is too large") from exc
    if not math.isfinite(number):
        raise ValueError(f"{key} must be finite")
    return number


def _check_values(fields: dict[str, Any]) -> dict[str, Any]:
    """Validate updatable fields and return them with numbers converted to floats.

    Raises:
        TypeError: If a value has the wrong type.
        ValueError: If a value is out of range or cannot be stored.
    """
    checked: dict[str, Any] = {}
    for key in ("title", "artist"):
        if key in fields:
            value = fields[key]
            if not isinstance(value, str):
                raise TypeError(f"{key} must be a string")
            if not value.strip():
                raise ValueError(f"{key} must not be empty")
            if not _is_storable_text(value):
                raise ValueError(f"{key} must be valid text")
            checked[key] = value
    if "last_position_sec" in fields:
        position = _as_number("last_position_sec", fields["last_position_sec"])
        if not 0 <= position <= MAX_POSITION_SEC:
            raise ValueError(f"last_position_sec must be between 0 and {MAX_POSITION_SEC:g}")
        checked["last_position_sec"] = position
    if "last_speed" in fields:
        speed = _as_number("last_speed", fields["last_speed"])
        if not 0 < speed <= MAX_SPEED:
            raise ValueError(f"last_speed must be above 0 and at most {MAX_SPEED:g}")
        checked["last_speed"] = speed
    return checked


def _write_meta_to_song_json(song_id: str, changes: dict[str, str]) -> None:
    """Store title or artist changes in ``song.json`` so a rebuild keeps them."""
    manifest = paths.song_dir(song_id) / "song.json"
    if not manifest.is_file():
        return
    song = song_model.load_song(manifest)
    meta = dataclasses.replace(song.meta, **changes)
    song_model.save_song(dataclasses.replace(song, meta=meta), manifest)


def _playback_path(song_id: str) -> Path:
    """Return the path to the playback.json file for a song."""
    return paths.song_dir(song_id) / PLAYBACK_FILE


def _read_playback(song_id: str) -> tuple[float, float]:
    """Read playback position and speed from ``playback.json``.

    Returns (0.0, 1.0) if the file is missing, unreadable, corrupt, or contains
    invalid values. Never raises.
    """
    path = _playback_path(song_id)
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return 0.0, 1.0
    try:
        position = float(data.get("last_position_sec", 0))
        speed = float(data.get("last_speed", 1))
    except (TypeError, ValueError):
        return 0.0, 1.0
    if not (0 <= position <= MAX_POSITION_SEC):
        return 0.0, 1.0
    if not (0 < speed <= MAX_SPEED):
        return 0.0, 1.0
    return position, speed


def _write_playback(song_id: str, position: float, speed: float) -> None:
    """Atomically write ``playback.json`` for a song.

    Uses a temporary file and atomic rename (os.replace) so a partial write is
    never visible. Failures are logged but not raised — the database remains the
    authoritative source.
    """
    path = _playback_path(song_id)
    data = json.dumps(
        {"last_position_sec": position, "last_speed": speed},
        separators=(",", ":"),
    )
    try:
        fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{PLAYBACK_FILE}.", suffix=".tmp")
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    except OSError as exc:
        logger.warning("Cannot write playback.json for %s: %s", song_id, exc)


def _scan_library() -> list[dict[str, Any]]:
    """Return index rows for every valid song folder, skipping broken ones."""
    root = paths.library_dir()
    if not root.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for folder in sorted(root.iterdir()):
        if folder.name.endswith(TRASH_SUFFIX):
            continue
        manifest = folder / "song.json"
        if not folder.is_dir() or not manifest.is_file():
            continue
        try:
            _validated_id(folder.name)
            song = song_model.load_song(manifest)
            if song.song_id != folder.name or song_model.validate(song):
                continue
            rows.append(_row_from_song(song))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            continue
    return rows


def register(song: Song) -> None:
    """Add or refresh the index row of ``song``.

    The playback position and speed of an existing row are kept. For a new song,
    the values are read from ``playback.json`` (if present) so that deleting
    ``library.db`` and re-registering loses nothing. Nothing is indexed if the
    id is invalid.

    Raises:
        ValueError: If ``song.song_id`` is not a valid song id.
    """
    _validated_id(song.song_id)
    row = _row_from_song(song)
    with _LOCK, _connect() as conn:
        existing = conn.execute(
            "SELECT last_position_sec, last_speed FROM songs WHERE id = ?", (song.song_id,)
        ).fetchone()
        if existing is None:
            position, speed = _read_playback(song.song_id)
            row["last_position_sec"] = position
            row["last_speed"] = speed
            conn.execute(_INSERT_WITH_STATE, row)
        else:
            conn.execute(_UPSERT, row)


def list_songs(q: str | None = None) -> list[dict[str, Any]]:
    """Return the indexed songs, newest first.

    Args:
        q: Optional text. Songs whose title or artist contains it are returned,
            ignoring case. ``%`` and ``_`` match literally. An empty or
            whitespace-only query returns every song. A query that cannot be
            encoded as UTF-8 (for example a lone surrogate) matches nothing.
    """
    needle = q.strip() if q is not None else ""
    if not _is_storable_text(needle):
        return []
    with _connect() as conn:
        rows = conn.execute(_SEARCH, {"needle": _fold(needle) or None}).fetchall()
    return [dict(row) for row in rows]


def get(song_id: str) -> dict[str, Any] | None:
    """Return the indexed row of ``song_id``, or None if it is not indexed.

    Raises:
        ValueError: If ``song_id`` is not a valid song id.
    """
    _validated_id(song_id)
    with _connect() as conn:
        row = conn.execute("SELECT * FROM songs WHERE id = ?", (song_id,)).fetchone()
    return None if row is None else dict(row)


def update(song_id: str, /, **fields: Any) -> bool:
    """Change some of the fields of a song and return False if it is not indexed.

    Updatable fields are ``title``, ``artist``, ``last_position_sec`` and
    ``last_speed``. Title and artist are also written to the song's
    ``song.json`` (through ``song_model.save_song``) so that a rebuild keeps
    them. Playback position and speed are written to ``playback.json`` so that
    deleting ``library.db`` and rebuilding loses nothing. A failed song.json or
    playback.json write leaves both files unchanged.

    Raises:
        ValueError: If ``song_id`` is invalid, a field is not updatable, or a
            value is out of range.
        TypeError: If a value has the wrong type.
    """
    _validated_id(song_id)
    unknown = set(fields) - UPDATABLE_FIELDS
    if unknown:
        raise ValueError(f"Fields cannot be updated: {sorted(unknown)}")
    checked = _check_values(fields)
    with _LOCK:
        if get(song_id) is None:
            return False
        meta_changes = {key: checked[key] for key in ("title", "artist") if key in checked}
        if meta_changes:
            _write_meta_to_song_json(song_id, meta_changes)
        params = {
            "id": song_id,
            "title": checked.get("title"),
            "artist": checked.get("artist"),
            "last_position_sec": checked.get("last_position_sec"),
            "last_speed": checked.get("last_speed"),
        }
        with _connect() as conn:
            cursor = conn.execute(_UPDATE, params)
            if cursor.rowcount == 1 and ("last_position_sec" in checked or "last_speed" in checked):
                row = conn.execute(
                    "SELECT last_position_sec, last_speed FROM songs WHERE id = ?", (song_id,)
                ).fetchone()
                if row:
                    _write_playback(song_id, row["last_position_sec"], row["last_speed"])
            return cursor.rowcount == 1


def _remove_folder(folder: Path) -> None:
    """Remove a song folder by renaming it to ``*.deleting`` and then deleting the copy.

    The rename fails while a file in the folder is open (on Windows), and then nothing has
    changed. If removing the renamed folder fails, the rename is undone, so the song stays
    intact. The original exception of the removal is raised.

    Raises:
        OSError: If the folder cannot be renamed, or its removal fails.
    """
    trash = folder.with_name(folder.name + TRASH_SUFFIX)
    if trash.exists():
        shutil.rmtree(trash)
    try:
        os.rename(folder, trash)
    except PermissionError as exc:
        raise PermissionError(f"The song folder is in use and cannot be renamed: {exc}") from exc
    except OSError as exc:
        raise OSError(f"The song folder cannot be renamed for deletion: {exc}") from exc
    try:
        shutil.rmtree(trash)
    except OSError:
        try:
            os.rename(trash, folder)
        except OSError:
            logger.error("Song folder %s could not be restored after a failed delete", folder)
        raise


def _purge_trash() -> None:
    """Remove leftover ``*.deleting`` folders. Failures are logged, not raised."""
    root = paths.library_dir()
    if not root.is_dir():
        return
    for folder in root.iterdir():
        if folder.name.endswith(TRASH_SUFFIX) and folder.is_dir():
            try:
                shutil.rmtree(folder)
            except OSError as exc:
                logger.warning("Leftover song folder %s could not be purged: %s", folder, exc)


def delete(song_id: str) -> bool:
    """Delete the song folder, then its index row.

    The folder is renamed and removed first, so a failure leaves the row in place. A
    folder that is already missing is not an error.

    Returns:
        True if an index row was removed, False if the song was not indexed.

    Raises:
        ValueError: If ``song_id`` is not a valid song id. Nothing is removed.
        OSError: If the folder cannot be removed (for example a file is locked). The
            song stays indexed and its folder is restored.
    """
    _validated_id(song_id)
    folder = paths.song_dir(song_id)
    with _LOCK:
        if folder.is_dir():
            _remove_folder(folder)
        with _connect() as conn:
            cursor = conn.execute("DELETE FROM songs WHERE id = ?", (song_id,))
            return cursor.rowcount == 1


def rebuild_index() -> int:
    """Rebuild ``library.db`` from the ``song.json`` files of the song folders.

    Folders with a missing, corrupt or invalid ``song.json`` are skipped. The
    playback position and speed are restored from the previous index for songs
    that were already indexed; for songs not previously indexed, values are read
    from ``playback.json`` (falling back to 0 s, 1x if missing or corrupt).

    Returns:
        The number of songs indexed.
    """
    with _LOCK:
        _purge_trash()
        rows = _scan_library()
        with _connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            previous = {
                row["id"]: (row["last_position_sec"], row["last_speed"])
                for row in conn.execute("SELECT id, last_position_sec, last_speed FROM songs")
            }
            conn.execute("DELETE FROM songs")
            for row in rows:
                song_id = row["id"]
                if song_id in previous:
                    position, speed = previous[song_id]
                else:
                    position, speed = _read_playback(song_id)
                conn.execute(
                    _INSERT_WITH_STATE,
                    {**row, "last_position_sec": position, "last_speed": speed},
                )
    return len(rows)
