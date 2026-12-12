"""User settings persisted as ``settings.json`` in the data directory (plan §4.2).

Only two settings exist in this step: the playback latency correction and the default
tuning. A missing or unreadable file yields the defaults, so the application always
starts. Writes go through a temporary file and ``os.replace``, so a crash never leaves
a half-written file behind.
"""

from __future__ import annotations

import json
import logging
import os
import threading
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from tabstudio import paths
from tabstudio.song_model import TUNINGS

logger = logging.getLogger(__name__)

LATENCY_MIN_MS = -150
LATENCY_MAX_MS = 150
SETTINGS_FILE_NAME = "settings.json"

_LOCK = threading.Lock()


@dataclass(frozen=True)
class Settings:
    """The user settings.

    Attributes:
        latency_offset_ms: Playback latency correction, between -150 and +150 ms.
        default_tuning: Name of a tuning in ``song_model.TUNINGS``.
    """

    latency_offset_ms: int = 0
    default_tuning: str = "standard"

    def __post_init__(self) -> None:
        """Reject values outside the allowed ranges.

        Raises:
            ValueError: If the latency is not an int in range, or the tuning is unknown.
        """
        if (
            isinstance(self.latency_offset_ms, bool)
            or not isinstance(self.latency_offset_ms, int)
            or not LATENCY_MIN_MS <= self.latency_offset_ms <= LATENCY_MAX_MS
        ):
            raise ValueError(
                f"latency_offset_ms must be an integer from {LATENCY_MIN_MS} to {LATENCY_MAX_MS}"
            )
        if not isinstance(self.default_tuning, str) or self.default_tuning not in TUNINGS:
            raise ValueError(f"default_tuning must be one of: {', '.join(TUNINGS)}")

    def to_dict(self) -> dict[str, Any]:
        """Return the settings as the JSON object used by the API and the file."""
        return asdict(self)


def settings_path() -> Path:
    """Return the path of ``settings.json`` in the data directory."""
    return paths.data_dir() / SETTINGS_FILE_NAME


def from_dict(data: Any) -> Settings:
    """Build settings from a parsed JSON object, requiring every field.

    Raises:
        TypeError: If ``data`` is not a JSON object.
        ValueError: If a field is missing or unknown, or a value is invalid.
    """
    if not isinstance(data, dict):
        raise TypeError("settings must be a JSON object")
    expected = {"latency_offset_ms", "default_tuning"}
    missing = sorted(expected - set(data))
    unknown = sorted(set(data) - expected)
    if missing:
        raise ValueError(f"missing fields: {', '.join(missing)}")
    if unknown:
        raise ValueError(f"unknown fields: {', '.join(unknown)}")
    return Settings(
        latency_offset_ms=data["latency_offset_ms"],
        default_tuning=data["default_tuning"],
    )


def load() -> Settings:
    """Return the stored settings, or the defaults if the file is missing or invalid."""
    path = settings_path()
    with _LOCK:
        if not path.is_file():
            return Settings()
        try:
            return from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError) as exc:
            logger.warning("Ignoring unreadable settings file %s: %s", path, exc)
            return Settings()


def save(settings: Settings) -> None:
    """Write the settings atomically to the data directory.

    Raises:
        OSError: If the file cannot be written. The previous file stays in place.
    """
    path = settings_path()
    text = json.dumps(settings.to_dict(), indent=2) + "\n"
    tmp = path.with_name(path.name + ".tmp")
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with tmp.open("w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(tmp, path)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
