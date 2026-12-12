"""Local HTTP server between the Python backend and the UI (plan §4.6, ADR-0005).

The server listens only on 127.0.0.1 on a port chosen by the operating system. Every
``/api`` and ``/media`` request needs the session token, and every request must carry a
``Host`` header that names this exact server (DNS-rebinding defence). All responses carry
the cross-origin isolation headers required by the audio engine.
"""

import logging
import secrets
import socket
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import parse_qs

import uvicorn
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tabstudio import __version__, paths

logger = logging.getLogger(__name__)

TOKEN_HEADER = "x-tabstudio-token"
TOKEN_QUERY_KEY = "t"
_LOOPBACK_HOST = "127.0.0.1"
_READY_TIMEOUT_SEC = 10.0
_STOP_TIMEOUT_SEC = 5.0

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


async def _health(request: Request) -> Response:
    """Report that the server is alive and which TabStudio version it runs."""
    return JSONResponse({"ok": True, "version": __version__})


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


def create_app(token: str, port: int) -> Starlette:
    """Build the TabStudio HTTP application bound to one token and one port.

    Args:
        token: Session token required on ``/api`` and ``/media`` requests.
        port: The loopback port the server listens on; it is the only port accepted in
            the ``Host`` header.

    Returns:
        A Starlette application with the security middleware installed.
    """
    routes = [
        Route("/api/health", _health, methods=["GET"]),
        Route("/media/{song_id}/{rel_path:path}", _media, methods=["GET", "HEAD"]),
        Route("/api", _api_not_found),
        Route("/api/{rest:path}", _api_not_found),
        Route("/{full_path:path}", _static, methods=["GET", "HEAD"]),
    ]
    return Starlette(
        routes=routes,
        middleware=[Middleware(_SecurityMiddleware, token=token, port=port)],
    )


@dataclass
class ServerHandle:
    """A running local server: the port it listens on, its token, and a way to stop it."""

    port: int
    token: str
    _server: uvicorn.Server = field(repr=False, compare=False)
    _thread: threading.Thread = field(repr=False, compare=False)
    _sock: socket.socket = field(repr=False, compare=False)

    def stop(self) -> None:
        """Ask the server to shut down, wait for its thread, and release the socket."""
        self._server.should_exit = True
        self._thread.join(_STOP_TIMEOUT_SEC)
        self._sock.close()


def start_server() -> ServerHandle:
    """Start the local server on 127.0.0.1 with a fresh random port and token.

    The socket is bound to port 0, so the operating system picks a free port. uvicorn runs
    on that socket in a daemon thread. The function returns once the server is accepting
    requests.

    Raises:
        RuntimeError: If the server does not become ready within the timeout.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind((_LOOPBACK_HOST, 0))
        port = int(sock.getsockname()[1])
        token = secrets.token_urlsafe(32)
        config = uvicorn.Config(
            create_app(token, port),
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
    return ServerHandle(port=port, token=token, _server=server, _thread=thread, _sock=sock)
