"""Tests for the library, import, job and settings endpoints of tabstudio.server.

The import tests run the fake worker of tests/support/fake_worker.py, so real subprocesses
and threads are used. Every test uses a temporary data directory.
"""

import json
import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient
from tabstudio import jobs, library, paths, server, settings, song_model
from tests.support.processes import assert_all_dead, read_pids

PORT = 51234
TOKEN = "test-token-0123456789abcdefghijklmnopqrstuvwxyz"
BASE_URL = f"http://127.0.0.1:{PORT}"
AUTH = {"X-TabStudio-Token": TOKEN}
FAKE_WORKER = Path(__file__).resolve().parent / "support" / "fake_worker.py"
SONG_A = "aaaa111122223333"
SONG_B = "bbbb444455556666"
SUMMARY_KEYS = {
    "id",
    "title",
    "artist",
    "duration_sec",
    "created_at",
    "tuning",
    "last_position_sec",
    "last_speed",
}


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the data directory at a temporary folder and return it."""
    base = tmp_path / "data"
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(base))
    return base


def _document(song_id: str, title: str) -> dict[str, Any]:
    """Return a minimal song.json v1 document."""
    return {
        "format_version": 1,
        "pipeline_version": "0.1.0",
        "song_id": song_id,
        "meta": {
            "title": title,
            "artist": "Band",
            "duration_sec": 241.3,
            "source_filename": f"{title}.mp3",
            "created_at": "2026-12-11T10:00:00Z",
        },
        "tuning": {"name": "standard", "midi": [64, 59, 55, 50, 45, 40]},
        "audio": {"sample_rate": 44100, "stems": {"guitar": "stems/guitar.flac"}},
        "time_signature": [4, 4],
        "beat_map": {"tempo_bpm_median": 120.0, "beats": []},
        "measures": [],
    }


def _add_song(song_id: str, title: str) -> None:
    """Write a song folder and index it, as an import would."""
    folder = paths.song_dir(song_id)
    folder.mkdir(parents=True, exist_ok=True)
    song = song_model.from_dict(_document(song_id, title))
    song_model.save_song(song, folder / "song.json")
    library.register(song)


def _fake_manager(spec: dict[str, Any]) -> jobs.JobManager:
    """Return a job manager whose worker replays ``spec``."""
    encoded = json.dumps(spec)
    return jobs.JobManager(
        worker_command=lambda args: [sys.executable, str(FAKE_WORKER), encoded, *args]
    )


@pytest.fixture
def make_client(
    data_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[dict[str, Any] | None], TestClient]]:
    """Return a factory of test clients; each client's job manager replays a scenario."""
    managers: list[jobs.JobManager] = []
    frontend = tmp_path / "frontend-dist"
    frontend.mkdir()
    (frontend / "index.html").write_text("<!doctype html>", encoding="utf-8")
    monkeypatch.setattr(paths, "frontend_dir", lambda: frontend)

    def make(spec: dict[str, Any] | None = None) -> TestClient:
        """Create a client whose import worker replays ``spec`` (an empty run by default)."""
        manager = _fake_manager(spec if spec is not None else {"lines": []})
        managers.append(manager)
        app = server.create_app(TOKEN, PORT, manager)
        return TestClient(app, base_url=BASE_URL)

    yield make
    for manager in managers:
        manager.shutdown()


@pytest.fixture
def client(make_client: Callable[[dict[str, Any] | None], TestClient]) -> TestClient:
    """Return a client with the default (empty) worker."""
    return make_client(None)


def _parse_events(body: str) -> list[dict[str, Any]]:
    """Return the JSON objects of the ``data:`` lines of an SSE body."""
    events = []
    for block in body.split("\n\n"):
        for line in block.split("\n"):
            if line.startswith("data: "):
                events.append(json.loads(line[len("data: ") :]))
    return events


def _start_import(client: TestClient, path: Path, **changes: Any) -> Any:
    """Post a valid import request for ``path`` and return the response."""
    body: dict[str, Any] = {"path": str(path), "tuning": "standard", "guitar_source": "guitar"}
    body.update(changes)
    return client.post("/api/import", json=body, headers=AUTH)


@pytest.fixture
def media(tmp_path: Path) -> Path:
    """Return an existing audio file path."""
    path = tmp_path / "track.mp3"
    path.write_bytes(b"x")
    return path


# Authentication and Host checks on every new endpoint

