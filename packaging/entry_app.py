"""Frozen entry point of TabStudio.exe (the desktop window, no torch)."""

import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from tabstudio import paths

    paths.configure_runtime_env()
    from tabstudio.app import main

    sys.exit(main())
