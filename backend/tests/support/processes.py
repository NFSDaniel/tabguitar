"""Helpers that check whether operating-system processes are alive, for the job tests."""

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

WAIT_SEC = 30.0


def is_alive(pid: int) -> bool:
    """Return True if a process with ``pid`` is running."""
    if sys.platform == "win32":
        output = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        return re.search(rf"\b{pid}\b", output) is not None
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def read_pids(pidfile: Path) -> list[int]:
    """Wait for the fake worker to write its pid file, and return the pids in it."""
    deadline = time.monotonic() + WAIT_SEC
    while not pidfile.is_file():
        if time.monotonic() > deadline:
            raise AssertionError("the fake worker did not start")
        time.sleep(0.05)
    return [int(pid) for pid in json.loads(pidfile.read_text(encoding="utf-8"))]


def assert_all_dead(pids: list[int]) -> None:
    """Assert that every pid has exited, waiting a few seconds for the OS to finish."""
    deadline = time.monotonic() + 10.0
    while any(is_alive(pid) for pid in pids):
        if time.monotonic() > deadline:
            raise AssertionError(f"processes still running: {[p for p in pids if is_alive(p)]}")
        time.sleep(0.1)


def kill_pid(pid: int) -> None:
    """Kill one process, for cleanup after a test. Errors are ignored."""
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False)
    else:
        try:
            os.kill(pid, 9)
        except OSError:
            pass