NEW_ENDPOINTS = [
    ("GET", "/api/songs", None),
    ("GET", f"/api/songs/{SONG_A}", None),
    ("PATCH", f"/api/songs/{SONG_A}", {"title": "x"}),
    ("DELETE", f"/api/songs/{SONG_A}", None),
    ("POST", "/api/import", {"path": "C:/x.mp3", "tuning": "standard", "guitar_source": "guitar"}),
    ("GET", "/api/jobs/abc/events", None),
    ("POST", "/api/jobs/abc/cancel", None),
    ("GET", "/api/settings", None),
    ("PUT", "/api/settings", {"latency_offset_ms": 0, "default_tuning": "standard"}),
]


@pytest.mark.parametrize(("method", "path", "body"), NEW_ENDPOINTS)
def test_new_endpoints_require_the_token(
    client: TestClient, method: str, path: str, body: Any
) -> None:
    response = client.request(method, path, json=body)
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path", "body"), NEW_ENDPOINTS)
def test_new_endpoints_reject_a_wrong_host(
    client: TestClient, method: str, path: str, body: Any
) -> None:
    response = client.request(method, path, json=body, headers={**AUTH, "Host": "evil.test"})
    assert response.status_code == 403


def test_wrong_token_is_unauthorized_for_sse(client: TestClient) -> None:
    assert client.get("/api/jobs/abc/events?t=wrong").status_code == 401


# Library: list, get, patch, delete


def test_song_list_is_newest_first_and_searchable(client: TestClient) -> None:
    _add_song(SONG_A, "Alpha Blues")
    _add_song(SONG_B, "Beta Rock")
    response = client.get("/api/songs", headers=AUTH)
    assert response.status_code == 200
    rows = response.json()
    assert {row["id"] for row in rows} == {SONG_A, SONG_B}
    assert set(rows[0]) == SUMMARY_KEYS
    found = client.get("/api/songs?q=beta", headers=AUTH).json()
    assert [row["id"] for row in found] == [SONG_B]


def test_get_song_returns_song_json(client: TestClient) -> None:
    _add_song(SONG_A, "Alpha")
    response = client.get(f"/api/songs/{SONG_A}", headers=AUTH)
    assert response.status_code == 200
    assert response.json()["song_id"] == SONG_A
    assert response.json()["meta"]["title"] == "Alpha"


@pytest.mark.parametrize("song_id", ["missing123", "bad.id"])
def test_unknown_or_invalid_song_ids_are_not_found(client: TestClient, song_id: str) -> None:
    assert client.get(f"/api/songs/{song_id}", headers=AUTH).status_code == 404
    assert (
        client.patch(f"/api/songs/{song_id}", json={"title": "x"}, headers=AUTH).status_code == 404
    )
    assert client.delete(f"/api/songs/{song_id}", headers=AUTH).status_code == 404


def test_encoded_slash_song_id_never_reaches_a_handler(client: TestClient) -> None:
    """An id that decodes to a path (``../secret``) is answered by the JSON fallback only."""
    assert client.get("/api/songs/..%2Fsecret", headers=AUTH).status_code == 404
    assert (
        client.patch("/api/songs/..%2Fsecret", json={"title": "x"}, headers=AUTH).status_code != 200
    )
    assert client.delete("/api/songs/..%2Fsecret", headers=AUTH).status_code != 204


