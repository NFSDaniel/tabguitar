"""Tests for tabstudio.app and the dialog and export routes of tabstudio.server.

No test opens a real window: the dialogs are fakes and pywebview is never imported.
"""

import gc
import logging
import os
import secrets
import subprocess
import sys
import threading
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from starlette.testclient import TestClient
from tabstudio import app as desktop
from tabstudio import paths, server

PORT = 51234
TOKEN = "test-token-0123456789abcdefghijklmnopqrstuvwxyz"
BASE_URL = f"http://127.0.0.1:{PORT}"
AUTH = {"X-TabStudio-Token": TOKEN}
BACKEND_DIR = Path(__file__).resolve().parents[1]


class FakeDialogs:
    """A DialogProvider that answers with fixed values and records what it was asked."""

    def __init__(self, open_result: str | None = None, save_result: str | None = None) -> None:
        """Store the answers the fake gives when asked."""
        self.open_result = open_result
        self.save_result = save_result
        self.opened = 0
        self.suggested: list[str] = []

    def open_audio(self) -> str | None:
        """Record the call and return the configured open answer."""
        self.opened += 1
        return self.open_result

    def save_export(self, suggested_name: str) -> str | None:
        """Record the suggested name and return the configured save answer."""
        self.suggested.append(suggested_name)
        return self.save_result


def _client(dialogs: server.DialogProvider | None) -> TestClient:
    """Return a test client for an application with the given dialogs."""
    return TestClient(server.create_app(TOKEN, PORT, dialogs=dialogs), base_url=BASE_URL)


@pytest.fixture
def root_logger_restored() -> object:
    """Remove the handlers a test added to the root logger and restore its level."""
    root = logging.getLogger()
    before_handlers = list(root.handlers)
    before_level = root.level
    yield root
    for handler in list(root.handlers):
        if handler not in before_handlers:
            root.removeHandler(handler)
            handler.close()
    root.setLevel(before_level)


# build_url


@pytest.mark.parametrize("token", ["abc", "a-b_c", secrets.token_urlsafe(32)])
def test_build_url_keeps_a_urlsafe_token_unchanged(token: str) -> None:
    assert desktop.build_url(PORT, token) == f"http://127.0.0.1:{PORT}/?t={token}"


def test_build_url_has_no_extra_components() -> None:
    token = secrets.token_urlsafe(32)
    parts = urlsplit(desktop.build_url(PORT, token))
    assert (parts.scheme, parts.netloc, parts.path, parts.fragment) == (
        "http",
        f"127.0.0.1:{PORT}",
        "/",
        "",
    )
    assert parse_qs(parts.query) == {"t": [token]}


def test_build_url_percent_encodes_unsafe_characters() -> None:
    url = desktop.build_url(PORT, "a b+/")
    assert parse_qs(urlsplit(url).query) == {"t": ["a b+/"]}
    assert "/" not in urlsplit(url).query


# file-type filters


def test_audio_filter_lists_the_four_supported_formats() -> None:
    assert desktop.audio_file_types() == ("Audio files (*.mp3;*.wav;*.flac;*.ogg)",)


def test_export_filter_covers_every_allowed_export_extension() -> None:
    joined = ";".join(desktop.export_file_types())
    for extension in server.EXPORT_EXTENSIONS:
        assert f"*{extension}" in joined


# single instance


def test_first_instance_is_allowed_and_nothing_is_shown() -> None:
    shown: list[str] = []
    assert desktop.claim_single_instance(lambda name: False, shown.append) is True
    assert shown == []


def test_second_instance_is_refused_with_the_message() -> None:
    shown: list[str] = []
    assert desktop.claim_single_instance(lambda name: True, shown.append) is False
    assert shown == [desktop.ALREADY_RUNNING_MESSAGE]
    assert "already running" in desktop.ALREADY_RUNNING_MESSAGE


def test_single_instance_uses_the_named_mutex() -> None:
    names: list[str] = []
    desktop.claim_single_instance(lambda name: names.append(name) or False, lambda m: None)
    assert names == [desktop.MUTEX_NAME]


def test_broken_mutex_does_not_block_startup() -> None:
    def broken(name: str) -> bool:
        raise OSError("no mutex")

    shown: list[str] = []
    assert desktop.claim_single_instance(broken, shown.append) is True
    assert shown == []


