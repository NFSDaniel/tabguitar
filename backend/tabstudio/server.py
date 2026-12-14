"""Local HTTP server between the Python backend and the UI (plan §4.6, ADR-0005).

The server listens only on 127.0.0.1 on a port chosen by the operating system. Every
``/api`` and ``/media`` request needs the session token, and every request must carry a
``Host`` header that names this exact server (DNS-rebinding defence). All responses carry
the cross-origin isolation headers required by the audio engine.
"""

import asyncio
import json
import logging
import os
import platform
import re
import secrets
import socket
import tempfile
import threading
import time
import unicodedata
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs

import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tabstudio import __version__, jobs, library, paths, settings, song_model

logger = logging.getLogger(__name__)

TOKEN_HEADER = "x-tabstudio-token"
TOKEN_QUERY_KEY = "t"
_LOOPBACK_HOST = "127.0.0.1"
_READY_TIMEOUT_SEC = 10.0
_STOP_TIMEOUT_SEC = 5.0
_MAX_BODY_BYTES = 64 * 1024
_IMPORT_FIELDS = frozenset({"path", "tuning", "guitar_source", "title", "artist"})
_IMPORT_REQUIRED = ("path", "tuning", "guitar_source")
_REPROCESS_FIELDS = frozenset({"tuning", "guitar_source"})
_SONG_SUMMARY_FIELDS = (
    "id",
    "title",
    "artist",
    "duration_sec",
    "created_at",
    "tuning",
    "last_position_sec",
    "last_speed",
)
# Seconds between SSE keep-alive comments while a job is silent. Tests may lower it.
SSE_KEEPALIVE_SEC = 15.0
# Largest accepted body of POST /api/export. Tests may lower it.
EXPORT_MAX_BYTES = 16 * 1024 * 1024
EXPORT_EXTENSIONS: frozenset[str] = frozenset({".gp", ".gp5", ".txt"})
DEFAULT_EXPORT_NAME = "tabstudio-export.txt"
_EXPORT_STEM_MAX = 120
_FILENAME_FORBIDDEN: frozenset[str] = frozenset('<>:"/\\|?*')
# Unicode control (Cc) and format (Cf, e.g. bidi overrides) characters never belong in a name.
_HIDDEN_CATEGORIES: frozenset[str] = frozenset({"Cc", "Cf"})

_SECURITY_HEADERS: tuple[tuple[str, str], ...] = (
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Embedder-Policy", "require-corp"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("X-Content-Type-Options", "nosniff"),
    ("Referrer-Policy", "no-referrer"),
)

_MEDIA_TYPES: dict[str, str] = {
    ".flac": "audio/flac",
    ".json": "application/json",
    ".alphatex": "text/plain; charset=utf-8",
}

_STATIC_TYPES: dict[str, str] = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".wasm": "application/wasm",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff": "font/woff",
    ".woff2": "font/woff2",
    ".ttf": "font/ttf",
    ".otf": "font/otf",
}

_RESERVED_NAMES: frozenset[str] = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
_FORBIDDEN_CHARS: frozenset[str] = frozenset('\\:<>"|?*')
# Export names also refuse the superscript COM/LPT variants and the console device names.
_EXPORT_RESERVED_NAMES: frozenset[str] = (
    _RESERVED_NAMES
    | {f"COM{d}" for d in "¹²³"}
    | {f"LPT{d}" for d in "¹²³"}
    | {"CONIN$", "CONOUT$", "CLOCK$"}
)


def _is_safe_component(part: str) -> bool:
    """Return True when one URL path segment is safe to map onto a Windows file name."""
    if part in ("", ".", ".."):
        return False
    if part.endswith((".", " ")):
        return False
    if any(ord(ch) < 32 or ch in _FORBIDDEN_CHARS for ch in part):
        return False
    return part.split(".", 1)[0].upper() not in _RESERVED_NAMES


