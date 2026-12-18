"""Continuous millisecond axis. The 1 ms step is a grid interval, not a resampling interval."""

from __future__ import annotations

import math


def major_dtick(span_ms: float) -> float:
    """Major tick spacing for a visible time span.

    Spans up to 40 ms keep a 1 ms major grid so a sample at 2.5 ms sits halfway
    between the 2 ms and 3 ms ticks. Tighter zooms use a finer grid. Wider views
    use a readable step so a long capture does not draw thousands of grid lines.
    """
    span = abs(span_ms)
    if span <= 0.3:
        return 0.01
    if span <= 1.2:
        return 0.05
    if span <= 3:
        return 0.1
    if span <= 40:
        return 1.0
    rough = span / 10.0
    if rough <= 0:
        return 1.0
    magnitude = 10 ** math.floor(math.log10(rough))
    residual = rough / magnitude
    if residual <= 1:
        nice = 1
    elif residual <= 2:
        nice = 2
    elif residual <= 5:
        nice = 5
    else:
        nice = 10
    return float(nice * magnitude)


def tick_format(dtick: float) -> str:
    if dtick >= 1:
        return ".0f"
    if dtick >= 0.1:
        return ".1f"
    return ".3f"


def initial_x_range(t_min: float, t_max: float) -> tuple[float, float]:
    """Default view. Short captures fit on a 1 ms grid. Longer ones open on a 20 ms window."""
    if not math.isfinite(t_min) or not math.isfinite(t_max):
        return 0.0, 1.0
    if t_max <= t_min:
        return t_min, t_min + 1.0
    span = t_max - t_min
    if span <= 40:
        return t_min, t_max
    return t_min, t_min + 20.0


def padded_y_range(values: list[float | None]) -> tuple[float, float]:
    """Y window that contains the recorded samples, with a small margin."""
    finite = [value for value in values if value is not None and math.isfinite(value)]
    if not finite:
        return 0.0, 1.0
    lo = min(finite)
    hi = max(finite)
    if lo == hi:
        return lo - 1.0, hi + 1.0
    pad = (hi - lo) * 0.08
    return lo - pad, hi + pad


def nice_y_step(span: float) -> float:
    """Tick step for a Y window, about eight divisions across the visible span."""
    target = abs(span) / 8.0
    if target <= 0:
        return 1.0
    steps = (
        0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5,
        1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000,
    )
    for step in steps:
        if step >= target:
            return float(step)
    magnitude = 10 ** math.floor(math.log10(target))
    return float(magnitude * 10)
