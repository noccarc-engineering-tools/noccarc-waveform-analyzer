"""Cursor math. Reads original samples and never creates or changes signal values."""

from __future__ import annotations

import math

import numpy as np


def delta_t(time_a: float, time_b: float) -> float:
    """Δt = |Time B - Time A|."""
    return abs(time_b - time_a)


def nearest_index(times: np.ndarray, moment: float) -> int:
    """Index of the nearest original timestamp. Ties keep the earlier sample."""
    count = int(times.shape[0])
    if count == 0 or not math.isfinite(moment):
        return -1
    idx = int(np.searchsorted(times, moment, side="left"))
    if idx <= 0:
        return 0
    if idx >= count:
        return count - 1
    previous = idx - 1
    if abs(float(times[previous]) - moment) <= abs(float(times[idx]) - moment):
        return previous
    return idx


def delta_signal(values: np.ndarray, index_a: int, index_b: int) -> float | None:
    """Sample B minus sample A. Blank or non-finite samples do not invent a value."""
    count = int(values.shape[0])
    if index_a < 0 or index_b < 0 or index_a >= count or index_b >= count:
        return None
    left = float(values[index_a])
    right = float(values[index_b])
    if not math.isfinite(left) or not math.isfinite(right):
        return None
    return right - left


def indices_in_window(times: np.ndarray, x0: float, x1: float) -> list[int]:
    """Original samples inside an inclusive time window. No new timestamps are created."""
    lo = min(x0, x1)
    hi = max(x0, x1)
    return [index for index, moment in enumerate(times.tolist()) if lo <= float(moment) <= hi]
