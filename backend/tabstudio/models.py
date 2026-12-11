"""Offline loaders for the AI models used by TabStudio.

Every loader reads only from ``paths.models_dir()`` and never downloads.
Heavy libraries (torch, demucs, beat_this) are imported inside the functions,
so importing this module stays cheap.
"""

from pathlib import Path
from typing import TYPE_CHECKING, Any

from tabstudio.paths import models_dir

if TYPE_CHECKING:
    from torch import nn

_DEMUCS_MODEL_NAME = "htdemucs_6s"
_DEMUCS_CONFIG_NAME = "htdemucs_6s.yaml"
_DEMUCS_WEIGHTS_NAME = "5c90dfd2-34c22ccb.th"
_BEAT_CHECKPOINT_NAME = "final0.ckpt"
_BASIC_PITCH_MODEL_NAME = "nmp.onnx"


class ModelMissingError(RuntimeError):
    """Raised when a model file required by TabStudio is absent."""


def _require_file(path: Path) -> Path:
    """Return ``path`` if it is an existing file, otherwise raise ModelMissingError."""
    if not path.is_file():
        raise ModelMissingError(f"Model file missing: {path} - run scripts/fetch_models.py")
    return path


def load_demucs() -> Any:
    """Load the offline htdemucs_6s source separation model in eval mode.

    Raises:
        ModelMissingError: If the config or weights file is not in the models directory.
    """
    repo = models_dir() / "demucs"
    _require_file(repo / _DEMUCS_CONFIG_NAME)
    _require_file(repo / _DEMUCS_WEIGHTS_NAME)
    from fractions import Fraction

    import torch
    from demucs.htdemucs import HTDemucs
    from demucs.pretrained import get_model

    # torch >= 2.6 loads checkpoints with weights_only=True; allowlist only the two
    # classes the (sha256-pinned) demucs checkpoint pickles instead of disabling the check.
    with torch.serialization.safe_globals([HTDemucs, Fraction]):
        model = get_model(_DEMUCS_MODEL_NAME, repo=repo)
    return model.eval()


def basic_pitch_model_path() -> Path:
    """Return the path of the offline Basic Pitch ONNX model.

    Raises:
        ModelMissingError: If the ONNX file is not in the models directory.
    """
    return _require_file(models_dir() / "basic_pitch" / _BASIC_PITCH_MODEL_NAME)


def load_beat_tracker() -> "nn.Module":
    """Load the offline beat_this beat tracker on CPU in eval mode.

    Raises:
        ModelMissingError: If the checkpoint is not in the models directory.
    """
    checkpoint = _require_file(models_dir() / "beat_this" / _BEAT_CHECKPOINT_NAME)
    from beat_this.inference import load_model

    model = load_model(str(checkpoint), "cpu")
    return model.eval()