def _is_safe_relpath(rel: str) -> bool:
    """Return True when a whole relative URL path has no unsafe structure.

    Rejects an empty path, a leading slash, backslashes, colons (drive letters and NTFS
    alternate data streams), NUL and control characters, and any unsafe segment.
    """
    if not rel or rel.startswith("/"):
        return False
    if any(ord(ch) < 32 or ch in "\\:" for ch in rel):
        return False
    return all(_is_safe_component(part) for part in rel.split("/"))


def _resolve_inside(root: Path, rel: str) -> Path | None:
    """Map a relative URL path onto a regular file inside ``root``, or return None.

    Rejects absolute paths, backslashes, drive letters, alternate data streams (``:``),
    NUL and control characters, ``.``/``..`` segments, Windows device names, and any
    symlink or junction on the way that resolves outside ``root``.
    """
    if not _is_safe_relpath(rel):
        return None
    parts = rel.split("/")
    current = root
    for part in parts:
        current = current / part
        if current.is_symlink():
            return None
    try:
        candidate = current.resolve(strict=False)
        base = root.resolve(strict=False)
    except OSError:
        return None
    if not candidate.is_relative_to(base) or not candidate.is_file():
        return None
    return candidate


def _header_values(scope: Scope, name: str) -> list[str]:
    """Return every value of one request header, decoded as latin-1, names lowercased."""
    return [
        value.decode("latin-1")
        for key, value in scope.get("headers", [])
        if key.decode("latin-1").lower() == name
    ]


