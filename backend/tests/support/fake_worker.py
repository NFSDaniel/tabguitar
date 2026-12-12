"""Fake TabStudio worker for the job tests. It replays a JSON scenario and exits.

Usage: ``python fake_worker.py '<scenario json>' process ...``, or ``'@<file>'`` to read the
scenario from a file (used when it is too long for the command line).

Every key of the scenario is optional:

- ``lines``: strings written to stdout, one line each, exactly as given (may be invalid JSON);
- ``raw_hex``: hex strings written to stdout exactly as bytes (for non-UTF-8 output or a last
  line without a newline), after ``lines``;
- ``stderr``: strings written to stderr, one line each;
- ``pause_sec``: seconds to sleep after the lines (simulates a long stage);
- ``exit_code``: process exit code after the pause (default 0);
- ``grandchild``: if true, start a child process that inherits stdout and sleeps for ten
  minutes, to check that cancelling kills the whole tree;
- ``pidfile``: path where the pids of this process and of the grandchild are written as a
  JSON list, once they exist (the file is replaced atomically);
- ``argfile``: path where the argument vector after the script name is written as JSON.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

_GRANDCHILD_CODE = "import time; time.sleep(600)"


def _write_atomic(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` through a temporary file, so readers never see a partial file."""
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def main() -> int:
    """Replay the scenario given as the first argument and return the exit code."""
    argument = sys.argv[1]
    if argument.startswith("@"):
        # A scenario too large for the command line is stored in a file named after "@".
        argument = Path(argument[1:]).read_text(encoding="utf-8")
    spec = json.loads(argument)
    if spec.get("argfile"):
        _write_atomic(Path(spec["argfile"]), json.dumps(sys.argv[2:]))
    pids = [os.getpid()]
    if spec.get("grandchild"):
        child = subprocess.Popen([sys.executable, "-c", _GRANDCHILD_CODE])
        pids.append(child.pid)
    if spec.get("pidfile"):
        _write_atomic(Path(spec["pidfile"]), json.dumps(pids))
    for line in spec.get("lines", []):
        sys.stdout.buffer.write((line + "\n").encode("utf-8"))
        sys.stdout.buffer.flush()
    for raw in spec.get("raw_hex", []):
        sys.stdout.buffer.write(bytes.fromhex(raw))
        sys.stdout.buffer.flush()
    for line in spec.get("stderr", []):
        sys.stderr.buffer.write((line + "\n").encode("utf-8"))
        sys.stderr.buffer.flush()
    time.sleep(float(spec.get("pause_sec", 0)))
    return int(spec.get("exit_code", 0))


if __name__ == "__main__":
    sys.exit(main())
