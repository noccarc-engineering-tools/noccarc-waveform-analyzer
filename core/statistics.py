"""Sampling statistics from original elapsed timestamps only."""

from __future__ import annotations

import math

import numpy as np


def sampling_statistics(elapsed_ms: np.ndarray) -> dict[str, float | int | None]:
    count = int(elapsed_ms.shape[0])
    if count == 0:
        return {
            "sample_count": 0,
            "duration_ms": None,
            "min_interval_ms": None,
            "max_interval_ms": None,
            "average_interval_ms": None,
            "jitter_ms": None,
        }
    duration = float(elapsed_ms[-1] - elapsed_ms[0])
    if count < 2:
        return {
            "sample_count": count,
            "duration_ms": duration,
            "min_interval_ms": None,
            "max_interval_ms": None,
            "average_interval_ms": None,
            "jitter_ms": None,
        }
    intervals = np.diff(elapsed_ms.astype(np.float64))
    return {
        "sample_count": count,
        "duration_ms": duration,
        "min_interval_ms": float(np.min(intervals)),
        "max_interval_ms": float(np.max(intervals)),
        "average_interval_ms": float(np.mean(intervals)),
        "jitter_ms": float(np.std(intervals)),
    }


def median_positive_step(values: list[float]) -> float | None:
    steps = [values[index + 1] - values[index] for index in range(len(values) - 1)]
    positive = [step for step in steps if step > 0 and math.isfinite(step)]
    if not positive:
        return None
    positive.sort()
    mid = len(positive) // 2
    if len(positive) % 2:
        return positive[mid]
    return (positive[mid - 1] + positive[mid]) / 2