class _SecurityMiddleware:
    """Pure ASGI middleware: Host check, token check, isolation and cache headers."""

    def __init__(self, app: ASGIApp, *, token: str, port: int) -> None:
        """Store the session token and the only two Host values the server accepts."""
        self._app = app
        self._token = token.encode("utf-8")
        self._allowed_hosts = frozenset({f"127.0.0.1:{port}", f"localhost:{port}"})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Check the request, then forward it with security headers on the response."""
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        path: str = scope["path"]
        is_api = path == "/api" or path.startswith("/api/")
        is_media = path.startswith("/media/")
        response_started = False

        async def send_with_headers(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
                response_headers = list(message.get("headers", []))
                for name, value in _SECURITY_HEADERS:
                    response_headers.append((name.lower().encode(), value.encode()))
                if is_api:
                    response_headers.append((b"cache-control", b"no-store"))
                message["headers"] = response_headers
            await send(message)

        hosts = _header_values(scope, "host")
        if len(hosts) != 1 or hosts[0] not in self._allowed_hosts:
            await PlainTextResponse("Forbidden", status_code=403)(scope, receive, send_with_headers)
            return
        if (is_api or is_media) and not self._token_ok(scope):
            await PlainTextResponse(
                "Unauthorized", status_code=401, headers={"WWW-Authenticate": "Token"}
            )(scope, receive, send_with_headers)
            return
        try:
            await self._app(scope, receive, send_with_headers)
        except Exception:
            logger.exception("Unhandled error while serving %s", path)
            if response_started:
                raise
            await PlainTextResponse("Internal Server Error", status_code=500)(
                scope, receive, send_with_headers
            )

    def _token_ok(self, scope: Scope) -> bool:
        """Compare the presented token in constant time (header first, then ``?t=``)."""
        provided = _header_values(scope, TOKEN_HEADER)
        if provided:
            candidate = provided[0]
        else:
            query = parse_qs(scope.get("query_string", b"").decode("latin-1"))
            values = query.get(TOKEN_QUERY_KEY, [])
            if not values:
                return False
            candidate = values[0]
        return secrets.compare_digest(candidate.encode("utf-8"), self._token)


_DIAGNOSTICS_LINES = 50
_DIAGNOSTICS_READ_BYTES = 64 * 1024


def _log_tail(path: Path, count: int) -> list[str]:
    """Return the last `count` lines of a log file; empty if it is missing or unreadable."""
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - _DIAGNOSTICS_READ_BYTES))
            data = handle.read()
    except OSError:
        return []
    lines = data.decode("utf-8", errors="replace").splitlines()
    return lines[-count:]


async def _health(request: Request) -> Response:
    """Report that the server is alive and which TabStudio version it runs."""
    return JSONResponse({"ok": True, "version": __version__})


async def _diagnostics(request: Request) -> Response:
    """Return version, operating system and the last lines of the application log."""
    return JSONResponse(
        {
            "version": __version__,
            "os": platform.platform(),
            "log_tail": _log_tail(paths.logs_dir() / "app.log", _DIAGNOSTICS_LINES),
        }
    )


async def _media(request: Request) -> Response:
    """Serve one allowed file from one song folder, with HTTP Range support."""
    song_id: str = request.path_params["song_id"]
    rel_path: str = request.path_params["rel_path"]
    media_type = _MEDIA_TYPES.get(Path(rel_path).suffix.lower())
    if media_type is None:
        return PlainTextResponse("Not found", status_code=404)
    try:
        root = paths.song_dir(song_id)
    except ValueError:
        return PlainTextResponse("Not found", status_code=404)
    target = _resolve_inside(root, rel_path)
    if target is None:
        return PlainTextResponse("Not found", status_code=404)
    return FileResponse(target, media_type=media_type)


async def _api_not_found(request: Request) -> Response:
    """Answer unknown API paths with a JSON 404, never with the static fallback."""
    return JSONResponse({"error": "not_found"}, status_code=404)


async def _static(request: Request) -> Response:
    """Serve the built frontend; unknown extensionless paths fall back to index.html."""
    rel: str = request.path_params["full_path"] or "index.html"
    first_segment = rel.split("/", 1)[0]
    if first_segment in ("api", "media"):
        return PlainTextResponse("Not found", status_code=404)
    root = paths.frontend_dir()
    target = _resolve_inside(root, rel)
    if target is None:
        if Path(rel).suffix:
            return PlainTextResponse("Not found", status_code=404)
        target = _resolve_inside(root, "index.html")
        if target is None:
            return PlainTextResponse("Frontend is not built", status_code=404)
    media_type = _STATIC_TYPES.get(target.suffix.lower(), "application/octet-stream")
    return FileResponse(target, media_type=media_type)


def _error(status: int, code: str, message: str) -> JSONResponse:
    """Return a JSON error body of the form ``{"error": code, "message": message}``."""
    return JSONResponse({"error": code, "message": message}, status_code=status)


def _not_found() -> JSONResponse:
    """Return the JSON 404 used for unknown songs and jobs."""
    return _error(404, "not_found", "Not found")


class _BadRequest(Exception):
    """A request body or parameter is invalid; the handler wrapper turns it into a response."""

    def __init__(self, message: str, status: int = 400) -> None:
        """Store the message and the HTTP status to answer with."""
        super().__init__(message)
        self.message = message
        self.status = status


Handler = Callable[[Request], Awaitable[Response]]


def _handles_bad_request(handler: Handler) -> Handler:
    """Wrap a handler so that a ``_BadRequest`` becomes a JSON error response."""

    async def wrapper(request: Request) -> Response:
        """Call the handler and answer validation failures with a JSON error."""
        try:
            return await handler(request)
        except _BadRequest as exc:
            return _error(exc.status, "invalid_request", exc.message)

    wrapper.__name__ = handler.__name__
    return wrapper


async def _read_object(request: Request) -> dict[str, Any]:
    """Return the request body as a JSON object.

    Raises:
        _BadRequest: If the body is too large, is not JSON, or is not an object.
    """
    body = await request.body()
    if len(body) > _MAX_BODY_BYTES:
        raise _BadRequest("The request body is too large", status=413)
    try:
        data = json.loads(body)
    except (ValueError, RecursionError) as exc:
        raise _BadRequest("The request body must be valid JSON") from exc
    if not isinstance(data, dict):
        raise _BadRequest("The request body must be a JSON object")
    return data


def _check_fields(data: dict[str, Any], allowed: frozenset[str], required: tuple[str, ...]) -> None:
    """Reject unknown and missing fields of a request body.

    Raises:
        _BadRequest: If a field is not allowed or a required field is missing.
    """
    unknown = sorted(set(data) - allowed)
    if unknown:
        raise _BadRequest(f"Unknown fields: {', '.join(unknown)}")
    missing = [name for name in required if name not in data]
    if missing:
        raise _BadRequest(f"Missing fields: {', '.join(missing)}")


def _song_summary(row: dict[str, Any]) -> dict[str, Any]:
    """Return the fields of an index row that the song list and PATCH answer with."""
    return {name: row[name] for name in _SONG_SUMMARY_FIELDS}


def _song_id_or_none(request: Request) -> str | None:
    """Return the song id of the URL if it names a valid song folder, else None."""
    song_id: str = request.path_params["song_id"]
    try:
        paths.song_dir(song_id)
    except ValueError:
        return None
    return song_id


def _job_manager(request: Request) -> jobs.JobManager:
    """Return the job manager the application was created with."""
    manager: jobs.JobManager = request.app.state.jobs
    return manager


async def _list_songs(request: Request) -> Response:
    """List the indexed songs, newest first, optionally filtered by ``?q=``."""
    rows = library.list_songs(request.query_params.get("q"))
    return JSONResponse([_song_summary(row) for row in rows])


async def _get_song(request: Request) -> Response:
    """Return the song.json document of one indexed song."""
    song_id = _song_id_or_none(request)
    if song_id is None or library.get(song_id) is None:
        return _not_found()
    try:
        document = song_model.load_song(paths.song_dir(song_id) / "song.json")
    except (OSError, ValueError) as exc:
        logger.error("Cannot read song.json of %s: %s", song_id, exc)
        return _error(500, "song_unreadable", "The song data cannot be read")
    return JSONResponse(song_model.to_dict(document))


@_handles_bad_request
async def _patch_song(request: Request) -> Response:
    """Change the title, artist, playback position or speed of one song."""
    song_id = _song_id_or_none(request)
    if song_id is None:
        return _not_found()
    data = await _read_object(request)
    unknown = sorted(set(data) - library.UPDATABLE_FIELDS)
    if unknown:
        raise _BadRequest(f"Fields cannot be updated: {', '.join(unknown)}")
    try:
        updated = library.update(song_id, **data)
    except (TypeError, ValueError) as exc:
        raise _BadRequest(str(exc)) from exc
    if not updated:
        return _not_found()
    row = library.get(song_id)
    if row is None:
        return _not_found()
    return JSONResponse(_song_summary(row))


async def _delete_song(request: Request) -> Response:
    """Delete one song folder and its index row; answer 204 on success.

    Answers 409 while an import runs, and 409 or 500 with a generic JSON body when the
    folder cannot be removed. OS details go to the log only.
    """
    song_id = _song_id_or_none(request)
    if song_id is None:
        return _not_found()
    if _job_manager(request).is_busy():
        return _error(409, "busy", "An import is running; delete the song after it finishes")
    if library.get(song_id) is None and not paths.song_dir(song_id).is_dir():
        return _not_found()
    try:
        library.delete(song_id)
    except PermissionError as exc:
        logger.warning("Song %s is in use and cannot be deleted: %s", song_id, exc)
        return _error(409, "song_locked", "The song is in use. Try again later")
    except OSError as exc:
        logger.error("Song %s cannot be deleted: %s", song_id, exc)
        return _error(500, "delete_failed", "The song could not be deleted")
    return Response(status_code=204)


@_handles_bad_request
async def _start_import(request: Request) -> Response:
    """Start an import of one audio file and answer with its job id."""
    data = await _read_object(request)
    _check_fields(data, _IMPORT_FIELDS, _IMPORT_REQUIRED)
    path = data["path"]
    if not isinstance(path, str):
        raise _BadRequest("path must be a string")
    try:
        options = jobs.ImportOptions(
            tuning=data["tuning"],
            guitar_source=data["guitar_source"],
            title=data.get("title"),
            artist=data.get("artist", ""),
        )
        job_id = _job_manager(request).start(path, options)
    except jobs.JobBusyError as exc:
        return _error(409, "busy", str(exc))
    except (TypeError, ValueError) as exc:
        raise _BadRequest(str(exc)) from exc
    return JSONResponse({"job_id": job_id})


@_handles_bad_request
async def _start_reprocess(request: Request) -> Response:
    """Start a reprocess of an existing song and answer with its job id."""
    song_id = _song_id_or_none(request)
    if song_id is None:
        return _not_found()
    if not paths.song_dir(song_id).is_dir():
        return _not_found()
    data = await _read_object(request)
    _check_fields(data, _REPROCESS_FIELDS, ())
    try:
        options = jobs.ReprocessOptions(
            tuning=data.get("tuning", "standard"),
            guitar_source=data.get("guitar_source", "auto"),
        )
        job_id = _job_manager(request).start_reprocess(song_id, options)
    except jobs.JobBusyError as exc:
        return _error(409, "busy", str(exc))
    except (TypeError, ValueError) as exc:
        raise _BadRequest(str(exc)) from exc
    return JSONResponse({"job_id": job_id})


async def _job_events(request: Request) -> Response:
    """Stream the job's protocol messages as Server-Sent Events."""
    job = _job_manager(request).get(request.path_params["job_id"])
    if job is None:
        return _not_found()
    return StreamingResponse(_event_stream(job), media_type="text/event-stream")