def test_main_exits_with_message_when_already_running(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    shown: list[str] = []

    def fail_start(**kwargs: object) -> None:
        raise AssertionError("the server must not start for a second instance")

    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(desktop, "configure_logging", lambda logs: logs)
    monkeypatch.setattr(desktop, "_create_named_mutex", lambda name: True)
    monkeypatch.setattr(desktop, "_show_already_running", shown.append)
    monkeypatch.setattr(server, "start_server", fail_start)
    assert desktop.main() == desktop.EXIT_ALREADY_RUNNING
    assert shown == [desktop.ALREADY_RUNNING_MESSAGE]


# logging


def test_configure_logging_adds_a_rotating_file_handler(
    tmp_path: Path, root_logger_restored: logging.Logger
) -> None:
    logs = tmp_path / "logs"
    log_path = desktop.configure_logging(logs)
    assert log_path == logs / "app.log"
    assert log_path.is_file()
    handlers = [h for h in root_logger_restored.handlers if isinstance(h, RotatingFileHandler)]
    assert any(
        os.path.abspath(h.baseFilename) == os.path.abspath(log_path)
        and h.maxBytes == desktop.LOG_MAX_BYTES
        and h.backupCount == desktop.LOG_BACKUP_COUNT
        for h in handlers
    )


def test_configure_logging_writes_records_to_the_file(
    tmp_path: Path, root_logger_restored: logging.Logger
) -> None:
    log_path = desktop.configure_logging(tmp_path / "logs")
    logging.getLogger("tabstudio.test").info("hello from the test")
    for handler in root_logger_restored.handlers:
        handler.flush()
    assert "hello from the test" in log_path.read_text(encoding="utf-8")


def test_configure_logging_twice_adds_one_handler(
    tmp_path: Path, root_logger_restored: logging.Logger
) -> None:
    desktop.configure_logging(tmp_path / "logs")
    desktop.configure_logging(tmp_path / "logs")
    count = sum(isinstance(h, RotatingFileHandler) for h in root_logger_restored.handlers)
    assert count == 1


# AppUserModelID


def test_app_user_model_id_is_passed_to_the_setter() -> None:
    received: list[str] = []

    def setter(model_id: str) -> int:
        received.append(model_id)
        return 0

    assert desktop.set_app_user_model_id(setter=setter) is True
    assert received == [desktop.APP_USER_MODEL_ID]


def test_app_user_model_id_failure_is_tolerated() -> None:
    def raising(model_id: str) -> int:
        raise OSError("shell32 missing")

    assert desktop.set_app_user_model_id(setter=raising) is False


def test_app_user_model_id_error_hresult_is_reported_as_false() -> None:
    assert desktop.set_app_user_model_id(setter=lambda model_id: -2147467259) is False


# dialog provider


@pytest.mark.parametrize(
    ("result", "expected"),
    [(None, None), ((), None), ("C:/a.mp3", "C:/a.mp3"), (("C:/a.wav",), "C:/a.wav")],
)
def test_first_path_of_a_dialog_answer(result: object, expected: str | None) -> None:
    assert desktop._first_path(result) == expected


def test_webview_dialogs_without_a_window_answer_503(tmp_path: Path) -> None:
    client = _client(desktop.WebViewDialogs())
    response = client.post("/api/dialog/open-audio", headers=AUTH)
    assert response.status_code == 503
    export = client.post("/api/export?name=a.gp", headers=AUTH, content=b"x")
    assert export.status_code == 503


# sanitize_export_name


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("../../evil\\x:y*.gp5", "xy.gp5"),
        ("a\x01b.txt", "ab.txt"),
        ("CON.txt", "_CON.txt"),
        ("My Song.GP", "My Song.gp"),
        ("a.b.txt", "a.b.txt"),
        ("C:\\Users\\me\\tab.gp5", "tab.gp5"),
    ],
)
def test_export_name_is_sanitised(raw: str, expected: str) -> None:
    assert server.sanitize_export_name(raw) == expected


@pytest.mark.parametrize("raw", ["song.exe", "noext", "", "...", ".txt", "x/", "y.gp.exe"])
def test_export_name_without_allowed_extension_is_refused(raw: str) -> None:
    assert server.sanitize_export_name(raw) is None


# /api/dialog/open-audio


def test_open_audio_without_token_is_unauthorized() -> None:
    response = _client(FakeDialogs("C:/x.mp3")).post("/api/dialog/open-audio")
    assert response.status_code == 401


