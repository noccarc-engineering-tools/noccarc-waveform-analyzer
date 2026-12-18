"""One waveform graph. Time is on X. Every selected column is a trace on the same Y axis."""

from __future__ import annotations

import math

import numpy as np
import plotly.graph_objects as go
from visualization.axis_configuration import initial_x_range, major_dtick, nice_y_step, padded_y_range, tick_format

TRACE_COLORS = (
    "#3ee08f",
    "#4aa3ff",
    "#ffc857",
    "#ff5a5a",
    "#d56bff",
    "#5ce1e6",
    "#ff8a3d",
    "#b6f25c",
)
GRID = "#243041"
MINOR_GRID = "#1a2330"
PAPER = "#0c0f14"
PLOT = "#10151c"
TICK = "#9aabbd"
Y_MIN = 0.0
Y_MAX = 100000.0


def trace_color(index: int) -> str:
    return TRACE_COLORS[index % len(TRACE_COLORS)]


def build_figure(
    elapsed_ms: np.ndarray,
    signals: list[tuple[str, np.ndarray]],
) -> go.Figure:
    """All selected columns share one graph so their values can be compared in time."""
    if not signals:
        raise ValueError("Choose at least one column for the Y axis.")
    times = [float(value) for value in elapsed_ms.tolist()]
    trace_type = go.Scattergl if len(times) > 8000 else go.Scatter
    x0, x1 = initial_x_range(times[0] if times else 0.0, times[-1] if times else 1.0)
    dtick = major_dtick(x1 - x0)
    y0, y1 = padded_y_range(_window_values(elapsed_ms, signals, x0, x1))
    y_step = nice_y_step(y1 - y0)

    figure = go.Figure()
    for index, (name, values) in enumerate(signals):
        figure.add_trace(
            trace_type(
                x=times,
                y=_series(values),
                mode="lines",
                name=name,
                line={"color": trace_color(index), "width": 1.6},
                connectgaps=False,
                hoverinfo="skip",
            )
        )
    figure.update_yaxes(
        range=[y0, y1],
        autorange=False,
        tick0=0,
        dtick=y_step,
        tickformat=",.0f" if y_step >= 1 else ",.3f",
        exponentformat="none",
        showticklabels=True,
        showgrid=True,
        gridcolor=GRID,
        zeroline=False,
        automargin=True,
        color=TICK,
        tickfont={"color": TICK, "size": 11},
        ticks="outside",
        tickcolor=TICK,
    )
    _style_x(figure, dtick, x0, x1)
    figure.update_layout(
        paper_bgcolor=PAPER,
        plot_bgcolor=PLOT,
        font={"family": "Segoe UI, sans-serif", "color": "#d5dde6", "size": 12},
        legend={
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "x": 0,
            "bgcolor": "rgba(0,0,0,0)",
        },
        margin={"l": 58, "r": 14, "t": 28, "b": 42},
        hovermode=False,
        dragmode="pan",
        uirevision="stm32-waveform",
    )
    return figure


def client_figure(figure: go.Figure) -> dict:
    """Layout for the browser. Sample arrays are attached separately so they are sent once."""
    spec = figure.to_plotly_json()
    layout = spec.get("layout", {})
    layout.pop("template", None)
    for trace in spec.get("data", []):
        trace.pop("x", None)
        trace.pop("y", None)
        for key in ("customdata", "ids", "text"):
            trace.pop(key, None)
    return spec


def _style_x(figure: go.Figure, dtick: float, x0: float, x1: float) -> None:
    figure.update_xaxes(
        range=[x0, x1],
        dtick=dtick,
        tick0=0,
        tickformat=tick_format(dtick),
        title_text="Time (ms)",
        showticklabels=True,
        showgrid=True,
        gridcolor=GRID,
        zeroline=False,
        color=TICK,
        tickfont={"color": TICK, "size": 12},
        title_font={"color": TICK, "size": 13},
        minor={"dtick": dtick / 5.0, "gridcolor": MINOR_GRID, "showgrid": True},
        ticks="outside",
        tickcolor=TICK,
    )


def _window_values(elapsed_ms: np.ndarray, signals: list[tuple[str, np.ndarray]], x0: float, x1: float) -> list[float]:
    """Recorded Y values inside the opening time window. Nothing is interpolated."""
    mask = (elapsed_ms >= x0) & (elapsed_ms <= x1)
    pieces: list[np.ndarray] = []
    for _name, values in signals:
        piece = np.asarray(values, dtype=float)[mask]
        pieces.append(piece[np.isfinite(piece)])
    if not pieces:
        return []
    combined = np.concatenate(pieces) if pieces else np.array([])
    if combined.size == 0:
        return []
    return [float(value) for value in combined.tolist()]


def _series(values: np.ndarray) -> list[float | None]:
    output: list[float | None] = []
    for value in values.tolist():
        number = float(value)
        output.append(number if math.isfinite(number) else None)
    return output