async def _event_stream(job: jobs.ImportJob) -> AsyncIterator[str]:
    """Yield every message of ``job`` from the start, then end after the terminal one.

    Waiting happens in a worker thread, so the event loop is never blocked. A comment line
    is sent when the job is silent for ``SSE_KEEPALIVE_SEC``.
    """
    index = 0
    while True:
        batch, finished = await asyncio.to_thread(job.wait_messages, index, SSE_KEEPALIVE_SEC)
        if not batch and not finished:
            yield ": keep-alive\n\n"
            continue
        for message in batch:
            yield f"data: {json.dumps(message, ensure_ascii=False)}\n\n"
        index += len(batch)
        if finished:
            return


async def _cancel_job(request: Request) -> Response:
    """Cancel a running job; answer 204 whether or not it was still running."""
    if not _job_manager(request).cancel(request.path_params["job_id"]):
        return _not_found()
    return Response(status_code=204)


async def _get_settings(request: Request) -> Response:
    """Return the stored user settings."""
    return JSONResponse(settings.load().to_dict())


@_handles_bad_request
async def _put_settings(request: Request) -> Response:
    """Validate and store the user settings, then return them."""
    data = await _read_object(request)
    try:
        updated = settings.from_dict(data)
    except (TypeError, ValueError) as exc:
        raise _BadRequest(str(exc)) from exc
    try:
        settings.save(updated)
    except OSError as exc:
        logger.error("Cannot write settings: %s", exc)
        return _error(500, "settings_not_saved", "The settings could not be saved")
    return JSONResponse(updated.to_dict())


