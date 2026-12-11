"""Tests for tabstudio.paths. Never touches the real LOCALAPPDATA or real folders."""

import os
import sys
from pathlib import Path

import pytest
from tabstudio import paths


def test_data_dir_override_drives_derived_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(tmp_path / "data"))
    base = tmp_path / "data"
    assert paths.data_dir() == base
    assert paths.library_dir() == base / "library"
    assert paths.song_dir("abc_123") == base / "library" / "abc_123"
    assert paths.logs_dir() == base / "logs"
    assert paths.db_path() == base / "library.db"


def test_empty_data_dir_override_is_ignored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", "")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.data_dir() == tmp_path / "TabStudio"


def test_data_dir_uses_localappdata(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TABSTUDIO_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert paths.data_dir() == tmp_path / "TabStudio"


def test_data_dir_falls_back_to_home_without_localappdata(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("TABSTUDIO_DATA_DIR", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert paths.data_dir() == tmp_path / "AppData" / "Local" / "TabStudio"


def test_models_dir_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TABSTUDIO_MODELS_DIR", str(tmp_path / "m"))
    assert paths.models_dir() == tmp_path / "m"


def test_models_dir_default_is_app_models(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("TABSTUDIO_MODELS_DIR", raising=False)
    assert paths.models_dir() == paths.app_dir() / "models"


def test_dev_mode_layout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert paths.is_frozen() is False
    assert (paths.app_dir() / "backend" / "tabstudio" / "paths.py").is_file()
    assert paths.frontend_dir() == paths.app_dir() / "frontend" / "dist"


def test_frozen_layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "app" / "TabStudio.exe"))
    monkeypatch.delenv("TABSTUDIO_MODELS_DIR", raising=False)
    assert paths.is_frozen() is True
    assert paths.app_dir() == tmp_path / "app"
    assert paths.models_dir() == tmp_path / "app" / "models"
    assert paths.frontend_dir() == tmp_path / "app" / "frontend"


@pytest.mark.parametrize("bad_id", ["", "..", "a/b", "a\\b", "../x"])
def test_song_dir_rejects_unsafe_ids(
    bad_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(tmp_path))
    with pytest.raises(ValueError):
        paths.song_dir(bad_id)


def test_song_dir_accepts_valid_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(tmp_path))
    assert paths.song_dir("3fa9c2e17b0d4a55") == tmp_path / "library" / "3fa9c2e17b0d4a55"


def test_configure_runtime_env_creates_folders_and_sets_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "d"
    # Pre-set so monkeypatch restores the original values after the test.
    monkeypatch.setenv("NUMBA_CACHE_DIR", "unset-placeholder")
    monkeypatch.setenv("TORCH_HOME", "unset-placeholder")
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(data))

    paths.configure_runtime_env()

    assert (data / "library").is_dir()
    assert (data / "logs").is_dir()
    assert (data / "cache" / "numba").is_dir()
    assert (data / "cache" / "torch").is_dir()
    assert os.environ["NUMBA_CACHE_DIR"] == str(data / "cache" / "numba")
    assert os.environ["TORCH_HOME"] == str(data / "cache" / "torch")


def test_configure_runtime_env_is_idempotent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("NUMBA_CACHE_DIR", "unset-placeholder")
    monkeypatch.setenv("TORCH_HOME", "unset-placeholder")
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(tmp_path / "d"))

    paths.configure_runtime_env()
    paths.configure_runtime_env()

    assert (tmp_path / "d" / "library").is_dir()
