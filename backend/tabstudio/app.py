"""Desktop window of TabStudio: single instance, logging, pywebview and native dialogs.

``main`` starts the local HTTP server (plan §4.6, ADR-0005) and opens a pywebview window on
its URL. Closing the window stops the server and kills any running import. pywebview is
imported only inside the functions that need it, so importing this module needs no display
and no WebView2 runtime.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import TYPE_CHECKING, Any
from urllib.parse import urlencode

from tabstudio import paths, server

if TYPE_CHECKING:
    import webview

logger = logging.getLogger(__name__)

WINDOW_TITLE = "TabStudio"
WINDOW_WIDTH = 1280
WINDOW_HEIGHT = 800
WINDOW_MIN_SIZE = (1100, 700)
WINDOW_BACKGROUND = "#141113"
GUI_BACKEND = "edgechromium"
LOOPBACK_HOST = "127.0.0.1"
MUTEX_NAME = "Local\\TabStudio.SingleInstance"
APP_USER_MODEL_ID = "TabStudio.App"
ALREADY_RUNNING_MESSAGE = "TabStudio is already running."
EXIT_ALREADY_RUNNING = 3
LOG_FILE_NAME = "app.log"
LOG_MAX_BYTES = 1_000_000
LOG_BACKUP_COUNT = 3
AUDIO_EXTENSIONS: tuple[str, ...] = ("mp3", "wav", "flac", "ogg")
EXPORT_FILE_TYPES: tuple[str, ...] = ("Guitar Pro tab (*.gp;*.gp5)", "Text tab (*.txt)")

_ERROR_ALREADY_EXISTS = 183
_MESSAGE_BOX_OK_ICON = 0x40

MutexFactory = Callable[[str], bool]
Notifier = Callable[[str], None]
AppIdSetter = Callable[[str], int]


def build_url(port: int, token: str) -> str:
    """Return the page URL of the window: the loopback address with the session token.

    The token is percent-encoded. A token of URL-safe characters comes out unchanged.
    """
    return f"http://{LOOPBACK_HOST}:{port}/?{urlencode({server.TOKEN_QUERY_KEY: token})}"


def audio_file_types() -> tuple[str, ...]:
    """Return the file-type filter of the Open dialog, in pywebview's ``Name (*.ext)`` form."""
    globs = ";".join(f"*.{extension}" for extension in AUDIO_EXTENSIONS)
    return (f"Audio files ({globs})",)


def export_file_types() -> tuple[str, ...]:
    """Return the file-type filter of the Save-As dialog for exports."""
    return EXPORT_FILE_TYPES