class DialogUnavailableError(RuntimeError):
    """No native dialog can be shown right now, for example before the window exists."""


class DialogProvider(Protocol):
    """Native file dialogs used by the desktop window. Tests inject a fake one.

    Both methods block until the user answers, so the server calls them in a worker
    thread. They return the chosen path, or None when the user cancels.
    """

    def open_audio(self) -> str | None:
        """Ask for one audio file to import and return its path, or None."""
        ...

    def save_export(self, suggested_name: str) -> str | None:
        """Ask where to save an export, offering ``suggested_name``; return a path or None."""
        ...


def sanitize_export_name(raw: str) -> str | None:
    """Turn a client-supplied file name into a safe Windows file name, or return None.

    Directory parts, control characters and characters that Windows forbids in file names
    are removed. The extension must be in ``EXPORT_EXTENSIONS`` (compared without case).
    Device names such as ``CON`` get a leading underscore.

    Returns:
        The cleaned file name, or None if nothing usable or the extension is not allowed.
    """
    last_part = re.split(r"[\\/]", raw)[-1]
    cleaned = "".join(
        ch
        for ch in last_part
        if ch not in _FILENAME_FORBIDDEN and unicodedata.category(ch) not in _HIDDEN_CATEGORIES
    )
    stem, suffix = os.path.splitext(cleaned.strip(" ."))
    suffix = suffix.lower()
    if suffix not in EXPORT_EXTENSIONS:
        return None
    stem = stem.strip(" .")[:_EXPORT_STEM_MAX]
    if not stem:
        return None
    if stem.split(".", 1)[0].upper() in _EXPORT_RESERVED_NAMES:
        stem = f"_{stem}"
    return f"{stem}{suffix}"


