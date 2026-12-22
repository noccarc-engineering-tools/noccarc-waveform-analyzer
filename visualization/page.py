"""Assemble the standalone oscilloscope page from the Plotly figure and original samples."""

from __future__ import annotations

import json
import math
from pathlib import Path

import plotly

from visualization.axis_configuration import initial_x_range
from visualization.waveform_plot import Y_MAX, Y_MIN, build_figure, client_figure, trace_color

ROOT = Path(__file__).resolve().parent


def plotly_js_text() -> str:
    package = Path(plotly.__file__).resolve().parent
    candidates = [
        package / "package_data" / "plotly.min.js",
        package / "package_data" / "plotly.js",
        package / "labextension" / "static" / "plotly.min.js",
    ]
    for path in candidates:
        if path.is_file() and path.stat().st_size > 1000:
            return path.read_text(encoding="utf-8")
    searched = ", ".join(str(path) for path in candidates)
    raise FileNotFoundError(f"Could not find Plotly.js. Looked in: {searched}")


def build_meta(acquisition, *, embedded: bool, snapshot_url: str = "", shared_folder: str = "") -> dict:
    elapsed = [float(value) for value in acquisition.elapsed_ms.tolist()]
    full_start = elapsed[0] if elapsed else 0.0
    full_end = elapsed[-1] if elapsed else 1.0
    x0, x1 = initial_x_range(full_start, full_end)
    return {
        "filename": acquisition.filename,
        "timeName": acquisition.time_name,
        "timeUnit": acquisition.time_unit,
        "xTitle": getattr(acquisition, "x_title", "Time (ms)"),
        "xUnit": getattr(acquisition, "x_unit", "ms"),
        "t": elapsed,
        "signals": [
            {"name": signal.name, "color": trace_color(index), "y": _numbers(signal.values)}
            for index, signal in enumerate(acquisition.signals)
        ],
        "originalIndex": [int(value) for value in acquisition.original_index.tolist()],
        "originalTime": _numbers(acquisition.original_time),
        "initial": {"x0": x0, "x1": x1},
        "full": {"x0": full_start, "x1": full_end},
        "yRange": [Y_MIN, Y_MAX],
        "sampleCount": len(elapsed),
        "embedded": embedded,
        "snapshotUrl": snapshot_url,
        "sharedFolder": shared_folder,
    }


def render_analyzer(
    acquisition,
    *,
    embedded: bool,
    plotly_js: str | None = None,
    snapshot_url: str = "",
    shared_folder: str = "",
) -> str:
    figure = build_figure(
        acquisition.elapsed_ms,
        [(signal.name, signal.values) for signal in acquisition.signals],
    )
    return render_page(
        client_figure(figure),
        build_meta(
            acquisition,
            embedded=embedded,
            snapshot_url=snapshot_url,
            shared_folder=shared_folder,
        ),
        plotly_js or plotly_js_text(),
    )


def render_page(figure_spec: dict, meta: dict, plotly_js: str) -> str:
    shell = (ROOT / "viewer_shell.html").read_text(encoding="utf-8")
    css = (ROOT / "viewer.css").read_text(encoding="utf-8")
    analysis = (ROOT / "analysis.js").read_text(encoding="utf-8")
    viewer = (ROOT / "viewer.js").read_text(encoding="utf-8")
    page = shell.replace("/*__CSS__*/", css)
    page = page.replace("/*__PLOTLY__*/", _safe_script(plotly_js))
    page = page.replace("/*__ANALYSIS__*/", _safe_script(analysis))
    page = page.replace("/*__VIEWER__*/", _safe_script(viewer))
    page = page.replace("__FIGURE_JSON__", _safe_json(figure_spec))
    page = page.replace("__META_JSON__", _safe_json(meta))
    return page


def _numbers(values) -> list[float | None]:
    output: list[float | None] = []
    for value in values.tolist():
        number = float(value)
        output.append(number if math.isfinite(number) else None)
    return output


def _safe_json(payload: dict) -> str:
    return json.dumps(payload, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")


def _safe_script(source: str) -> str:
    return source.replace("</", "<\\/")
