"""Open the Noccarc Waveform Analyzer in a desktop window.

Closing the window stops the local server that this launcher started.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
APP = ROOT / "app.py"
LOG = ROOT / "launcher.log"
HOST = "127.0.0.1"
PORT = 8501
URL = f"http://{HOST}:{PORT}"
CREATE_NO_WINDOW = 0x08000000


def python_exe() -> str:
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        sibling = executable.with_name("python.exe")
        if sibling.exists():
            return str(sibling)
    return str(executable)


def port_is_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((HOST, port)) == 0


def server_is_up() -> bool:
    try:
        with urllib.request.urlopen(URL, timeout=1) as response:
            return response.status < 500
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def start_server() -> subprocess.Popen:
    LOG.write_text("", encoding="utf-8")
    log = open(LOG, "a", encoding="utf-8")
    startup = subprocess.STARTUPINFO()
    startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startup.wShowWindow = 0
    return subprocess.Popen(
        [
            python_exe(),
            "-m",
            "streamlit",
            "run",
            str(APP),
            "--server.headless",
            "true",
            "--server.address",
            HOST,
            "--server.port",
            str(PORT),
            "--browser.gatherUsageStats",
            "false",
            "--server.fileWatcherType",
            "none",
        ],
        cwd=ROOT,
        stdout=log,
        stderr=subprocess.STDOUT,
        startupinfo=startup,
        creationflags=CREATE_NO_WINDOW,
    )


def stop_server(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(process.pid)],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )


def wait_for_server(process: subprocess.Popen | None, splash=None, timeout: float = 45) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if splash is not None:
            try:
                splash.update()
            except Exception:
                return False
        if server_is_up():
            return True
        if process is not None and process.poll() is not None:
            return False
        time.sleep(0.25)
    return False


def message_box(text: str, title: str = "Noccarc Waveform Analyzer") -> None:
    import ctypes

    ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)


def show_starting_window():
    import tkinter as tk

    root = tk.Tk()
    root.title("Noccarc Waveform Analyzer")
    root.resizable(False, False)
    root.configure(bg="#0c0f14")
    width, height = 460, 150
    x = (root.winfo_screenwidth() - width) // 2
    y = (root.winfo_screenheight() - height) // 3
    root.geometry(f"{width}x{height}+{x}+{y}")
    tk.Label(
        root,
        text="Noccarc Waveform Analyzer",
        bg="#0c0f14",
        fg="#d5dde6",
        font=("Segoe UI", 16, "bold"),
    ).pack(pady=(28, 6))
    tk.Label(
        root,
        text="Starting the waveform window…",
        bg="#0c0f14",
        fg="#8ea0b5",
        font=("Segoe UI", 11),
    ).pack()
    root.update()
    return root


def open_desktop_window() -> bool:
    try:
        import webview
    except ImportError:
        return False
    window = webview.create_window(
        "Noccarc Waveform Analyzer",
        URL,
        width=1480,
        height=940,
        min_size=(1100, 720),
    )
    webview.start()
    del window
    return True


def open_browser_controls(process: subprocess.Popen | None) -> None:
    import tkinter as tk

    webbrowser.open(URL)
    root = tk.Tk()
    root.title("Noccarc Waveform Analyzer")
    root.resizable(False, False)
    root.geometry("420x160")
    tk.Label(root, text="The analyzer is open in your browser.", font=("Segoe UI", 11)).pack(pady=(24, 8))
    tk.Label(root, text=URL, font=("Consolas", 10)).pack()

    def quit_app() -> None:
        stop_server(process)
        root.destroy()

    tk.Button(root, text="Quit and stop the analyzer", command=quit_app).pack(pady=16)
    root.protocol("WM_DELETE_WINDOW", quit_app)
    root.mainloop()


def listener_pid(port: int) -> int | None:
    result = subprocess.run(
        ["netstat", "-ano", "-p", "tcp"],
        capture_output=True,
        text=True,
        creationflags=CREATE_NO_WINDOW,
    )
    needle = f":{port}"
    for line in result.stdout.splitlines():
        if "LISTENING" not in line or needle not in line:
            continue
        parts = line.split()
        if len(parts) < 2 or not parts[1].endswith(f":{port}"):
            continue
        try:
            return int(parts[-1])
        except ValueError:
            continue
    return None


def _source_stamp() -> str:
    """Every file the running server loads. Any change here restarts the server on next launch."""
    paths = [APP, ROOT / "desktop_launcher.py"]
    for folder in ("core", "utils", "visualization"):
        for pattern in ("*.py", "*.js", "*.html", "*.css"):
            paths.extend(sorted((ROOT / folder).glob(pattern)))
    parts = []
    for path in paths:
        try:
            parts.append(f"{path.name}:{path.stat().st_mtime_ns}")
        except OSError:
            parts.append(f"{path.name}:missing")
    return "\n".join(parts)


def _stamp_path() -> Path:
    root = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    return root / "MTB100" / "analyzer.build"


def write_build_stamp() -> None:
    path = _stamp_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_source_stamp(), encoding="utf-8")


def server_is_current() -> bool:
    if not port_is_open(PORT):
        return False
    try:
        running = _stamp_path().read_text(encoding="utf-8").strip()
    except OSError:
        return False
    return running == _source_stamp()


def ensure_current_server() -> bool:
    """Start a server when the one on this port is missing or still serving an older page.

    Returns True when the caller should launch the server.
    """
    if server_is_current():
        return False
    replace_running_server()
    return True


def replace_running_server() -> None:
    """Stop an analyzer left on port 8501 so the next start loads the current page."""
    pid = listener_pid(PORT)
    if pid is None:
        return
    subprocess.run(
        ["taskkill", "/F", "/T", "/PID", str(pid)],
        capture_output=True,
        creationflags=CREATE_NO_WINDOW,
    )
    deadline = time.time() + 8
    while time.time() < deadline and port_is_open(PORT):
        time.sleep(0.2)


def main() -> None:
    if not APP.exists():
        message_box(f"Could not find the analyzer:\n{APP}")
        return

    splash = show_starting_window()
    owns_server = ensure_current_server()
    process = start_server() if owns_server else None
    ready = wait_for_server(process, splash)
    try:
        splash.destroy()
    except Exception:
        pass

    if not ready:
        detail = ""
        if LOG.exists():
            detail = LOG.read_text(encoding="utf-8", errors="replace")[-1200:]
        message_box("The analyzer did not start.\n\n" + detail)
        stop_server(process)
        return

    if open_desktop_window():
        if owns_server:
            stop_server(process)
        return

    open_browser_controls(process if owns_server else None)


if __name__ == "__main__":
    main()
