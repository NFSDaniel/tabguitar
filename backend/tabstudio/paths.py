"""Filesystem layout for TabStudio in both development and frozen (PyInstaller) modes.

Path helpers are pure; only ``configure_runtime_env`` creates directories.
Nothing here hardcodes a developer machine path.
"""

import os
import re
import sys
from pathlib import Path

_SONG_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


def is_frozen() -> bool:
    """Return True when running from a frozen executable."""
    return bool(getattr(sys, "frozen", False))


def app_dir() -> Path:
    """Return the application directory (exe folder when frozen, repo root in dev)."""
    if is_frozen():
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def models_dir() -> Path:
    """Return the directory holding AI model files."""
    override = os.environ.get("TABSTUDIO_MODELS_DIR")
    if override:
        return Path(override)
    return app_dir() / "models"


def data_dir() -> Path:
    """Return the per-user writable data directory."""
    override = os.environ.get("TABSTUDIO_DATA_DIR")
    if override:
        return Path(override)
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "TabStudio"
    return Path.home() / "AppData" / "Local" / "TabStudio"


def library_dir() -> Path:
    """Return the directory holding one folder per song."""
    return data_dir() / "library"


def song_dir(song_id: str) -> Path:
    """Return the folder of one song, rejecting ids that could escape the library.

    Raises:
        ValueError: If ``song_id`` is empty or contains anything but letters,
            digits, underscores and hyphens.
    """
    if not _SONG_ID_PATTERN.fullmatch(song_id):
        raise ValueError(f"Invalid song id: {song_id!r}")
    return library_dir() / song_id


def logs_dir() -> Path:
    """Return the directory holding application logs."""
    return data_dir() / "logs"


def db_path() -> Path:
    """Return the path of the SQLite library database."""
    return data_dir() / "library.db"


def frontend_dir() -> Path:
    """Return the directory holding the built frontend assets."""
    if is_frozen():
        return app_dir() / "frontend"
    return app_dir() / "frontend" / "dist"


def configure_runtime_env() -> None:
    """Create the writable runtime folders and point numba/torch caches at them.

    Call it before importing numba or torch, because those libraries read
    NUMBA_CACHE_DIR and TORCH_HOME when they are imported. The environment
    variables are always overwritten. Calling the function again is safe.
    """
    cache = data_dir() / "cache"
    numba_cache = cache / "numba"
    torch_cache = cache / "torch"
    for folder in (data_dir(), library_dir(), logs_dir(), numba_cache, torch_cache):
        folder.mkdir(parents=True, exist_ok=True)
    os.environ["NUMBA_CACHE_DIR"] = str(numba_cache)
    os.environ["TORCH_HOME"] = str(torch_cache)
