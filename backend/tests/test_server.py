"""Tests for tabstudio.server. Every test uses temporary data and frontend folders."""

import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import httpx
import numpy as np
import pytest
from starlette.testclient import TestClient
from starlette.types import Message, Receive, Scope, Send
from tabstudio import audio_io, jobs, paths, server

PORT = 51234
TOKEN = "test-token-0123456789abcdefghijklmnopqrstuvwxyz"
SONG_ID = "song_abc-123"
BASE_URL = f"http://127.0.0.1:{PORT}"
AUTH = {"X-TabStudio-Token": TOKEN}
SECURITY_VALUES = {
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Embedder-Policy": "require-corp",
    "Cross-Origin-Resource-Policy": "same-origin",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}


@pytest.fixture
def data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the data directory at a temporary folder with one song in it."""
    base = tmp_path / "data"
    monkeypatch.setenv("TABSTUDIO_DATA_DIR", str(base))
    song = base / "library" / SONG_ID
    (song / "audio").mkdir(parents=True)
    samples = np.zeros((44100, 2), dtype=np.float32)
    audio_io.write_flac(song / "audio" / "mix.flac", samples, 44100)
    (song / "song.json").write_text('{"format_version": 1}', encoding="utf-8")
    (song / "notes.alphatex").write_text('\\title "x"\n.\n', encoding="utf-8")
    (song / "readme.txt").write_text("not for the UI", encoding="utf-8")
    (base / "library" / "secret.json").write_text("TOP-SECRET", encoding="utf-8")
    return base


@pytest.fixture
def frontend(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the frontend directory at a temporary build with an index and an asset."""
    root = tmp_path / "frontend-dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text("<!doctype html><title>TabStudio</title>", encoding="utf-8")
    (root / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    monkeypatch.setattr(paths, "frontend_dir", lambda: root)
    return root


@pytest.fixture
def client(data_dir: Path, frontend: Path) -> TestClient:
    """Return a test client for the application, with the request base URL on the port."""
    return TestClient(server.create_app(TOKEN, PORT), base_url=BASE_URL)


def _song() -> Path:
    """Return the folder of the test song."""
    return paths.song_dir(SONG_ID)


def _flac_size() -> int:
    """Return the size in bytes of the test FLAC file."""
    return (_song() / "audio" / "mix.flac").stat().st_size


# Authentication and Host checks


def test_api_without_token_is_unauthorized(client: TestClient) -> None:
    assert client.get("/api/health").status_code == 401


def test_api_with_wrong_token_is_unauthorized(client: TestClient) -> None:
    response = client.get("/api/health", headers={"X-TabStudio-Token": "wrong"})
    assert response.status_code == 401


def test_unknown_api_path_without_token_is_unauthorized(client: TestClient) -> None:
    assert client.get("/api/other").status_code == 401


def test_media_without_token_is_unauthorized(client: TestClient) -> None:
    assert client.get(f"/media/{SONG_ID}/audio/mix.flac").status_code == 401


def test_query_token_is_accepted_for_media(client: TestClient) -> None:
    response = client.get(f"/media/{SONG_ID}/notes.alphatex", params={"t": TOKEN})
    assert response.status_code == 200


def test_wrong_query_token_is_unauthorized(client: TestClient) -> None:
    response = client.get(f"/media/{SONG_ID}/notes.alphatex", params={"t": "nope"})
    assert response.status_code == 401


def test_duplicate_token_header_first_value_wins(client: TestClient) -> None:
    wrong_first = [("X-TabStudio-Token", "wrong"), ("X-TabStudio-Token", TOKEN)]
    right_first = [("X-TabStudio-Token", TOKEN), ("X-TabStudio-Token", "wrong")]
    assert client.get("/api/health", headers=wrong_first).status_code == 401
    assert client.get("/api/health", headers=right_first).status_code == 200


def test_health_with_token(client: TestClient) -> None:
    response = client.get("/api/health", headers=AUTH)
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["version"] == "0.1.0"


@pytest.mark.parametrize(
    "host",
    [
        "evil.example:51234",
        "127.0.0.1",
        "127.0.0.1:9999",
        "localhost",
        "[::1]:51234",
        "127.0.0.2:51234",
    ],
)
def test_wrong_host_is_forbidden(client: TestClient, host: str) -> None:
    response = client.get("/api/health", headers={**AUTH, "Host": host})
    assert response.status_code == 403


def test_localhost_host_is_accepted(client: TestClient) -> None:
    response = client.get("/api/health", headers={**AUTH, "Host": f"localhost:{PORT}"})
    assert response.status_code == 200


def test_wrong_host_is_forbidden_on_static(client: TestClient) -> None:
    response = client.get("/", headers={"Host": "evil.example"})
    assert response.status_code == 403


# Path guards, unit level: each rule on its own


@pytest.mark.parametrize("part", [".", "..", ""])
def test_guard_rejects_dot_and_empty_segments(part: str) -> None:
    assert server._is_safe_component(part) is False


@pytest.mark.parametrize("part", ["a*b", "a?b", 'a"b', "a<b", "a>b", "a|b", "a\\b", "a:b"])
def test_guard_rejects_forbidden_characters(part: str) -> None:
    assert server._is_safe_component(part) is False


@pytest.mark.parametrize("part", ["CON", "nul.txt", "COM1", "lpt9.json", "aux.flac"])
def test_guard_rejects_windows_reserved_names(part: str) -> None:
    assert server._is_safe_component(part) is False


def test_guard_accepts_names_that_only_start_like_reserved_ones() -> None:
    assert server._is_safe_component("CONFIG.json") is True
    assert server._is_safe_component("mix.flac") is True


@pytest.mark.parametrize("part", ["a.", "a ", "mix.flac."])
def test_guard_rejects_trailing_dot_or_space(part: str) -> None:
    assert server._is_safe_component(part) is False


def test_guard_rejects_control_characters() -> None:
    assert server._is_safe_component("a\x01b") is False
    assert server._is_safe_component("a\x00.json") is False


@pytest.mark.parametrize(
    "rel",
    ["", "/mix.flac", "/audio/mix.flac", "a:b.json", "a\\b.json", "a\x00.json", "a/../b.json"],
)
def test_relpath_guard_rejects_structural_problems(rel: str) -> None:
    assert server._is_safe_relpath(rel) is False


def test_relpath_guard_accepts_nested_relative_path() -> None:
    assert server._is_safe_relpath("audio/mix.flac") is True


# Path guards, real files: each unsafe form points at a file that really exists


def test_real_file_is_reached_only_through_the_plain_path(data_dir: Path) -> None:
    song = _song()
    assert server._resolve_inside(song, "audio/mix.flac") == (song / "audio" / "mix.flac").resolve()
    assert (song / "audio" / "mix.flac").is_file()
    assert server._resolve_inside(song, "audio/../audio/mix.flac") is None
    assert server._resolve_inside(song, "audio//mix.flac") is None
    assert server._resolve_inside(song, "audio/./mix.flac") is None
    assert server._resolve_inside(song, "../secret.json") is None
    assert server._resolve_inside(song, "/audio/mix.flac") is None


def test_real_alternate_data_stream_is_refused(data_dir: Path, client: TestClient) -> None:
    mix = _song() / "audio" / "mix.flac"
    try:
        with open(f"{mix}:hid.json", "w", encoding="utf-8") as stream:
            stream.write("TOP-SECRET")
    except OSError:
        pytest.skip("alternate data streams are not available on this file system")
    assert server._resolve_inside(_song(), "audio/mix.flac:hid.json") is None
    response = client.get(f"/media/{SONG_ID}/audio%2Fmix.flac%3Ahid.json", headers=AUTH)
    assert response.status_code == 404
    assert b"TOP-SECRET" not in response.content


def test_leading_slash_media_path_is_not_found(client: TestClient) -> None:
    response = client.get(f"/media/{SONG_ID}/%2Fnotes.alphatex", headers=AUTH)
    assert response.status_code == 404


@pytest.mark.parametrize(
    "rel",
    [
        "../secret.json",
        "..%2fsecret.json",
        "%2e%2e/secret.json",
        "%2e%2e%2fsecret.json",
        "%2e%2e%5csecret.json",
        "..%5csecret.json",
        "%2F%2Fetc%2Fpasswd",
        "%5Cwindows%5Cwin.ini",
        "C%3A%5Cwindows%5Cwin.ini",
        "notes.alphatex%3Ax.json",
        "CON.json",
        "nul.flac",
        "sub%00.json",
        "notes.alphatex.",
        "sub/%2e%2e/%2e%2e/secret.json",
    ],
)
def test_path_traversal_variants_are_blocked(client: TestClient, rel: str) -> None:
    response = client.get(f"/media/{SONG_ID}/{rel}", headers=AUTH)
    assert response.status_code == 404
    assert b"TOP-SECRET" not in response.content


@pytest.mark.parametrize("song_id", ["..", "a%2fb", "bad.id"])
def test_invalid_song_ids_are_not_found(client: TestClient, song_id: str) -> None:
    response = client.get(f"/media/{song_id}/notes.alphatex", headers=AUTH)
    assert response.status_code == 404


def test_link_escaping_song_folder_is_blocked(data_dir: Path, client: TestClient) -> None:
    song = _song()
    outside = data_dir / "outside"
    outside.mkdir()
    (outside / "stolen.json").write_text("TOP-SECRET", encoding="utf-8")
    link = song / "link"
    try:
        os.symlink(outside, link, target_is_directory=True)
    except OSError:
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(outside)],
            capture_output=True,
            check=False,
        )
        if result.returncode != 0:
            pytest.skip("neither symlinks nor junctions can be created on this system")
    assert (link / "stolen.json").read_text(encoding="utf-8") == "TOP-SECRET"
    assert server._resolve_inside(song, "link/stolen.json") is None
    response = client.get(f"/media/{SONG_ID}/link/stolen.json", headers=AUTH)
    assert response.status_code == 404
    assert b"TOP-SECRET" not in response.content