def test_patch_updates_index_and_song_json(client: TestClient, data_dir: Path) -> None:
    _add_song(SONG_A, "Old")
    response = client.patch(
        f"/api/songs/{SONG_A}",
        json={"title": "New", "artist": "Other", "last_position_sec": 12.5, "last_speed": 0.75},
        headers=AUTH,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["title"] == "New"
    assert body["last_speed"] == 0.75
    assert body["last_position_sec"] == 12.5
    stored = json.loads((paths.song_dir(SONG_A) / "song.json").read_text(encoding="utf-8"))
    assert stored["meta"]["title"] == "New"
    assert stored["meta"]["artist"] == "Other"


@pytest.mark.parametrize(
    "body",
    [
        {"title": ""},
        {"title": 5},
        {"last_speed": 0},
        {"last_speed": 17},
        {"last_position_sec": -1},
        {"last_position_sec": True},
        {"artist": None},
        {"tuning": "eb"},
        [],
    ],
)
def test_patch_rejects_invalid_values(client: TestClient, body: Any) -> None:
    _add_song(SONG_A, "Alpha")
    response = client.patch(f"/api/songs/{SONG_A}", json=body, headers=AUTH)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_patch_rejects_invalid_json(client: TestClient) -> None:
    _add_song(SONG_A, "Alpha")
    response = client.patch(
        f"/api/songs/{SONG_A}",
        content=b"{not json",
        headers={**AUTH, "content-type": "application/json"},
    )
    assert response.status_code == 400


def test_patch_of_unknown_song_is_not_found(client: TestClient) -> None:
    response = client.patch(f"/api/songs/{SONG_B}", json={"title": "x"}, headers=AUTH)
    assert response.status_code == 404


def test_delete_removes_folder_and_row(client: TestClient) -> None:
    _add_song(SONG_A, "Alpha")
    assert client.delete(f"/api/songs/{SONG_A}", headers=AUTH).status_code == 204
    assert not paths.song_dir(SONG_A).exists()
    assert client.get(f"/api/songs/{SONG_A}", headers=AUTH).status_code == 404
    assert client.delete(f"/api/songs/{SONG_A}", headers=AUTH).status_code == 404


# Import validation


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"path": 7, "tuning": "standard", "guitar_source": "guitar"},
        {"path": "x", "tuning": "standard"},
        {"path": "x", "tuning": "xx", "guitar_source": "guitar"},
        {"path": "x", "tuning": "standard", "guitar_source": "vocals"},
        {"path": "x", "tuning": "standard", "guitar_source": "guitar", "beat_source": "drums"},
        {"path": "x", "tuning": "standard", "guitar_source": "guitar", "title": 3},
        {"path": "x", "tuning": "standard", "guitar_source": "guitar", "title": "a\nb"},
        [],
        {"path": "x", "tuning": "standard", "guitar_source": "guitar", "x": 1},
        {"beat_source": "drums"},
    ],
)
def test_import_rejects_bad_bodies(client: TestClient, body: Any) -> None:
    response = client.post("/api/import", json=body, headers=AUTH)
    assert response.status_code == 400


def test_import_rejects_a_missing_or_directory_path(client: TestClient, tmp_path: Path) -> None:
    assert _start_import(client, tmp_path / "nope.mp3").status_code == 400
    assert _start_import(client, tmp_path).status_code == 400


def test_import_rejects_invalid_json(client: TestClient) -> None:
    response = client.post(
        "/api/import", content=b"{", headers={**AUTH, "content-type": "application/json"}
    )
    assert response.status_code == 400


def test_oversized_body_is_refused(client: TestClient) -> None:
    response = client.post(
        "/api/import",
        content=b"{" + b" " * (70 * 1024) + b"}",
        headers={**AUTH, "content-type": "application/json"},
    )
    assert response.status_code == 413


# Import, events and cancel


def test_import_streams_exact_events_with_query_token(
    make_client: Callable[[dict[str, Any] | None], TestClient], media: Path, data_dir: Path
) -> None:
    song_folder = paths.song_dir(SONG_A)
    song_folder.mkdir(parents=True)
    song_model.save_song(
        song_model.from_dict(_document(SONG_A, "Alpha")), song_folder / "song.json"
    )
    done = {"type": "done", "song_id": SONG_A}
    start = {"type": "stage", "stage": "decode", "state": "start"}
    client = make_client({"lines": [json.dumps(start), json.dumps(done)]})

    job_id = _start_import(client, media).json()["job_id"]
    response = client.get(f"/api/jobs/{job_id}/events?t={TOKEN}")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.text == (f"data: {json.dumps(start)}\n\ndata: {json.dumps(done)}\n\n")
    late = client.get(f"/api/jobs/{job_id}/events", headers=AUTH)
    assert _parse_events(late.text) == [start, done]
    assert library.get(SONG_A) is not None


def test_second_import_is_conflict_until_cancelled(
    make_client: Callable[[dict[str, Any] | None], TestClient], media: Path, tmp_path: Path
) -> None:
    spec = {
        "lines": [json.dumps({"type": "stage", "stage": "decode", "state": "start"})],
        "pause_sec": 600,
        "pidfile": str(tmp_path / "pids.json"),
    }
    client = make_client(spec)
    job_id = _start_import(client, media).json()["job_id"]
    busy = _start_import(client, media)
    assert busy.status_code == 409
    assert busy.json()["error"] == "busy"

    assert client.post(f"/api/jobs/{job_id}/cancel", headers=AUTH).status_code == 204
    events = _parse_events(client.get(f"/api/jobs/{job_id}/events", headers=AUTH).text)
    assert events[-1] == {"type": "cancelled"}
    assert _start_import(client, media).status_code == 200


