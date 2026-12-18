"""The capture folder shared with NOCCARC-MB100 Studio.

Studio stores the path in %LOCALAPPDATA%\\MTB100\\studio_snap_dir.txt.
Graph Analyser reads and writes that same file.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

CAPTURE_EXTENSIONS = {".csv", ".txt", ".xlsx", ".xlsm"}
_FOLDER_FILE = "studio_snap_dir.txt"


def memory_dir() -> Path:
    root = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(root) / "MTB100"


def read_capture_folder() -> str:
    file = memory_dir() / _FOLDER_FILE
    try:
        text = file.read_text(encoding="utf-8").strip().strip('"')
    except OSError:
        return ""
    return text if Path(text).is_dir() else ""


def write_capture_folder(folder: str) -> str:
    """Remember a real directory. Returns the stored path, or empty when it was not a directory."""
    path = Path(str(folder or "").strip().strip('"'))
    if not path.is_dir():
        return ""
    stored = str(path)
    destination = memory_dir() / _FOLDER_FILE
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(stored, encoding="utf-8")
    return stored


@dataclass(frozen=True)
class CaptureFile:
    path: Path
    relative: str
    size: int
    mtime_ns: int


def list_capture_files(folder: str, limit: int = 200) -> list[CaptureFile]:
    """CSV and Excel files in the folder and one level of capture subfolders, newest first."""
    root = Path(str(folder or "").strip().strip('"'))
    if not root.is_dir():
        return []
    found: list[CaptureFile] = []
    for dirpath, dirnames, filenames in os.walk(root):
        relative_dir = Path(dirpath).relative_to(root)
        if len(relative_dir.parts) >= 2:
            dirnames.clear()
            continue
        for name in filenames:
            if Path(name).suffix.lower() not in CAPTURE_EXTENSIONS:
                continue
            path = Path(dirpath) / name
            try:
                stat = path.stat()
            except OSError:
                continue
            relative = path.relative_to(root).as_posix()
            found.append(CaptureFile(path, relative, stat.st_size, stat.st_mtime_ns))
            if len(found) >= 800:
                break
        if len(found) >= 800:
            break
    found.sort(key=lambda item: item.mtime_ns, reverse=True)
    return found[:limit]