def configure_logging(logs: Path, *, max_bytes: int = LOG_MAX_BYTES) -> Path:
    """Send the root logger to ``app.log`` in ``logs`` through a rotating file handler.

    Calling it again with the same folder adds no second handler.

    Returns:
        The path of the log file.
    """
    logs.mkdir(parents=True, exist_ok=True)
    log_path = logs / LOG_FILE_NAME
    root = logging.getLogger()
    for handler in root.handlers:
        if isinstance(handler, RotatingFileHandler) and os.path.abspath(
            handler.baseFilename
        ) == os.path.abspath(log_path):
            return log_path
    handler = RotatingFileHandler(
        log_path, maxBytes=max_bytes, backupCount=LOG_BACKUP_COUNT, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    return log_path


def _create_named_mutex(name: str) -> bool:
    """Create the named mutex and return True if another process already created it.

    The handle is deliberately kept open for the life of the process, so the mutex stays
    owned by this instance. Off Windows there is no mutex, so the answer is always False.

    Raises:
        OSError: If Windows refuses to create the mutex.
    """
    if sys.platform != "win32":
        return False
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create_mutex = kernel32.CreateMutexW
    create_mutex.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    create_mutex.restype = ctypes.c_void_p
    handle = create_mutex(None, 0, name)
    error = ctypes.get_last_error()
    if not handle:
        raise ctypes.WinError(error)
    return error == _ERROR_ALREADY_EXISTS


def _show_already_running(message: str) -> None:
    """Tell the user that another instance runs; a message box on Windows, else the log."""
    if sys.platform != "win32":
        logger.warning(message)
        return
    ctypes.windll.user32.MessageBoxW(None, message, WINDOW_TITLE, _MESSAGE_BOX_OK_ICON)


def claim_single_instance(
    create_mutex: MutexFactory | None = None,
    notify: Notifier | None = None,
    name: str = MUTEX_NAME,
) -> bool:
    """Return True if this is the only running instance; otherwise notify and return False.

    The factory and the notifier default to the Windows implementations and are looked up
    at call time, so tests can replace them. If the mutex cannot be created at all, the
    application starts anyway and a warning is logged: a broken guard should not block the
    user from working.
    """
    factory = create_mutex if create_mutex is not None else _create_named_mutex
    show = notify if notify is not None else _show_already_running
    try:
        already_running = factory(name)
    except OSError as exc:
        logger.warning("Single-instance check unavailable: %s", exc)
        return True
    if already_running:
        logger.info("Another instance is running; exiting")
        show(ALREADY_RUNNING_MESSAGE)
        return False
    return True


def _windows_set_app_user_model_id(model_id: str) -> int:
    """Call SetCurrentProcessExplicitAppUserModelID and return its HRESULT."""
    shell32 = ctypes.WinDLL("shell32")
    setter = shell32.SetCurrentProcessExplicitAppUserModelID
    setter.argtypes = [ctypes.c_wchar_p]
    setter.restype = ctypes.c_long
    return int(setter(model_id))


def set_app_user_model_id(
    model_id: str = APP_USER_MODEL_ID, setter: AppIdSetter | None = None
) -> bool:
    """Set the Windows AppUserModelID so the taskbar groups this process as TabStudio.

    The call is cosmetic, so any failure is logged and reported as False instead of raised.
    Off Windows, and without an injected setter, nothing is called.

    Returns:
        True if the ID was set (HRESULT 0). False off Windows or on failure.
    """
    if setter is None:
        if sys.platform != "win32":
            return False
        setter = _windows_set_app_user_model_id
    try:
        hresult = setter(model_id)
    except Exception:
        logger.warning("Cannot set the AppUserModelID", exc_info=True)
        return False
    if hresult != 0:
        logger.warning("Cannot set the AppUserModelID: HRESULT 0x%08X", hresult & 0xFFFFFFFF)
        return False
    return True


def _first_path(result: Any) -> str | None:
    """Return the first path of a pywebview dialog answer, or None when cancelled."""
    if not result:
        return None
    if isinstance(result, str):
        return result
    return str(next(iter(result)))


class WebViewDialogs:
    """Native Open and Save-As dialogs of the pywebview window (``DialogProvider``).

    The server calls these methods from a worker thread, so the event loop never waits.
    A lock keeps two dialogs from being open at once. ``attach`` must be called with the
    window before the first request can arrive.
    """

    def __init__(self) -> None:
        """Create a provider with no window yet."""
        self._window: webview.Window | None = None
        self._dialog_lock = threading.Lock()

    def attach(self, window: webview.Window) -> None:
        """Use ``window`` as the parent of every dialog from now on."""
        self._window = window

    def open_audio(self) -> str | None:
        """Show the Open dialog for audio files and return the chosen path or None.

        Raises:
            server.DialogUnavailableError: If no window is attached or the window fails.
        """
        import webview

        return self._ask(webview.FileDialog.OPEN, file_types=audio_file_types())

    def save_export(self, suggested_name: str) -> str | None:
        """Show the Save-As dialog with ``suggested_name`` and return the path or None.

        Raises:
            server.DialogUnavailableError: If no window is attached or the window fails.
        """
        import webview

        return self._ask(
            webview.FileDialog.SAVE,
            save_filename=suggested_name,
            file_types=export_file_types(),
        )

    def _ask(self, dialog_type: Any, **options: Any) -> str | None:
        """Run one native dialog, one at a time, and return the first chosen path.

        A closed or broken window raises ``DialogUnavailableError`` so the client gets a 503.
        """
        window = self._require_window()
        with self._dialog_lock:
            try:
                result = window.create_file_dialog(dialog_type, **options)
            except Exception as exc:
                logger.warning("The file dialog failed: %s", exc)
                raise server.DialogUnavailableError("The file dialog failed") from exc
        return _first_path(result)

    def _require_window(self) -> webview.Window:
        """Return the attached window or raise ``DialogUnavailableError``."""
        if self._window is None:
            raise server.DialogUnavailableError("The window is not open yet")
        return self._window


def _run_window(url: str, dialogs: WebViewDialogs) -> None:
    """Create the TabStudio window on ``url`` and block until the user closes it."""
    import webview

    window = webview.create_window(
        WINDOW_TITLE,
        url,
        width=WINDOW_WIDTH,
        height=WINDOW_HEIGHT,
        min_size=WINDOW_MIN_SIZE,
        background_color=WINDOW_BACKGROUND,
    )
    dialogs.attach(window)
    webview.start(gui=GUI_BACKEND)


def main() -> int:
    """Run the desktop application and return the process exit code.

    The order matters: runtime folders first, then logging, then the single-instance check
    (so a second copy does not start a server), then the AppUserModelID, the server, and
    finally the window. The server is stopped when the window closes, even after an error.
    """
    paths.configure_runtime_env()
    configure_logging(paths.logs_dir())
    if not claim_single_instance():
        return EXIT_ALREADY_RUNNING
    set_app_user_model_id()
    dialogs = WebViewDialogs()
    try:
        handle = server.start_server(dialogs=dialogs)
    except Exception:
        logger.exception("The local server could not start")
        return 1
    logger.info("Local server started on port %d", handle.port)
    try:
        _run_window(build_url(handle.port, handle.token), dialogs)
    except Exception:
        logger.exception("The window stopped with an error")
        return 1
    finally:
        try:
            handle.stop()
        except Exception:
            logger.exception("The server did not stop cleanly")
        logger.info("TabStudio closed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