def test_cancelled_stream_ends_with_cancelled_event(
    make_client: Callable[[dict[str, Any] | None], TestClient], media: Path, tmp_path: Path
) -> None:
    spec = {"lines": [], "pause_sec": 600, "pidfile": str(tmp_path / "pids.json")}
    client = make_client(spec)
    job_id = _start_import(client, media).json()["job_id"]
    response = client.post(f"/api/jobs/{job_id}/cancel", headers=AUTH)
    assert response.status_code == 204
    stream = client.get(f"/api/jobs/{job_id}/events", headers=AUTH)
    assert _parse_events(stream.text) == [{"type": "cancelled"}]


def test_unknown_job_is_not_found(client: TestClient) -> None:
    assert client.get("/api/jobs/nope/events", headers=AUTH).status_code == 404
    assert client.post("/api/jobs/nope/cancel", headers=AUTH).status_code == 404


def test_silent_job_sends_keep_alive_comments(
    monkeypatch: pytest.MonkeyPatch,
    make_client: Callable[[dict[str, Any] | None], TestClient],
    media: Path,
) -> None:
    monkeypatch.setattr(server, "SSE_KEEPALIVE_SEC", 0.05)
    client = make_client({"lines": [], "pause_sec": 0.4, "exit_code": 1})
    job_id = _start_import(client, media).json()["job_id"]
    body = client.get(f"/api/jobs/{job_id}/events", headers=AUTH).text
    assert ": keep-alive\n\n" in body
    assert _parse_events(body)[-1]["type"] == "error"


def test_events_survive_non_ascii_titles(
    make_client: Callable[[dict[str, Any] | None], TestClient], media: Path
) -> None:
    error = {"type": "error", "code": "decode_failed", "message": "Fișierul ești", "log": None}
    client = make_client({"lines": [json.dumps(error)], "exit_code": 1})
    job_id = _start_import(client, media).json()["job_id"]
    body = client.get(f"/api/jobs/{job_id}/events", headers=AUTH).text
    assert _parse_events(body) == [error]


# Settings


def test_settings_default_then_round_trip(client: TestClient, data_dir: Path) -> None:
    defaults = client.get("/api/settings", headers=AUTH)
    assert defaults.json() == {"latency_offset_ms": 0, "default_tuning": "standard"}

    saved = client.put(
        "/api/settings",
        json={"latency_offset_ms": -150, "default_tuning": "dropd"},
        headers=AUTH,
    )
    assert saved.status_code == 200
    assert saved.json() == {"latency_offset_ms": -150, "default_tuning": "dropd"}
    assert client.get("/api/settings", headers=AUTH).json()["default_tuning"] == "dropd"
    stored = json.loads((data_dir / "settings.json").read_text(encoding="utf-8"))
    assert stored == {"latency_offset_ms": -150, "default_tuning": "dropd"}
    assert not (data_dir / "settings.json.tmp").exists()


@pytest.mark.parametrize(
    "body",
    [
        {"latency_offset_ms": 151, "default_tuning": "standard"},
        {"latency_offset_ms": -151, "default_tuning": "standard"},
        {"latency_offset_ms": 1.5, "default_tuning": "standard"},
        {"latency_offset_ms": "10", "default_tuning": "standard"},
        {"latency_offset_ms": True, "default_tuning": "standard"},
        {"latency_offset_ms": 0, "default_tuning": "open-g"},
        {"latency_offset_ms": 0},
        {"default_tuning": "standard"},
        {"latency_offset_ms": 0, "default_tuning": "standard", "theme": "dark"},
        ["standard"],
        {"latency_offset_ms": 0, "default_tuning": ["standard"]},
        {"latency_offset_ms": 0, "default_tuning": None},
    ],
)
def test_settings_reject_invalid_bodies_and_keep_the_file_absent(
    client: TestClient, data_dir: Path, body: Any
) -> None:
    response = client.put("/api/settings", json=body, headers=AUTH)
    assert response.status_code == 400
    assert not (data_dir / "settings.json").exists()