def test_open_audio_with_wrong_host_is_forbidden() -> None:
    response = _client(FakeDialogs("C:/x.mp3")).post(
        "/api/dialog/open-audio", headers={**AUTH, "Host": "evil.example:51234"}
    )
    assert response.status_code == 403


def test_open_audio_returns_the_chosen_path() -> None:
    dialogs = FakeDialogs(open_result="C:/music/song.flac")
    response = _client(dialogs).post("/api/dialog/open-audio", headers=AUTH)
    assert response.status_code == 200
    assert response.json() == {"path": "C:/music/song.flac"}
    assert dialogs.opened == 1


def test_open_audio_cancelled_returns_null() -> None:
    response = _client(FakeDialogs(open_result=None)).post("/api/dialog/open-audio", headers=AUTH)
    assert response.json() == {"path": None}


def test_open_audio_without_provider_answers_503() -> None:
    response = _client(None).post("/api/dialog/open-audio", headers=AUTH)
    assert response.status_code == 503


# /api/export


def test_export_without_token_is_unauthorized(tmp_path: Path) -> None:
    response = _client(FakeDialogs(save_result=str(tmp_path / "a.gp"))).post(
        "/api/export?name=a.gp", content=b"x"
    )
    assert response.status_code == 401


def test_export_with_wrong_host_is_forbidden(tmp_path: Path) -> None:
    response = _client(FakeDialogs(save_result=str(tmp_path / "a.gp"))).post(
        "/api/export?name=a.gp",
        headers={**AUTH, "Host": "evil.example:51234"},
        content=b"x",
    )
    assert response.status_code == 403


def test_export_writes_the_exact_bytes_to_the_chosen_path(tmp_path: Path) -> None:
    target = tmp_path / "chosen.gp5"
    body = bytes(range(256)) * 64 + b"\r\n\x00\xff"
    dialogs = FakeDialogs(save_result=str(target))
    response = _client(dialogs).post("/api/export?name=song.gp5", headers=AUTH, content=body)
    assert response.status_code == 200
    assert response.json() == {"saved_path": str(target)}
    assert target.read_bytes() == body
    assert dialogs.suggested == ["song.gp5"]
    assert not (tmp_path / "chosen.gp5.tmp").exists()


def test_export_cancelled_writes_nothing(tmp_path: Path) -> None:
    response = _client(FakeDialogs(save_result=None)).post(
        "/api/export?name=song.txt", headers=AUTH, content=b"tab"
    )
    assert response.json() == {"saved_path": None}
    assert list(tmp_path.iterdir()) == []


def test_export_uses_sanitised_name_in_the_dialog(tmp_path: Path) -> None:
    dialogs = FakeDialogs(save_result=str(tmp_path / "x.txt"))
    _client(dialogs).post(
        "/api/export?name=..%2F..%2Fevil%5Cx%3Ay*.txt", headers=AUTH, content=b"tab"
    )
    assert dialogs.suggested == ["xy.txt"]


def test_export_without_name_uses_the_default_name(tmp_path: Path) -> None:
    dialogs = FakeDialogs(save_result=str(tmp_path / "x.txt"))
    _client(dialogs).post("/api/export", headers=AUTH, content=b"tab")
    assert dialogs.suggested == [server.DEFAULT_EXPORT_NAME]


def test_export_with_bad_extension_is_refused_before_the_dialog(tmp_path: Path) -> None:
    dialogs = FakeDialogs(save_result=str(tmp_path / "x.exe"))
    response = _client(dialogs).post("/api/export?name=song.exe", headers=AUTH, content=b"x")
    assert response.status_code == 400
    assert dialogs.suggested == []
    assert list(tmp_path.iterdir()) == []


def test_export_to_a_path_with_bad_extension_writes_nothing(tmp_path: Path) -> None:
    dialogs = FakeDialogs(save_result=str(tmp_path / "x.exe"))
    response = _client(dialogs).post("/api/export?name=song.txt", headers=AUTH, content=b"x")
    assert response.status_code == 400
    assert list(tmp_path.iterdir()) == []


