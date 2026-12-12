# PyInstaller spec: TabStudio.exe (window, no console) and tabstudio-worker.exe (AI, console)
# sharing one onedir folder (ADR-0002). Run through scripts/build.ps1, or from the repository root:
#   python -m uv run --project backend --with pyinstaller==6.22.3 pyinstaller packaging/tabstudio.spec \
#       --noconfirm --distpath dist --workpath build
# build.ps1 then adds frontend/ and models/ next to the executables (paths.frontend_dir/models_dir).
from pathlib import Path

from PyInstaller.utils.hooks import (
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

ROOT = Path(SPECPATH).resolve().parent

datas = []
binaries = []
hiddenimports = []

# Packages with data files, native libraries or lazy imports PyInstaller cannot see.
for package in ("librosa", "lazy_loader", "resampy", "demucs", "beat_this", "basic_pitch",
                "pretty_midi", "soundfile", "soxr", "onnxruntime", "numba", "torchaudio",
                "webview", "clr_loader", "pythonnet"):
    datas += collect_data_files(package)
    binaries += collect_dynamic_libs(package)

# torch_cpu.dll imports vcruntime140_threads.dll, which a clean Windows does not have (ADR-0002).
binaries += [("C:/Windows/System32/vcruntime140_threads.dll", ".")]

for package in ("tabstudio", "librosa", "demucs", "beat_this", "basic_pitch", "webview"):
    hiddenimports += collect_submodules(package)
hiddenimports += ["pkg_resources", "scipy.special._cdflib", "clr"]

# `torch.testing` must NOT be excluded: torch.autograd.gradcheck imports it at startup.
excludes = [
    "tensorboard", "torch.utils.tensorboard", "torch.distributed._tensor",
    "tensorflow", "tkinter", "matplotlib", "IPython", "pytest", "ruff", "sphinx",
]

common = dict(pathex=[str(ROOT / "backend")], binaries=binaries, datas=datas,
              hiddenimports=hiddenimports, excludes=excludes, noarchive=False)

app_a = Analysis([str(ROOT / "packaging/entry_app.py")], **common)
worker_a = Analysis([str(ROOT / "packaging/entry_worker.py")], **common)
MERGE((app_a, "TabStudio", "TabStudio"), (worker_a, "tabstudio-worker", "tabstudio-worker"))

for analysis in (app_a, worker_a):
    # Import libraries (.lib) and C++ headers shipped inside torch are build-time only.
    analysis.binaries = [b for b in analysis.binaries if not b[0].lower().endswith(".lib")]
    analysis.datas = [d for d in analysis.datas
                      if not d[0].replace("\\", "/").startswith("torch/include")]

app_exe = EXE(PYZ(app_a.pure), app_a.scripts, [], exclude_binaries=True,
              name="TabStudio", console=False, upx=False)
worker_exe = EXE(PYZ(worker_a.pure), worker_a.scripts, [], exclude_binaries=True,
                 name="tabstudio-worker", console=True, upx=False)

coll = COLLECT(app_exe, app_a.binaries, app_a.datas,
               worker_exe, worker_a.binaries, worker_a.datas,
               name="TabStudio", upx=False)