# Headers and status codes


def test_security_headers_on_every_kind_of_response(client: TestClient) -> None:
    responses = [
        client.get("/api/health", headers=AUTH),
        client.get(f"/media/{SONG_ID}/notes.alphatex", headers=AUTH),
        client.get("/"),
        client.get("/api/health"),
        client.get("/api/health", headers={**AUTH, "Host": "evil.example"}),
        client.get(f"/media/{SONG_ID}/notes.alphatex", headers=AUTH, params={"x": "1"}),
    ]
    for response in responses:
        for name, value in SECURITY_VALUES.items():
            assert response.headers[name] == value, name


def test_api_responses_are_not_cached(client: TestClient) -> None:
    response = client.get("/api/health", headers=AUTH)
    assert response.headers["cache-control"] == "no-store"


def test_no_cors_headers_are_sent(client: TestClient) -> None:
    response = client.get("/api/health", headers={**AUTH, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in response.headers


def test_unhandled_error_returns_500_with_security_headers(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken() -> Path:
        raise RuntimeError("boom")

    monkeypatch.setattr(paths, "frontend_dir", broken)
    app_client = TestClient(
        server.create_app(TOKEN, PORT), base_url=BASE_URL, raise_server_exceptions=False
    )
    response = app_client.get("/")
    assert response.status_code == 500
    assert "boom" not in response.text
    for name, value in SECURITY_VALUES.items():
        assert response.headers[name] == value, name


def test_flac_is_served_with_audio_content_type(client: TestClient) -> None:
    response = client.get(f"/media/{SONG_ID}/audio/mix.flac", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/flac"
    assert len(response.content) == _flac_size()


def test_uppercase_extension_is_served(client: TestClient) -> None:
    (_song() / "audio" / "mix.UP.FLAC").write_bytes((_song() / "audio" / "mix.flac").read_bytes())
    response = client.get(f"/media/{SONG_ID}/audio/mix.UP.FLAC", headers=AUTH)
    assert response.status_code == 200
    assert response.headers["content-type"] == "audio/flac"


def test_flac_range_request_returns_partial_content(client: TestClient) -> None:
    size = _flac_size()
    response = client.get(
        f"/media/{SONG_ID}/audio/mix.flac", headers={**AUTH, "Range": "bytes=0-99"}
    )
    assert response.status_code == 206
    assert response.headers["content-range"] == f"bytes 0-99/{size}"
    assert len(response.content) == 100
    assert response.headers["content-type"] == "audio/flac"


def test_flac_suffix_range_request(client: TestClient) -> None:
    size = _flac_size()
    response = client.get(
        f"/media/{SONG_ID}/audio/mix.flac", headers={**AUTH, "Range": "bytes=-10"}
    )
    assert response.status_code == 206
    assert response.headers["content-range"] == f"bytes {size - 10}-{size - 1}/{size}"


def test_unsatisfiable_range_is_rejected(client: TestClient) -> None:
    size = _flac_size()
    response = client.get(
        f"/media/{SONG_ID}/audio/mix.flac", headers={**AUTH, "Range": f"bytes={size + 10}-"}
    )
    assert response.status_code == 416


def test_json_and_alphatex_content_types(client: TestClient) -> None:
    json_response = client.get(f"/media/{SONG_ID}/song.json", headers=AUTH)
    tab_response = client.get(f"/media/{SONG_ID}/notes.alphatex", headers=AUTH)
    assert json_response.status_code == 200
    assert json_response.headers["content-type"] == "application/json"
    assert tab_response.status_code == 200
    assert tab_response.headers["content-type"].startswith("text/plain")


def test_post_to_media_is_method_not_allowed(client: TestClient) -> None:
    response = client.post(f"/media/{SONG_ID}/notes.alphatex", headers=AUTH)
    assert response.status_code == 405


def test_disallowed_extension_is_not_found(client: TestClient) -> None:
    assert client.get(f"/media/{SONG_ID}/readme.txt", headers=AUTH).status_code == 404


def test_unknown_song_is_not_found(client: TestClient) -> None:
    assert client.get("/media/no_such_song/audio/mix.flac", headers=AUTH).status_code == 404


def test_media_without_file_path_is_not_served_as_static(client: TestClient) -> None:
    response = client.get(f"/media/{SONG_ID}", headers=AUTH)
    assert response.status_code == 404
    assert "TabStudio" not in response.text


# Static serving


def test_static_index_is_served(client: TestClient) -> None:
    response = client.get("/")
    assert response.status_code == 200
    assert "TabStudio" in response.text
    assert response.headers["content-type"].startswith("text/html")


def test_static_asset_is_served_with_javascript_type(client: TestClient) -> None:
    response = client.get("/assets/app.js")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/javascript")


def test_unknown_route_falls_back_to_index(client: TestClient) -> None:
    response = client.get("/songs/some-page")
    assert response.status_code == 200
    assert "TabStudio" in response.text


def test_missing_asset_with_extension_is_not_found(client: TestClient) -> None:
    assert client.get("/assets/missing.js").status_code == 404


def test_directory_is_not_listed(client: TestClient) -> None:
    response = client.get("/assets/")
    assert response.status_code == 200
    assert "app.js" not in response.text
    assert "TabStudio" in response.text


def test_unknown_api_path_with_token_is_json_not_found(client: TestClient) -> None:
    response = client.get("/api/nothing-here", headers=AUTH)
    assert response.status_code == 404
    assert response.json() == {"error": "not_found"}


# Reprocess endpoint


def test_reprocess_unknown_song_returns_404(client: TestClient) -> None:
    response = client.post(
        "/api/songs/unknown_song/reprocess",
        headers=AUTH,
        json={"tuning": "standard", "guitar_source": "guitar"},
    )
    assert response.status_code == 404
    assert response.json()["error"] == "not_found"


def test_reprocess_while_job_running_returns_409(
    data_dir: Path, frontend: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Start a hanging import, then try to reprocess - should get 409."""
    # Create a song directory with minimal files
    song_id = "abcdef0123456789"
    song = paths.song_dir(song_id)
    (song / "audio").mkdir(parents=True)
    (song / "stems").mkdir(parents=True)
    samples = np.zeros((44100, 2), dtype=np.float32)
    audio_io.write_flac(song / "audio" / "mix.flac", samples, 44100)
    (song / "input.json").write_text(
        json.dumps(
            {
                "source_filename": "track.mp3",
                "source_sha256": song_id + "0" * 48,
                "duration_sec": 10.0,
                "imported_at": "2026-12-11T10:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    # Create a dummy audio file for the import
    media_file = data_dir / "track.mp3"
    media_file.write_bytes(b"dummy audio")

    # Create a fake worker that hangs
    fake_worker = Path(__file__).resolve().parent / "support" / "fake_worker.py"

    def hanging_worker(args: list[str]) -> list[str]:
        return [
            sys.executable,
            str(fake_worker),
            json.dumps(
                {
                    "lines": [json.dumps({"type": "stage", "stage": "separate", "state": "start"})],
                    "pause_sec": 600,
                }
            ),
            *args,
        ]

    manager = jobs.JobManager(worker_command=hanging_worker)
    app = server.create_app(TOKEN, PORT, job_manager=manager)
    test_client = TestClient(app, base_url=BASE_URL)

    try:
        # Start an import that hangs
        import_job = manager.start(
            str(media_file), jobs.ImportOptions(tuning="standard", guitar_source="guitar")
        )
        assert import_job is not None
        # Wait for the job to start
        time.sleep(0.5)

        # Now try to reprocess - should get 409 busy
        response = test_client.post(
            f"/api/songs/{song_id}/reprocess",
            headers=AUTH,
            json={"tuning": "eb", "guitar_source": "guitar+other"},
        )
        assert response.status_code == 409
        assert response.json()["error"] == "busy"
    finally:
        manager.shutdown()


# Concurrency tests: DELETE vs import/reprocess


def _make_hanging_manager(
    tmp_path: Path, data_dir: Path, iteration: int
) -> tuple[jobs.JobManager, Path]:
    """Create a JobManager with a hanging worker and a media file."""
    media_file = data_dir / f"track-{iteration}.mp3"
    media_file.write_bytes(b"dummy audio")

    fake_worker = Path(__file__).resolve().parent / "support" / "fake_worker.py"

    def hanging_worker(args: list[str]) -> list[str]:
        return [
            sys.executable,
            str(fake_worker),
            json.dumps(
                {
                    "lines": [json.dumps({"type": "stage", "stage": "separate", "state": "start"})],
                    "pause_sec": 600,
                }
            ),
            *args,
        ]

    manager = jobs.JobManager(worker_command=hanging_worker)
    return manager, media_file


@pytest.mark.parametrize("iteration", range(20))
def test_delete_while_import_runs_returns_409_deterministic(
    iteration: int,
    data_dir: Path,
    frontend: Path,
    tmp_path: Path,
) -> None:
    """DELETE during an import must always return 409 busy (20 iterations for determinism)."""
    manager, media_file = _make_hanging_manager(tmp_path, data_dir, iteration)
    app = server.create_app(TOKEN, PORT, job_manager=manager)
    test_client = TestClient(app, base_url=BASE_URL)

    try:
        # Start a hanging import
        import_job_id = manager.start(
            str(media_file), jobs.ImportOptions(tuning="standard", guitar_source="guitar")
        )
        assert import_job_id is not None
        # Wait for the job to start (first message published)
        time.sleep(0.5)

        # Try to delete a song - should get 409 busy
        response = test_client.delete(f"/api/songs/{SONG_ID}", headers=AUTH)
        assert response.status_code == 409
        assert response.json()["error"] == "busy"
    finally:
        manager.shutdown()


@pytest.mark.parametrize("iteration", range(20))
def test_delete_while_reprocess_runs_returns_409_deterministic(
    iteration: int,
    data_dir: Path,
    frontend: Path,
    tmp_path: Path,
) -> None:
    """DELETE during a reprocess must always return 409 busy (20 iterations for determinism)."""
    # Create a song directory with minimal files for reprocess
    song_id = "abcdef0123456789"
    song = paths.song_dir(song_id)
    (song / "audio").mkdir(parents=True)
    (song / "stems").mkdir(parents=True)
    samples = np.zeros((44100, 2), dtype=np.float32)
    audio_io.write_flac(song / "audio" / "mix.flac", samples, 44100)
    (song / "input.json").write_text(
        json.dumps(
            {
                "source_filename": "track.mp3",
                "source_sha256": song_id + "0" * 48,
                "duration_sec": 10.0,
                "imported_at": "2026-12-11T10:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    manager, _media_file = _make_hanging_manager(tmp_path, data_dir, iteration)
    app = server.create_app(TOKEN, PORT, job_manager=manager)
    test_client = TestClient(app, base_url=BASE_URL)

    try:
        # Start a hanging reprocess
        reprocess_job_id = manager.start_reprocess(
            song_id, jobs.ReprocessOptions(tuning="standard", guitar_source="guitar")
        )
        assert reprocess_job_id is not None
        time.sleep(0.5)

        # Try to delete the song - should get 409 busy
        response = test_client.delete(f"/api/songs/{song_id}", headers=AUTH)
        assert response.status_code == 409
        assert response.json()["error"] == "busy"
    finally:
        manager.shutdown()


def test_reprocess_unknown_field_returns_400(client: TestClient) -> None:
    response = client.post(
        f"/api/songs/{SONG_ID}/reprocess",
        headers=AUTH,
        json={"tuning": "standard", "guitar_source": "guitar", "unknown": "field"},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"
    assert "unknown" in response.json()["message"].lower()


def test_reprocess_invalid_tuning_returns_400(client: TestClient) -> None:
    response = client.post(
        f"/api/songs/{SONG_ID}/reprocess",
        headers=AUTH,
        json={"tuning": "invalid_tuning", "guitar_source": "guitar"},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_reprocess_invalid_guitar_source_returns_400(client: TestClient) -> None:
    response = client.post(
        f"/api/songs/{SONG_ID}/reprocess",
        headers=AUTH,
        json={"tuning": "standard", "guitar_source": "invalid_source"},
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_request"


def test_reprocess_valid_request_returns_job_id(
    data_dir: Path, frontend: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Test that a valid reprocess request returns a job_id."""
    song_id = "abcdef0123456789"
    song = paths.song_dir(song_id)
    (song / "audio").mkdir(parents=True)
    (song / "stems").mkdir(parents=True)
    samples = np.zeros((44100, 2), dtype=np.float32)
    audio_io.write_flac(song / "audio" / "mix.flac", samples, 44100)
    (song / "input.json").write_text(
        json.dumps(
            {
                "source_filename": "track.mp3",
                "source_sha256": song_id + "0" * 48,
                "duration_sec": 10.0,
                "imported_at": "2026-12-11T10:00:00Z",
            }
        ),
        encoding="utf-8",
    )

    fake_worker = Path(__file__).resolve().parent / "support" / "fake_worker.py"

    def quick_worker(args: list[str]) -> list[str]:
        return [
            sys.executable,
            str(fake_worker),
            json.dumps({"lines": [json.dumps({"type": "done", "song_id": song_id})]}),
            *args,
        ]

    manager = jobs.JobManager(worker_command=quick_worker)
    app = server.create_app(TOKEN, PORT, job_manager=manager)
    test_client = TestClient(app, base_url=BASE_URL)

    try:
        response = test_client.post(
            f"/api/songs/{song_id}/reprocess",
            headers=AUTH,
            json={"tuning": "eb", "guitar_source": "guitar+other"},
        )
        assert response.status_code == 200
        assert "job_id" in response.json()
    finally:
        manager.shutdown()


# Real server on a real socket


def _raw_request(port: int, payload: bytes) -> bytes:
    """Send raw bytes to the server and return everything it answers before closing."""
    with socket.create_connection(("127.0.0.1", port), timeout=5.0) as conn:
        conn.sendall(payload)
        chunks: list[bytes] = []
        while True:
            chunk = conn.recv(4096)
            if not chunk:
                break
            chunks.append(chunk)
    return b"".join(chunks)


def test_start_server_serves_over_a_real_socket_and_stops(data_dir: Path, frontend: Path) -> None:
    handle = server.start_server()
    port = handle.port
    try:
        assert port > 0
        assert len(handle.token) >= 43
        assert handle._sock.getsockname()[0] == "127.0.0.1"
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=5.0) as http:
            health = http.get("/api/health", headers={"X-TabStudio-Token": handle.token})
            assert health.status_code == 200
            assert health.headers["cache-control"] == "no-store"
            assert http.get("/api/health").status_code == 401
            media = http.get(
                f"/media/{SONG_ID}/audio/mix.flac",
                headers={"X-TabStudio-Token": handle.token, "Range": "bytes=0-9"},
            )
            assert media.status_code == 206
            index = http.get("/")
            assert index.status_code == 200
            assert "TabStudio" in index.text
    finally:
        handle.stop()
    assert handle._thread.is_alive() is False
    # On Windows a just-closed port may time out instead of refusing, so accept any OSError.
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=2.0)


def test_http10_request_without_host_is_forbidden(data_dir: Path, frontend: Path) -> None:
    handle = server.start_server()
    try:
        payload = f"GET /api/health HTTP/1.0\r\nX-TabStudio-Token: {handle.token}\r\n\r\n"
        answer = _raw_request(handle.port, payload.encode("ascii"))
        assert answer.startswith(b"HTTP/1.")
        assert b" 403 " in answer.split(b"\r\n", 1)[0]
        assert b"cross-origin-opener-policy: same-origin" in answer.lower()
    finally:
        handle.stop()


def test_two_servers_get_different_ports_and_tokens(data_dir: Path, frontend: Path) -> None:
    first = server.start_server()
    second = server.start_server()
    try:
        assert first.port != second.port
        assert first.token != second.token
    finally:
        first.stop()
        second.stop()


def test_stop_joins_the_server_thread(data_dir: Path, frontend: Path) -> None:
    handle = server.start_server()
    thread_names = {thread.name for thread in threading.enumerate()}
    assert "tabstudio-http" in thread_names
    handle.stop()
    assert all(
        thread.name != "tabstudio-http" or not thread.is_alive() for thread in threading.enumerate()
    )


def test_encoded_dot_dot_song_id_is_rejected_even_with_existing_file(
    data_dir: Path, client: TestClient
) -> None:
    assert (_song() / "song.json").is_file()
    response = client.get("/media/%2e%2e/library/" + SONG_ID + "/song.json", headers=AUTH)
    assert response.status_code == 404


def test_unhandled_error_is_logged_at_error_level(
    data_dir: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken() -> Path:
        raise RuntimeError("boom")

    monkeypatch.setattr(paths, "frontend_dir", broken)
    app_client = TestClient(
        server.create_app(TOKEN, PORT), base_url=BASE_URL, raise_server_exceptions=False
    )
    with caplog.at_level("ERROR", logger="tabstudio.server"):
        response = app_client.get("/")
    assert response.status_code == 500
    records = [r for r in caplog.records if r.name == "tabstudio.server"]
    assert records
    assert records[0].levelname == "ERROR"
    assert records[0].exc_info is not None


def test_error_after_response_start_propagates() -> None:
    async def inner(scope: Scope, receive: Receive, send: Send) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        raise RuntimeError("late failure")

    middleware = server._SecurityMiddleware(inner, token=TOKEN, port=PORT)
    scope: Scope = {
        "type": "http",
        "path": "/api/health",
        "method": "GET",
        "query_string": b"",
        "headers": [
            (b"host", f"127.0.0.1:{PORT}".encode()),
            (b"x-tabstudio-token", TOKEN.encode()),
        ],
    }
    sent: list[Message] = []

    async def receive() -> Message:
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message: Message) -> None:
        sent.append(message)

    with pytest.raises(RuntimeError, match="late failure"):
        asyncio.run(middleware(scope, receive, send))
    assert sent[0]["type"] == "http.response.start"


def test_uvicorn_config_disables_proxy_headers(
    data_dir: Path, frontend: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict = {}
    real_config = server.uvicorn.Config

    def recording_config(*args: object, **kwargs: object) -> object:
        captured.update(kwargs)
        return real_config(*args, **kwargs)

    monkeypatch.setattr(server.uvicorn, "Config", recording_config)
    handle = server.start_server()
    handle.stop()
    assert captured["proxy_headers"] is False


# Diagnostics


def test_diagnostics_needs_token(client: TestClient) -> None:
    assert client.get("/api/diagnostics").status_code == 401


def test_diagnostics_without_log_returns_empty_tail(client: TestClient) -> None:
    body = client.get("/api/diagnostics", headers=AUTH).json()
    assert body["version"] == "0.1.0"
    assert body["os"]
    assert body["log_tail"] == []


def test_diagnostics_returns_last_50_log_lines(client: TestClient) -> None:
    logs = paths.logs_dir()
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "app.log").write_text(
        "\n".join(f"line {i}" for i in range(120)) + "\n", encoding="utf-8"
    )
    tail = client.get("/api/diagnostics", headers=AUTH).json()["log_tail"]
    assert len(tail) == 50
    assert tail[0] == "line 70"
    assert tail[-1] == "line 119"


def test_diagnostics_survives_invalid_utf8(client: TestClient) -> None:
    logs = paths.logs_dir()
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "app.log").write_bytes(b"ok\n\xff\xfe bad\n")
    assert client.get("/api/diagnostics", headers=AUTH).json()["log_tail"][0] == "ok"


# Security headers on uvicorn-generated error responses (before middleware runs)


def test_malformed_request_line_returns_400_with_security_headers(
    data_dir: Path, frontend: Path
) -> None:
    """Malformed request line gets 400 from uvicorn with headers."""
    handle = server.start_server()
    try:
        # Missing HTTP version
        payload = b"GET /api/health\r\nHost: 127.0.0.1\r\n\r\n"
        answer = _raw_request(handle.port, payload)
        assert answer.startswith(b"HTTP/1.")
        assert b" 400 " in answer.split(b"\r\n", 1)[0]
        lower = answer.lower()
        assert b"cross-origin-opener-policy: same-origin" in lower
        assert b"cross-origin-embedder-policy: require-corp" in lower
        assert b"cross-origin-resource-policy: same-origin" in lower
        assert b"x-content-type-options: nosniff" in lower
    finally:
        handle.stop()