def _dialogs(request: Request) -> DialogProvider | None:
    """Return the dialog provider the application was created with, if any."""
    provider: DialogProvider | None = request.app.state.dialogs
    return provider


def _dialog_unavailable() -> JSONResponse:
    """Return the 503 answer used when no native dialog can be shown."""
    return _error(503, "dialog_unavailable", "A file dialog is not available")


async def _open_audio(request: Request) -> Response:
    """Show the Open dialog for audio files and answer with the chosen path or null."""
    provider = _dialogs(request)
    if provider is None:
        return _dialog_unavailable()
    try:
        path = await asyncio.to_thread(provider.open_audio)
    except DialogUnavailableError:
        return _dialog_unavailable()
    return JSONResponse({"path": path})


async def _read_capped(request: Request, limit: int) -> bytes | None:
    """Read the whole request body, or return None as soon as it exceeds ``limit`` bytes."""
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            return None
        chunks.append(chunk)
    return b"".join(chunks)


def _write_export(target: Path, data: bytes) -> None:
    """Write ``data`` to ``target`` through a uniquely named temp file and an atomic rename.

    The temp file is created with ``mkstemp`` in the same folder, so an existing user file
    such as ``notes.txt.tmp`` is never overwritten. It is removed if anything fails.
    """
    fd, tmp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


async def _export(request: Request) -> Response:
    """Save the posted bytes to a file the user picks in a Save-As dialog.

    The file name comes from ``?name=`` (sanitised, see ``sanitize_export_name``). The
    body is read first, so a rejected request never opens a dialog. The chosen path must
    have an allowed extension, otherwise nothing is written.
    """
    provider = _dialogs(request)
    if provider is None:
        return _dialog_unavailable()
    name = sanitize_export_name(request.query_params.get("name", DEFAULT_EXPORT_NAME))
    if name is None:
        return _error(400, "invalid_name", "The export file name or extension is not allowed")
    declared = request.headers.get("content-length")
    if declared is not None and declared.isdigit() and int(declared) > EXPORT_MAX_BYTES:
        return _error(413, "too_large", "The export is too large")
    body = await _read_capped(request, EXPORT_MAX_BYTES)
    if body is None:
        return _error(413, "too_large", "The export is too large")
    if not body:
        return _error(400, "empty_body", "The export is empty")
    try:
        chosen = await asyncio.to_thread(provider.save_export, name)
    except DialogUnavailableError:
        return _dialog_unavailable()
    if chosen is None:
        return JSONResponse({"saved_path": None})
    target = Path(chosen)
    if target.name and not target.suffix:
        # The user typed a name without an extension: use the extension of the suggestion.
        target = target.with_name(target.name.rstrip(".") + Path(name).suffix)
    if not target.is_absolute() or target.suffix.lower() not in EXPORT_EXTENSIONS:
        return _error(400, "invalid_extension", "The file must have an allowed extension")
    try:
        _write_export(target, body)
    except OSError as exc:
        logger.error("Cannot write the export: %s", exc)
        return _error(500, "export_failed", "The file could not be saved")
    logger.info("Exported %d bytes", len(body))
    return JSONResponse({"saved_path": str(target)})


