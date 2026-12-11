"""Tests that the AI model loaders work fully offline."""

import socket
import subprocess
import sys
from pathlib import Path

import pytest
from tabstudio import models
from tabstudio.models import ModelMissingError

_DEMUCS_SOURCES = ["drums", "bass", "other", "vocals", "guitar", "piano"]


@pytest.fixture
def empty_models_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point TABSTUDIO_MODELS_DIR at an empty folder and return it."""
    models_root = tmp_path / "models"
    models_root.mkdir()
    monkeypatch.setenv("TABSTUDIO_MODELS_DIR", str(models_root))
    return models_root


@pytest.mark.parametrize(
    "loader",
    [models.load_demucs, models.load_beat_tracker, models.basic_pitch_model_path],
)
def test_loader_reports_missing_model(empty_models_dir: Path, loader: object) -> None:
    """Each loader raises ModelMissingError pointing at the fetch script."""
    with pytest.raises(ModelMissingError, match="fetch_models.py"):
        loader()  # type: ignore[operator]


def test_importing_models_does_not_import_torch() -> None:
    """Importing tabstudio.models in a fresh interpreter leaves torch unloaded."""
    code = "import sys, tabstudio.models; assert 'torch' not in sys.modules"
    subprocess.run([sys.executable, "-c", code], check=True)


@pytest.mark.slow
def test_models_load_offline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """All models load from the real models directory with no network and no downloads."""
    torch_home = tmp_path / "torch_home"
    torch_home.mkdir()
    monkeypatch.setenv("TORCH_HOME", str(torch_home))

    def _blocked(*args: object, **kwargs: object) -> None:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket.socket, "connect", _blocked)
    monkeypatch.setattr(socket, "create_connection", _blocked)

    bag = models.load_demucs()
    assert list(bag.sources) == _DEMUCS_SOURCES

    import torch

    tracker = models.load_beat_tracker()
    assert isinstance(tracker, torch.nn.Module)

    onnx_path = models.basic_pitch_model_path()
    assert onnx_path.exists()
    import onnxruntime

    session = onnxruntime.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    assert session is not None

    assert list(torch_home.iterdir()) == []
    assert "tensorflow" not in sys.modules
