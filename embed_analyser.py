"""Show the waveform analyzer inside a window owned by NOCCARC-MB100.

Usage: embed_analyser.py <parent-hwnd> [--url URL]
"""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG = ROOT / "embed.log"


def _log(text: str) -> None:
    try:
        with LOG.open("a", encoding="utf-8") as handle:
            handle.write(text.rstrip() + "\n")
    except OSError:
        pass


def _analyzer_url() -> tuple[str, object]:
    from desktop_launcher import URL, ensure_current_server, start_server, stop_server, wait_for_server

    owns = ensure_current_server()
    process = start_server() if owns else None
    if not wait_for_server(process, None, timeout=45):
        detail = ""
        launcher_log = ROOT / "launcher.log"
        if launcher_log.exists():
            detail = launcher_log.read_text(encoding="utf-8", errors="replace")[-800:]
        _log("analyzer did not start\n" + detail)
        stop_server(process)
        raise SystemExit(1)
    return URL, process if owns else None


def _host(parent_hwnd: int, url: str) -> None:
    import clr
    from webview.util import interop_dll_path

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    clr.AddReference(interop_dll_path("Microsoft.Web.WebView2.WinForms.dll"))
    for platform in ("win-x64", "win-arm64", "win-x86"):
        os.environ["Path"] = interop_dll_path(platform) + ";" + os.environ.get("Path", "")

    import System.Windows.Forms as WinForms
    from System import Uri
    from System.Drawing import Color, Size
    from System.Threading import ApartmentState, Thread, ThreadStart
    from Microsoft.Web.WebView2.WinForms import CoreWebView2CreationProperties, WebView2

    user32 = ctypes.windll.user32
    GWL_STYLE = -16
    WS_CHILD = 0x40000000
    WS_VISIBLE = 0x10000000
    WS_CAPTION = 0x00C00000
    WS_THICKFRAME = 0x00040000
    WS_POPUP = 0x80000000
    SWP_NOZORDER = 0x0004
    SWP_NOACTIVATE = 0x0010
    SWP_FRAMECHANGED = 0x0020
    SWP_SHOWWINDOW = 0x0040

    user32.GetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.GetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongPtrW.restype = ctypes.c_ssize_t
    user32.SetWindowLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
    user32.SetParent.argtypes = [wintypes.HWND, wintypes.HWND]
    user32.SetParent.restype = wintypes.HWND
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.MoveWindow.argtypes = [
        wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.BOOL,
    ]

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    placed = {"attached": False, "w": -1, "h": -1}

    def fit(form) -> bool:
        """Attach once. Later ticks only move the window when the frame size changes."""
        if not user32.IsWindow(parent_hwnd):
            return False
        rect = RECT()
        if not user32.GetClientRect(parent_hwnd, ctypes.byref(rect)):
            return False
        width = rect.right - rect.left
        height = rect.bottom - rect.top
        if width < 2 or height < 2:
            return True
        hwnd = form.Handle.ToInt64()
        if not placed["attached"]:
            style = user32.GetWindowLongPtrW(hwnd, GWL_STYLE)
            style = (style & ~WS_CAPTION & ~WS_THICKFRAME & ~WS_POPUP) | WS_CHILD | WS_VISIBLE
            user32.SetWindowLongPtrW(hwnd, GWL_STYLE, style)
            user32.SetParent(hwnd, parent_hwnd)
            user32.SetWindowPos(
                hwnd, 0, 0, 0, width, height,
                SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED | SWP_SHOWWINDOW,
            )
            placed["attached"] = True
            placed["w"] = width
            placed["h"] = height
            return True
        if width == placed["w"] and height == placed["h"]:
            return True
        user32.MoveWindow(hwnd, 0, 0, width, height, False)
        placed["w"] = width
        placed["h"] = height
        return True

    def create() -> None:
      try:
        _create_form()
      except Exception as error:
        _log(f"{type(error).__name__}: {error}")

    def _create_form() -> None:
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "MTB100" / "graph-webview"
        cache.mkdir(parents=True, exist_ok=True)
        form = WinForms.Form()
        form.FormBorderStyle = getattr(WinForms.FormBorderStyle, "None")
        form.ShowInTaskbar = False
        form.Text = "Graph Analyser"
        form.BackColor = Color.FromArgb(255, 12, 15, 20)
        form.ClientSize = Size(1100, 720)
        view = WebView2()
        props = CoreWebView2CreationProperties()
        props.UserDataFolder = str(cache)
        props.AdditionalBrowserArguments = "--disable-features=ElasticOverscroll"
        view.CreationProperties = props
        view.Dock = WinForms.DockStyle.Fill
        view.DefaultBackgroundColor = form.BackColor
        form.Controls.Add(view)
        form.Show()
        if not fit(form):
            _log(f"parent window {parent_hwnd} was not available")
            form.Close()
            return
        _log(f"parented to {parent_hwnd}")
        view.Source = Uri(url)

        def tick(_sender, _event) -> None:
            if not fit(form):
                timer.Stop()
                form.Close()

        timer = WinForms.Timer()
        timer.Interval = 200
        timer.Tick += tick
        timer.Start()
        WinForms.Application.Run(form)

    thread = Thread(ThreadStart(create))
    thread.SetApartmentState(ApartmentState.STA)
    thread.Start()
    while thread.IsAlive:
        thread.Join(500)


def main() -> None:
    LOG.write_text("", encoding="utf-8")
    if len(sys.argv) < 2:
        _log("missing parent window")
        raise SystemExit(2)
    parent = int(sys.argv[1])
    owned = None
    try:
        if "--url" in sys.argv:
            url = sys.argv[sys.argv.index("--url") + 1]
        else:
            url, owned = _analyzer_url()
        _log(f"open {url}")
        _host(parent, url)
    except Exception as error:
        _log(f"{type(error).__name__}: {error}")
        raise
    finally:
        if owned is not None:
            from desktop_launcher import stop_server

            stop_server(owned)


if __name__ == "__main__":
    main()