def test_corrupt_settings_file_falls_back_to_defaults(client: TestClient, data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    (data_dir / "settings.json").write_text("{broken", encoding="utf-8")
    assert client.get("/api/settings", headers=AUTH).json() == {
        "latency_offset_ms": 0,
        "default_tuning": "standard",
    }


@pytest.mark.parametrize(
    "path",
    [
        r"\\server\share\track.mp3",
        "\\\\?\\C:\\track.mp3",
        "\\\\.\\C:\\track.mp3",
        "//server/share/track.mp3",
    ],
)
def test_import_refuses_unc_and_device_paths(client: TestClient, path: str) -> None:
    response = _start_import(client, Path(path))
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_deeply_nested_json_is_a_bad_request(client: TestClient) -> None:
    _add_song(SONG_A, "Alpha")
    # 30 000 levels fit under the 64 KiB body limit and far exceed the parser's recursion limit.
    body = b"[" * 30_000 + b"]" * 30_000
    response = client.patch(
        f"/api/songs/{SONG_A}",
        content=body,
        headers={**AUTH, "content-type": "application/json"},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_delete_during_an_import_answers_busy(
    make_client: Callable[[dict[str, Any] | None], TestClient], media: Path
) -> None:
    _add_song(SONG_A, "Alpha")
    client = make_client({"lines": [], "pause_sec": 600})
    job_id = _start_import(client, media).json()["job_id"]
    try:
        response = client.delete(f"/api/songs/{SONG_A}", headers=AUTH)
        assert response.status_code == 409
        assert response.json()["error"] == "busy"
        assert paths.song_dir(SONG_A).is_dir()
    finally:
        client.post(f"/api/jobs/{job_id}/cancel", headers=AUTH)


def test_delete_with_a_locked_file_is_a_json_error_and_nothing_is_half_removed(
    client: TestClient, data_dir: Path
) -> None:
    _add_song(SONG_A, "Alpha")
    song_file = paths.song_dir(SONG_A) / "song.json"
    with song_file.open("rb"):
        response = client.delete(f"/api/songs/{SONG_A}", headers=AUTH)
        if response.status_code != 204:
            # Windows refuses to rename a folder with an open file, which is a lock (409).
            assert response.status_code == (409 if sys.platform == "win32" else 500)
            assert set(response.json()) == {"error", "message"}
            assert str(data_dir) not in response.text
            assert client.get(f"/api/songs/{SONG_A}", headers=AUTH).status_code == 200
            assert any(row["id"] == SONG_A for row in client.get("/api/songs", headers=AUTH).json())
            assert not (paths.library_dir() / f"{SONG_A}.deleting").exists()
            assert paths.song_dir(SONG_A).is_dir()
    if response.status_code != 204:
        assert client.delete(f"/api/songs/{SONG_A}", headers=AUTH).status_code == 204
    assert client.get(f"/api/songs/{SONG_A}", headers=AUTH).status_code == 404


def test_settings_save_failure_body_has_no_path(
    client: TestClient, data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_updated: settings.Settings) -> None:
        """Fail like a locked file, with its path in the message."""
        raise OSError(f"{data_dir}/settings.json is locked")

    monkeypatch.setattr(settings, "save", broken)
    response = client.put(
        "/api/settings",
        json={"latency_offset_ms": 5, "default_tuning": "eb"},
        headers=AUTH,
    )
    assert response.status_code == 500
    assert response.json()["error"] == "settings_not_saved"
    assert str(data_dir) not in response.text


def test_keep_alive_interval_is_at_most_thirty_seconds() -> None:
    assert server.SSE_KEEPALIVE_SEC <= 30


def test_stop_kills_a_running_import_and_its_grandchild(
    data_dir: Path, media: Path, tmp_path: Path
) -> None:
    pidfile = tmp_path / "pids.json"
    manager = _fake_manager(
        {"lines": [], "pause_sec": 600, "grandchild": True, "pidfile": str(pidfile)}
    )
    handle = server.start_server(manager)
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{handle.port}",
            headers={"X-TabStudio-Token": handle.token},
        ) as http:
            response = http.post(
                "/api/import",
                json={"path": str(media), "tuning": "standard", "guitar_source": "guitar"},
            )
            assert response.status_code == 200
            pids = read_pids(pidfile)
    finally:
        handle.stop()
    assert len(pids) == 2
    assert_all_dead(pids)


def test_settings_save_failure_with_a_windows_path_in_the_error(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(_updated: settings.Settings) -> None:
        """Fail with a path that must never reach the response body."""
        raise OSError("C:\\secret\\path")

    monkeypatch.setattr(settings, "save", broken)
    response = client.put(
        "/api/settings", json={"latency_offset_ms": 0, "default_tuning": "standard"}, headers=AUTH
    )
    assert response.status_code == 500
    assert "secret" not in response.text
    assert "C:" not in response.text


@pytest.mark.parametrize("extra", [{"x": 1}, {"beat_source": "drums"}])
def test_unknown_field_alone_makes_a_valid_import_fail(
    client: TestClient, media: Path, extra: dict[str, Any]
) -> None:
    """Every other field is valid and the file exists, so only the unknown field can refuse it."""
    response = _start_import(client, media, **extra)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
