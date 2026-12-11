"""Download and verify the AI model files TabStudio needs at runtime.

Run once at development/build time (the only step that touches the network):

    uv run --project backend python scripts/fetch_models.py

Files land in ``paths.models_dir()`` (``<repo>/models`` by default) and are checked against
the pinned sha256 values below. The script is idempotent: files that already match are not
downloaded again. A ``manifest.json`` with ``{file, sha256, source_url, license}`` is written.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from tabstudio import paths


@dataclass(frozen=True)
class ModelFile:
    """One model file: where it comes from, its pinned hash and its license."""

    file: str
    sha256: str
    source_url: str
    license: str
    download_url: str | None = None
    package: str | None = None
    package_path: str | None = None


DEMUCS_WEIGHTS = "5c90dfd2-34c22ccb.th"

MODEL_FILES: tuple[ModelFile, ...] = (
    ModelFile(
        file=f"demucs/{DEMUCS_WEIGHTS}",
        sha256="34c22ccb381c6f9fdbf324f04e1e2fe21aaaf293f5ded163a162697ff9a02ddd",
        source_url=f"https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/{DEMUCS_WEIGHTS}",
        download_url=f"https://dl.fbaipublicfiles.com/demucs/hybrid_transformer/{DEMUCS_WEIGHTS}",
        license="MIT (facebookresearch/demucs)",
    ),
    ModelFile(
        file="demucs/htdemucs_6s.yaml",
        sha256="207405151270af8fd81c2373c25d27950916682ac91dca7884a11ce13dad6f58",
        source_url="https://github.com/facebookresearch/demucs/blob/v4.0.1/demucs/remote/htdemucs_6s.yaml",
        package="demucs",
        package_path="remote/htdemucs_6s.yaml",
        license="MIT (facebookresearch/demucs)",
    ),
    ModelFile(
        file="beat_this/final0.ckpt",
        sha256="8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331",
        source_url="https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt",
        download_url="https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt",
        license="MIT (CPJKU/beat_this; code and published weights)",
    ),
    ModelFile(
        file="basic_pitch/nmp.onnx",
        sha256="2c3c1d144bfa61ad236e92e169c13535c880469a12a047d4e73451f2c059a0ec",
        source_url="https://github.com/spotify/basic-pitch/blob/v0.4.0/basic_pitch/saved_models/icassp_2022/nmp.onnx",
        package="basic_pitch",
        package_path="saved_models/icassp_2022/nmp.onnx",
        license="Apache-2.0 (spotify/basic-pitch)",
    ),
)


def sha256_of(path: Path) -> str:
    """Return the hex sha256 digest of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_valid(path: Path, expected: str) -> bool:
    return path.is_file() and sha256_of(path) == expected


def _download(url: str, dest: Path) -> None:
    tmp = dest.with_name(dest.name + ".tmp")
    with urllib.request.urlopen(url, timeout=60) as response, tmp.open("wb") as out:
        shutil.copyfileobj(response, out)
    os.replace(tmp, dest)


def _copy_from_package(package: str, rel_path: str, dest: Path) -> None:
    spec = importlib.util.find_spec(package)
    if spec is None or spec.origin is None:
        raise RuntimeError(f"Python package '{package}' is not installed; run uv sync first")
    source = Path(spec.origin).parent / rel_path
    tmp = dest.with_name(dest.name + ".tmp")
    shutil.copyfile(source, tmp)
    os.replace(tmp, dest)


def fetch_one(item: ModelFile, models_dir: Path) -> str:
    """Make sure one model file is present and verified. Returns 'ok' or 'fetched'."""
    dest = models_dir / item.file
    if _is_valid(dest, item.sha256):
        return "ok"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if item.download_url is not None:
        _download(item.download_url, dest)
    elif item.package is not None and item.package_path is not None:
        _copy_from_package(item.package, item.package_path, dest)
    else:
        raise RuntimeError(f"No source configured for {item.file}")
    actual = sha256_of(dest)
    if actual != item.sha256:
        dest.unlink()
        raise RuntimeError(f"sha256 mismatch for {item.file}: expected {item.sha256}, got {actual}")
    return "fetched"


def write_manifest(models_dir: Path) -> None:
    """Write manifest.json describing every model file."""
    entries = [
        {
            "file": item.file,
            "sha256": item.sha256,
            "source_url": item.source_url,
            "license": item.license,
        }
        for item in MODEL_FILES
    ]
    tmp = models_dir / "manifest.json.tmp"
    tmp.write_text(json.dumps(entries, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, models_dir / "manifest.json")


def main() -> int:
    """Fetch and verify all models. Exit code 0 on success, 1 on failure."""
    models_dir = paths.models_dir()
    models_dir.mkdir(parents=True, exist_ok=True)
    try:
        for item in MODEL_FILES:
            state = fetch_one(item, models_dir)
            print(f"[{state:7}] {item.file}")
        write_manifest(models_dir)
    except Exception as exc:  # noqa: BLE001 - report any failure as a clear message
        print(f"fetch_models failed: {exc}", file=sys.stderr)
        return 1
    print(f"All models verified in {models_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
