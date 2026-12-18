"""Display helpers. Formatting never feeds back into the stored samples."""

from __future__ import annotations

import math


def format_ms(value: float | None) -> str:
    """At least three fractional digits, more when the value needs them, up to six."""
    if value is None or not math.isfinite(value):
        return "-"
    trimmed = f"{value:.6f}".rstrip("0").rstrip(".")
    if "." not in trimmed:
        body = f"{value:.3f}"
    else:
        decimals = len(trimmed.split(".", 1)[1])
        body = trimmed if decimals >= 3 else f"{value:.3f}"
    return f"{body} ms"


def format_export_number(value: float) -> str:
    if not math.isfinite(value):
        return ""
    text = format(value, ".12f").rstrip("0").rstrip(".")
    if text in {"", "-0"}:
        return "0"
    return text