def test_export_oversize_body_is_refused_with_413(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server, "EXPORT_MAX_BYTES", 16)
    dialogs = FakeDialogs(save_result=str(tmp_path / "x.txt"))
    client = _client(dialogs)
    declared = client.post("/api/export?name=a.txt", headers=AUTH, content=b"x" * 17)
    assert declared.status_code == 413
    streamed = client.post(
        "/api/export?name=a.txt", headers=AUTH, content=iter([b"x" * 10, b"x" * 10])
    )
    assert streamed.status_code == 413
    assert dialogs.suggested == []
    assert list(tmp_path.iterdir()) == []


def test_export_at_the_size_limit_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server, "EXPORT_MAX_BYTES", 16)
    target = tmp_path / "x.txt"
    response = _client(FakeDialogs(save_result=str(target))).post(
        "/api/export?name=a.txt", headers=AUTH, content=b"x" * 16
    )
    assert response.status_code == 200
    assert target.read_bytes() == b"x" * 16


def test_export_empty_body_is_refused(tmp_path: Path) -> None:
    dialogs = FakeDialogs(save_result=str(tmp_path / "x.txt"))
    response = _client(dialogs).post("/api/export?name=a.txt", headers=AUTH, content=b"")
    assert response.status_code == 400
    assert dialogs.suggested == []


def test_export_without_provider_answers_503() -> None:
    response = _client(None).post("/api/export?name=a.txt", headers=AUTH, content=b"x")
    assert response.status_code == 503


# desktop module import


def test_importing_the_app_module_does_not_import_webview() -> None:
    code = "import sys; import tabstudio.app; print('webview' in sys.modules)"
    completed = subprocess.run(
        [sys.executable, "-c", code],
        cwd=BACKEND_DIR,
        capture_output=True,
        text=True,
        timeout=120,
        check=True,
    )
    assert completed.stdout.strip() == "False"


# Review fixes: real server, main(), dialogs, sanitiser, atomic write


class BlockingDialogs(FakeDialogs):
    """A dialog provider whose Open dialog waits until the test releases it."""

    def __init__(self, started: threading.Event, release: threading.Event) -> None:
        """Keep the two events that coordinate the test with the blocked dialog."""
        super().__init__()
        self.started = started
        self.release = release

    def open_audio(self) -> str | None:
        """Signal that the dialog is open, then block until released."""
        self.started.set()
        self.release.wait(10)
        return "C:/music/slow.mp3"


class BrokenJobs:
    """A job manager whose shutdown always fails."""

    def shutdown(self) -> None:
        """Fail the way a stuck worker process might."""
        raise RuntimeError("cannot kill the worker")


class FakeWindow:
    """A window stand-in that records overlapping dialog calls."""

    def __init__(self, fail: bool = False) -> None:
        """Create a window; ``fail`` makes every dialog raise."""
        self.fail = fail
        self.active = 0
        self.max_active = 0
        self._lock = threading.Lock()

    def create_file_dialog(self, dialog_type: Any, **options: Any) -> None:
        """Count concurrent calls; raise when configured to fail."""
        if self.fail:
            raise RuntimeError("window closed")
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        time.sleep(0.05)
        with self._lock:
            self.active -= 1


class FakeHandle:
    """A stand-in for ServerHandle that only counts stop calls."""

    port = PORT
    token = TOKEN

    def __init__(self, stop_error: Exception | None = None) -> None:
        """Remember whether stop should fail."""
        self.stopped = 0
        self.stop_error = stop_error

    def stop(self) -> None:
        """Count the call and optionally raise."""
        self.stopped += 1
        if self.stop_error is not None:
            raise self.stop_error


@pytest.fixture
def main_fakes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> dict[str, Any]:
    """Replace everything main() touches with recorders; return them in one dict."""
    state: dict[str, Any] = {
        "runtime": 0,
        "logs": [],
        "aumid": [],
        "mutex_existing": False,
        "window_fail": False,
        "started_with": [],
        "windows": [],
        "handle": FakeHandle(),
    }

    def fake_runtime() -> None:
        state["runtime"] += 1

    def fake_logging(logs: Path, **kwargs: Any) -> Path:
        state["logs"].append(logs)
        return logs / "app.log"

    def fake_mutex(name: str) -> bool:
        return state["mutex_existing"]

    def fake_aumid(model_id: str = desktop.APP_USER_MODEL_ID, setter: Any = None) -> bool:
        state["aumid"].append(model_id)
        return True

    def fake_start(job_manager: Any = None, dialogs: Any = None) -> FakeHandle:
        state["started_with"].append(dialogs)
        return state["handle"]

    def fake_run(url: str, dialogs: Any) -> None:
        state["windows"].append((url, dialogs))
        if state["window_fail"]:
            raise RuntimeError("WebView2 is missing")

    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(paths, "configure_runtime_env", fake_runtime)
    monkeypatch.setattr(desktop, "configure_logging", fake_logging)
    monkeypatch.setattr(desktop, "_create_named_mutex", fake_mutex)
    monkeypatch.setattr(desktop, "_show_already_running", lambda message: None)
    monkeypatch.setattr(desktop, "set_app_user_model_id", fake_aumid)
    monkeypatch.setattr(desktop, "_run_window", fake_run)
    monkeypatch.setattr(server, "start_server", fake_start)
    return state


