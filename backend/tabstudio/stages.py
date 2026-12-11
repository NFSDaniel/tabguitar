"""Stage cache for TabStudio pipelines.

A pipeline stage is identified by a key: the SHA-256 of the canonical JSON of its
name, version, parameters and upstream keys. Once a stage has finished, its
outputs and key are recorded in a marker file ``stages/<stage>.done.json`` inside
the song folder. A later run may skip the stage only if the marker's key matches
and every recorded output still exists.

All file writes go through ``*.tmp`` files that are renamed with ``os.replace``.
The marker is written last, so a stage interrupted part-way leaves no marker.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

_STAGES_DIR = "stages"
_MARKER_SUFFIX = ".done.json"
_MARKER_KEYS = frozenset({"key", "outputs", "created_at"})


def stage_key(stage: str, version: int, params: Mapping[str, Any], upstream: Sequence[str]) -> str:
    """Return the cache key of a stage as a 64-character lowercase SHA-256 hex digest.

    The key covers the canonical JSON (sorted keys, compact separators, ASCII
    escapes) of the stage name, the version, the parameters and the upstream keys.
    The order of ``upstream`` is part of the key.

    Raises:
        TypeError: If ``params`` holds a value that is not JSON serializable.
    """
    payload = {
        "stage": stage,
        "STAGE_VERSION": version,
        "params": params,
        "upstream_keys": list(upstream),
    }
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(canonical.encode("ascii")).hexdigest()


class StageStore:
    """Cache markers and atomic file writes for one song folder."""

    def __init__(self, song_dir: Path | str) -> None:
        """Bind the store to ``song_dir``. Nothing is created on disk yet."""
        self.song_dir = Path(song_dir)

    def _marker_path(self, stage: str) -> Path:
        return self.song_dir / _STAGES_DIR / f"{stage}{_MARKER_SUFFIX}"

    def is_done(self, stage: str, key: str) -> bool:
        """Return True if ``stage`` has a valid marker with ``key`` and all its outputs exist.

        A missing, unreadable or malformed marker counts as not done; this method
        does not raise for marker problems.
        """
        try:
            text = self._marker_path(stage).read_text(encoding="utf-8")
            marker = json.loads(text)
        except (OSError, ValueError):
            return False
        if not isinstance(marker, dict):
            return False
        if marker.get("key") != key:
            return False
        outputs = marker.get("outputs")
        if not isinstance(outputs, list):
            return False
        for output in outputs:
            if not isinstance(output, str) or not (self.song_dir / output).exists():
                return False
        return True

    def mark_done(self, stage: str, key: str, outputs: Sequence[Path | str]) -> None:
        """Record that ``stage`` finished with ``key`` and the given outputs.

        Each output may be absolute or relative to ``song_dir``; it is stored as a
        relative POSIX path. The marker is written last and atomically.

        Raises:
            ValueError: If an output does not exist, is not a file, or lies outside
                ``song_dir``. No marker is written in that case.
        """
        root = self.song_dir.resolve()
        relative_outputs: list[str] = []
        for output in outputs:
            candidate = Path(output)
            if not candidate.is_absolute():
                candidate = self.song_dir / candidate
            resolved = candidate.resolve()
            try:
                relative = resolved.relative_to(root)
            except ValueError as exc:
                raise ValueError(f"Output {output} lies outside {self.song_dir}") from exc
            if not resolved.is_file():
                raise ValueError(f"Output {output} does not exist")
            relative_outputs.append(relative.as_posix())

        marker = {
            "key": key,
            "outputs": relative_outputs,
            "created_at": datetime.now(UTC).isoformat(),
        }
        self.atomic_write_json(self._marker_path(stage), marker)

    def invalidate(self, stage: str) -> None:
        """Remove the marker of ``stage`` if present. Does nothing for an unknown stage."""
        self._marker_path(stage).unlink(missing_ok=True)

    def atomic_write_bytes(self, path: Path | str, data: bytes) -> Path:
        """Write ``data`` to ``path`` through a ``<name>.tmp`` file and return the target.

        Relative paths are resolved against ``song_dir``. Parent folders are
        created. The tmp file is flushed, fsynced and renamed over the target with
        ``os.replace``. If anything fails, the tmp file is removed and the error is
        re-raised.
        """
        target = Path(path)
        if not target.is_absolute():
            target = self.song_dir / target
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        try:
            with tmp.open("wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, target)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return target

    def atomic_write_json(self, path: Path | str, obj: Any) -> Path:
        """Write ``obj`` as UTF-8 JSON (indent 2, sorted keys, trailing newline) atomically.

        Returns the target path. See ``atomic_write_bytes`` for path rules.

        Raises:
            TypeError: If ``obj`` is not JSON serializable.
        """
        text = json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
        return self.atomic_write_bytes(path, text.encode("utf-8"))
