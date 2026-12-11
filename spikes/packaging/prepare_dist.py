"""Assemble the folder that Windows Sandbox mounts: exe folder + models + test input + runner."""

import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main() -> None:
    """Copy models, the 10 s input and the runner script next to the frozen exe."""
    dist = HERE / "dist" / "spike_worker"
    if not (dist / "spike_worker.exe").is_file():
        sys.exit(f"missing {dist / 'spike_worker.exe'}: run PyInstaller first")
    target_models = dist / "models"
    if target_models.exists():
        shutil.rmtree(target_models)
    shutil.copytree(ROOT / "models", target_models)
    shutil.copy2(HERE / "input_10s.wav", dist / "input_10s.wav")
    shutil.copy2(HERE / "run_in_sandbox.ps1", dist / "run_in_sandbox.ps1")
    (HERE / "sandbox_out").mkdir(exist_ok=True)
    print(f"ready: {dist}")


if __name__ == "__main__":
    main()