def test_main_runs_the_window_then_stops_the_server(main_fakes: dict[str, Any]) -> None:
    assert desktop.main() == 0
    assert main_fakes["runtime"] == 1
    assert len(main_fakes["logs"]) == 1
    assert main_fakes["aumid"] == [desktop.APP_USER_MODEL_ID]
    (dialogs,) = main_fakes["started_with"]
    assert isinstance(dialogs, desktop.WebViewDialogs)
    ((url, window_dialogs),) = main_fakes["windows"]
    assert url == desktop.build_url(PORT, TOKEN)
    assert window_dialogs is dialogs
    assert main_fakes["handle"].stopped == 1


def test_main_stops_the_server_when_the_window_fails(main_fakes: dict[str, Any]) -> None:
    main_fakes["window_fail"] = True
    assert desktop.main() == 1
    assert main_fakes["handle"].stopped == 1


def test_main_survives_a_failing_stop(main_fakes: dict[str, Any]) -> None:
    main_fakes["handle"] = FakeHandle(stop_error=RuntimeError("stuck"))
    assert desktop.main() == 0
    assert main_fakes["handle"].stopped == 1


def test_main_second_instance_exits_before_any_server_starts(main_fakes: dict[str, Any]) -> None:
    main_fakes["mutex_existing"] = True
    assert desktop.main() == 3
    assert desktop.EXIT_ALREADY_RUNNING == 3
    assert main_fakes["started_with"] == []
    assert main_fakes["windows"] == []
    assert main_fakes["aumid"] == []


def test_start_server_passes_dialogs_to_the_live_route() -> None:
    handle = server.start_server(dialogs=FakeDialogs(open_result="C:/music/a.wav"))
    try:
        with httpx.Client(timeout=10) as client:
            response = client.post(
                f"http://127.0.0.1:{handle.port}/api/dialog/open-audio",
                headers={"X-TabStudio-Token": handle.token},
            )
        assert response.status_code == 200
        assert response.json() == {"path": "C:/music/a.wav"}
    finally:
        handle.stop()


def test_stop_still_stops_the_server_when_killing_the_job_fails() -> None:
    handle = server.start_server(job_manager=BrokenJobs())  # type: ignore[arg-type]
    with pytest.raises(RuntimeError, match="cannot kill"):
        handle.stop()
    assert not handle._thread.is_alive()
    assert handle._sock.fileno() == -1


def test_blocked_dialog_does_not_block_other_requests() -> None:
    started = threading.Event()
    release = threading.Event()
    handle = server.start_server(dialogs=BlockingDialogs(started, release))
    url = f"http://127.0.0.1:{handle.port}"
    auth = {"X-TabStudio-Token": handle.token}
    results: dict[str, httpx.Response] = {}

    def open_dialog() -> None:
        with httpx.Client(timeout=20) as client:
            results["open"] = client.post(f"{url}/api/dialog/open-audio", headers=auth)

    worker = threading.Thread(target=open_dialog)
    try:
        worker.start()
        assert started.wait(10)
        with httpx.Client(timeout=5) as client:
            health = client.get(f"{url}/api/health", headers=auth)
        assert health.status_code == 200
    finally:
        release.set()
        worker.join(10)
        handle.stop()
    assert results["open"].json() == {"path": "C:/music/slow.mp3"}


def test_concurrent_save_dialogs_never_overlap() -> None:
    window = FakeWindow()
    dialogs = desktop.WebViewDialogs()
    dialogs.attach(window)  # type: ignore[arg-type]
    workers = [
        threading.Thread(target=dialogs.save_export, args=(f"tab{i}.txt",)) for i in range(3)
    ]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(10)
    assert window.max_active == 1


