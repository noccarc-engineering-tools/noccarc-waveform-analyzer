"""Save a graph snapshot into a folder the user names."""

from __future__ import annotations

import base64
import ctypes
import json
import re
import sys
import threading
from ctypes import wintypes
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_URL: str | None = None
_LOCK = threading.Lock()
_DIALOG_LOCK = threading.Lock()
_LAST_FOLDER = ""

class _BROWSEINFOW(ctypes.Structure):
    _fields_ = [
        ("hwndOwner", wintypes.HWND),
        ("pidlRoot", ctypes.c_void_p),
        ("pszDisplayName", ctypes.c_wchar_p),
        ("lpszTitle", ctypes.c_wchar_p),
        ("ulFlags", wintypes.UINT),
        ("lpfn", ctypes.c_void_p),
        ("lParam", wintypes.LPARAM),
        ("iImage", ctypes.c_int),
    ]


_BROWSE_CALLBACK = ctypes.WINFUNCTYPE(
    ctypes.c_int,
    wintypes.HWND,
    wintypes.UINT,
    wintypes.LPARAM,
    wintypes.LPARAM,
)


def save_snapshot(folder: str, test_name: str, png: bytes, report: str) -> dict[str, str]:
    """Write `{test name}_{time}.png` and a matching text report. Does not overwrite."""
    if not str(test_name).strip():
        raise ValueError("Enter a test name.")
    if not str(folder).strip():
        raise ValueError("Enter a folder path.")
    if len(png) < 32:
        raise ValueError("The graph image was empty.")
    directory = Path(folder).expanduser()
    directory.mkdir(parents=True, exist_ok=True)
    if not directory.is_dir():
        raise ValueError("That folder path is not a directory.")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    stem = f"{_safe_stem(test_name)}_{stamp}"
    png_path = directory / f"{stem}.png"
    report_path = directory / f"{stem}.txt"
    png_path.write_bytes(png)
    report_path.write_text(report, encoding="utf-8")
    return {"png": str(png_path), "report": str(report_path)}


def choose_folder(current: str) -> str:
    """Open a folder dialog. An empty string means cancelled or the dialog could not be shown."""
    global _LAST_FOLDER
    with _DIALOG_LOCK:
        initial = _usable_directory(current) or _usable_directory(_LAST_FOLDER)
        try:
            chosen = _open_folder_dialog(initial)
        except Exception:
            chosen = ""
        folder = _usable_directory(chosen)
        if folder:
            _LAST_FOLDER = folder
        return folder or ""


def _usable_directory(value: str) -> str:
    text = str(value or "").strip().strip('"')
    if not text:
        return ""
    try:
        path = Path(text).expanduser()
        if path.is_dir():
            return str(path)
    except (OSError, ValueError):
        return ""
    return ""


def _open_folder_dialog(initial: str) -> str:
    if sys.platform == "win32":
        try:
            return _windows_folder_dialog(initial)
        except Exception:
            pass
    return _tk_folder_dialog(initial)


def _windows_folder_dialog(initial: str) -> str:
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    ole32.CoInitialize.argtypes = [ctypes.c_void_p]
    ole32.CoInitialize.restype = ctypes.HRESULT
    ole32.CoUninitialize.argtypes = []
    ole32.CoUninitialize.restype = None
    ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole32.CoTaskMemFree.restype = None
    shell32.SHBrowseForFolderW.argtypes = [ctypes.POINTER(_BROWSEINFOW)]
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p]
    shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = ctypes.c_ssize_t
    user32.GetForegroundWindow.argtypes = []
    user32.GetForegroundWindow.restype = wintypes.HWND

    started = ole32.CoInitialize(None)
    if int(started) < 0:
        raise OSError("The folder dialog could not be shown.")
    try:
        display = ctypes.create_unicode_buffer(260)
        title = ctypes.create_unicode_buffer("Choose a folder for the snapshot")
        path_buf = ctypes.create_unicode_buffer(initial or "")

        def _on_browse(hwnd, msg, _lparam, data):
            if msg == 1 and data:
                user32.SendMessageW(hwnd, 0x467, 1, data)
            return 0

        callback = _BROWSE_CALLBACK(_on_browse)
        info = _BROWSEINFOW()
        info.hwndOwner = user32.GetForegroundWindow()
        info.pszDisplayName = ctypes.cast(display, ctypes.c_wchar_p)
        info.lpszTitle = ctypes.cast(title, ctypes.c_wchar_p)
        info.ulFlags = 0x0001 | 0x0010 | 0x0040
        if initial:
            info.lpfn = ctypes.cast(callback, ctypes.c_void_p)
            info.lParam = ctypes.addressof(path_buf)
        pidl = shell32.SHBrowseForFolderW(ctypes.byref(info))
        if not pidl:
            return ""
        try:
            chosen = ctypes.create_unicode_buffer(32768)
            if not shell32.SHGetPathFromIDListW(pidl, chosen):
                return ""
            return chosen.value
        finally:
            ole32.CoTaskMemFree(pidl)
    finally:
        ole32.CoUninitialize()


def _tk_folder_dialog(initial: str) -> str:
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    try:
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except tk.TclError:
            pass
        options = {"title": "Choose a folder for the snapshot", "parent": root}
        if initial:
            options["initialdir"] = initial
        chosen = filedialog.askdirectory(**options)
        return chosen or ""
    finally:
        root.destroy()


def snapshot_url() -> str:
    """Local address the page posts a snapshot to. Started once per process."""
    global _URL
    with _LOCK:
        if _URL:
            return _URL
        server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        thread = threading.Thread(target=server.serve_forever, name="snapshot-saver", daemon=True)
        thread.start()
        port = server.server_address[1]
        _URL = f"http://127.0.0.1:{port}/snapshot"
        return _URL


def _safe_stem(test_name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", test_name).strip().rstrip(". ")
    cleaned = re.sub(r"\s+", "_", cleaned)
    return (cleaned[:80] or "snapshot")


class _Handler(BaseHTTPRequestHandler):
    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors()
        self.end_headers()

    def do_POST(self) -> None:
        path = self.path.split("?", 1)[0]
        if path == "/browse":
            self._browse()
            return
        if path != "/snapshot":
            self._send(404, {"ok": False, "message": "Not found."})
            return
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0 or length > 25_000_000:
            self._send(400, {"ok": False, "message": "Snapshot is empty or too large."})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            png = base64.b64decode(payload.get("pngBase64") or "", validate=False)
            saved = save_snapshot(
                str(payload.get("folder") or ""),
                str(payload.get("testName") or ""),
                png,
                str(payload.get("report") or ""),
            )
        except Exception as error:
            self._send(400, {"ok": False, "message": str(error)})
            return
        self._send(200, {"ok": True, "message": saved["png"], "report": saved["report"]})

    def _browse(self) -> None:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length < 0 or length > 100_000:
            self._send(400, {"ok": False, "folder": "", "message": "The typed folder path stays."})
            return
        current = ""
        if length:
            try:
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                current = str(payload.get("current") or "")
            except Exception:
                current = ""
        try:
            folder = choose_folder(current)
        except Exception:
            folder = ""
        if not folder:
            self._send(200, {"ok": True, "folder": "", "message": "The typed folder path stays."})
            return
        from utils.shared_folder import write_capture_folder

        write_capture_folder(folder)
        self._send(200, {"ok": True, "folder": folder, "message": folder})

    def _send(self, status: int, body: dict) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def log_message(self, format: str, *args) -> None:
        return
