"""Frozen entry point of tabstudio-worker.exe (the AI pipeline, same CLI as ``python -m tabstudio``)."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from tabstudio import paths

    paths.configure_runtime_env()
    from tabstudio.cli import main

    sys.exit(main())