def test_window_failure_in_a_dialog_becomes_dialog_unavailable() -> None:
    dialogs = desktop.WebViewDialogs()
    dialogs.attach(FakeWindow(fail=True))  # type: ignore[arg-type]
    with pytest.raises(server.DialogUnavailableError):
        dialogs.open_audio()
    with pytest.raises(server.DialogUnavailableError):
        dialogs.save_export("a.txt")


def test_closed_window_answers_503_over_http() -> None:
    dialogs = desktop.WebViewDialogs()
    dialogs.attach(FakeWindow(fail=True))  # type: ignore[arg-type]
    response = _client(dialogs).post("/api/dialog/open-audio", headers=AUTH)
    assert response.status_code == 503


def test_export_extension_of_the_suggestion_is_added_when_missing(tmp_path: Path) -> None:
    response = _client(FakeDialogs(save_result=str(tmp_path / "song"))).post(
        "/api/export?name=song.gp5", headers=AUTH, content=b"tab"
    )
    assert response.status_code == 200
    assert (tmp_path / "song.gp5").read_bytes() == b"tab"


def test_export_trailing_dot_is_replaced_by_the_suggested_extension(tmp_path: Path) -> None:
    response = _client(FakeDialogs(save_result=str(tmp_path / "song."))).post(
        "/api/export?name=song.txt", headers=AUTH, content=b"tab"
    )
    assert response.status_code == 200
    assert (tmp_path / "song.txt").read_bytes() == b"tab"


def test_user_typed_disallowed_extension_still_gives_400(tmp_path: Path) -> None:
    response = _client(FakeDialogs(save_result=str(tmp_path / "song.exe"))).post(
        "/api/export?name=song.txt", headers=AUTH, content=b"tab"
    )
    assert response.status_code == 400
    assert list(tmp_path.iterdir()) == []


def test_relative_path_from_the_dialog_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    response = _client(FakeDialogs(save_result="relative.txt")).post(
        "/api/export?name=a.txt", headers=AUTH, content=b"tab"
    )
    assert response.status_code == 400
    assert list(tmp_path.iterdir()) == []


def test_export_does_not_overwrite_an_existing_user_tmp_file(tmp_path: Path) -> None:
    users_file = tmp_path / "x.txt.tmp"
    users_file.write_bytes(b"keep me")
    response = _client(FakeDialogs(save_result=str(tmp_path / "x.txt"))).post(
        "/api/export?name=x.txt", headers=AUTH, content=b"tab"
    )
    assert response.status_code == 200
    assert users_file.read_bytes() == b"keep me"
    assert (tmp_path / "x.txt").read_bytes() == b"tab"


def test_failed_rename_answers_500_and_leaves_no_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_replace(src: Any, dst: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(server.os, "replace", failing_replace)
    response = _client(FakeDialogs(save_result=str(tmp_path / "x.txt"))).post(
        "/api/export?name=x.txt", headers=AUTH, content=b"tab"
    )
    assert response.status_code == 500
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("a\u202eb.txt", "ab.txt"),
        ("x\u200b.txt", "x.txt"),
        ("COM\u00b9.txt", "_COM\u00b9.txt"),
        ("lpt\u00b3.gp", "_lpt\u00b3.gp"),
        ("CONIN$.txt", "_CONIN$.txt"),
        ("clock$.txt", "_clock$.txt"),
    ],
)
def test_export_name_hides_format_chars_and_reserves_device_names(raw: str, expected: str) -> None:
    assert server.sanitize_export_name(raw) == expected


def test_export_stem_is_capped_at_120_characters() -> None:
    result = server.sanitize_export_name("a" * 300 + ".txt")
    assert result is not None
    assert result.endswith(".txt")
    assert len(result) - len(".txt") == 120


@pytest.mark.skipif(sys.platform != "win32", reason="Windows named mutex")
def test_named_mutex_reports_the_second_creation() -> None:
    name = f"Local\\TabStudio.Test.{secrets.token_hex(8)}"
    assert desktop._create_named_mutex(name) is False
    gc.collect()
    assert desktop._create_named_mutex(name) is True


def test_window_constants_match_the_spec() -> None:
    assert desktop.GUI_BACKEND == "edgechromium"
    assert desktop.WINDOW_MIN_SIZE == (1100, 700)
    assert desktop.WINDOW_BACKGROUND == "#141113"
    assert desktop.WINDOW_TITLE == "TabStudio"