def create_app(
    token: str,
    port: int,
    job_manager: jobs.JobManager | None = None,
    dialogs: DialogProvider | None = None,
) -> Starlette:
    """Build the TabStudio HTTP application bound to one token and one port.

    Args:
        token: Session token required on ``/api`` and ``/media`` requests.
        port: The loopback port the server listens on; it is the only port accepted in
            the ``Host`` header.
        job_manager: The import job manager. A new one is created if None.
        dialogs: Native file dialogs. Without them the dialog and export routes answer 503.

    Returns:
        A Starlette application with the security middleware installed.
    """
    routes = [
        Route("/api/health", _health, methods=["GET"]),
        Route("/api/diagnostics", _diagnostics, methods=["GET"]),
        Route("/api/songs", _list_songs, methods=["GET"]),
        Route("/api/songs/{song_id}", _get_song, methods=["GET"]),
        Route("/api/songs/{song_id}", _patch_song, methods=["PATCH"]),
        Route("/api/songs/{song_id}", _delete_song, methods=["DELETE"]),
        Route("/api/songs/{song_id}/reprocess", _start_reprocess, methods=["POST"]),
        Route("/api/dialog/open-audio", _open_audio, methods=["POST"]),
        Route("/api/export", _export, methods=["POST"]),
        Route("/api/import", _start_import, methods=["POST"]),
        Route("/api/jobs/{job_id}/events", _job_events, methods=["GET"]),
        Route("/api/jobs/{job_id}/cancel", _cancel_job, methods=["POST"]),
        Route("/api/settings", _get_settings, methods=["GET"]),
        Route("/api/settings", _put_settings, methods=["PUT"]),
        Route("/media/{song_id}/{rel_path:path}", _media, methods=["GET", "HEAD"]),
        Route("/api", _api_not_found),
        Route("/api/{rest:path}", _api_not_found),
        Route("/{full_path:path}", _static, methods=["GET", "HEAD"]),
    ]
    app = Starlette(
        routes=routes,
        middleware=[Middleware(_SecurityMiddleware, token=token, port=port)],
    )
    app.state.jobs = job_manager if job_manager is not None else jobs.JobManager()
    app.state.dialogs = dialogs
    return app


@dataclass
class ServerHandle:
    """A running local server: the port it listens on, its token, and a way to stop it."""

    port: int
    token: str
    _server: uvicorn.Server = field(repr=False, compare=False)
    _thread: threading.Thread = field(repr=False, compare=False)
    _sock: socket.socket = field(repr=False, compare=False)
    _jobs: jobs.JobManager | None = field(default=None, repr=False, compare=False)

    def stop(self) -> None:
        """Kill a running import, stop the server, wait for its thread, and close the socket.

        The server is stopped even if killing the import fails; that error is re-raised.
        """
        try:
            if self._jobs is not None:
                self._jobs.shutdown()
        finally:
            self._server.should_exit = True
            self._thread.join(_STOP_TIMEOUT_SEC)
            self._sock.close()


def start_server(
    job_manager: jobs.JobManager | None = None, dialogs: DialogProvider | None = None
) -> ServerHandle:
    """Start the local server on 127.0.0.1 with a fresh random port and token.

    The socket is bound to port 0, so the operating system picks a free port. uvicorn runs
    on that socket in a daemon thread. The function returns once the server is accepting
    requests.

    Args:
        job_manager: The import job manager. A default one is created if None; tests pass
            one whose worker is a fake.
        dialogs: Native file dialogs for the desktop window. None when there is no window.

    Raises:
        RuntimeError: If the server does not become ready within the timeout.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    manager = job_manager if job_manager is not None else jobs.JobManager()
    try:
        sock.bind((_LOOPBACK_HOST, 0))
        port = int(sock.getsockname()[1])
        token = secrets.token_urlsafe(32)
        config = uvicorn.Config(
            create_app(token, port, manager, dialogs),
            log_config=None,
            access_log=False,
            lifespan="off",
            ws="none",
            proxy_headers=False,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=server.run,
            kwargs={"sockets": [sock]},
            name="tabstudio-http",
            daemon=True,
        )
        thread.start()
        deadline = time.monotonic() + _READY_TIMEOUT_SEC
        while not server.started:
            if not thread.is_alive() or time.monotonic() > deadline:
                server.should_exit = True
                thread.join(_STOP_TIMEOUT_SEC)
                raise RuntimeError("The local HTTP server did not start")
            time.sleep(0.01)
    except BaseException:
        sock.close()
        raise
    return ServerHandle(
        port=port, token=token, _server=server, _thread=thread, _sock=sock, _jobs=manager
    )
