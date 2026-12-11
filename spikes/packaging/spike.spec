# PyInstaller spec for the Spike A packaging experiment (onedir).
# Run from the repository root:
#   python -m uv run --project backend --with pyinstaller pyinstaller spikes/packaging/spike.spec \
#       --noconfirm --distpath spikes/packaging/dist --workpath spikes/packaging/build
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = Path(SPECPATH).resolve().parents[1]

datas = []
binaries = []
hiddenimports = []

# Packages with data files, native libraries or lazy imports PyInstaller cannot see.
for package in ("librosa", "lazy_loader", "resampy", "demucs", "beat_this", "basic_pitch",
                "pretty_midi", "soundfile", "soxr", "onnxruntime", "numba", "torchaudio"):
    datas += collect_data_files(package)
    binaries += collect_dynamic_libs(package)

# torch_cpu.dll imports vcruntime140_threads.dll, which a clean Windows (no VC++ redistributable)
# does not have and PyInstaller does not bundle. Ship it from the build machine.
binaries += [("C:/Windows/System32/vcruntime140_threads.dll", ".")]

hiddenimports += collect_submodules("tabstudio")
hiddenimports += collect_submodules("librosa")
hiddenimports += collect_submodules("demucs")
hiddenimports += collect_submodules("beat_this")
hiddenimports += collect_submodules("basic_pitch")
hiddenimports += ["pkg_resources", "scipy.special._cdflib"]

excludes = [
    "tensorboard", "torch.utils.tensorboard", "torch.distributed._tensor",
    "tensorflow", "tkinter", "matplotlib", "IPython", "pytest", "ruff", "sphinx",
]

a = Analysis(
    [str(ROOT / "spikes/packaging/spike_worker.py")],
    pathex=[str(ROOT / "backend")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=excludes,
    noarchive=False,
)

# Import libraries (.lib) and C++ headers shipped inside torch are build-time only.
a.binaries = [b for b in a.binaries if not b[0].lower().endswith(".lib")]
a.datas = [d for d in a.datas if not d[0].replace("\\", "/").startswith("torch/include")]

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="spike_worker",
    console=True,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="spike_worker", upx=False)
