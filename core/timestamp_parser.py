"""Convert recorded timestamps into elapsed milliseconds without rounding to whole milliseconds."""

from __future__ import annotations

import re
import statistics
from decimal import Decimal, InvalidOperation

SCALE_TO_MS = {
    "s": Decimal(1000),
    "ms": Decimal(1),
    "us": Decimal("0.001"),
}

_BLANK = {"", "nan", "na", "none", "null", "-", "—"}


def parse_decimal(text: object) -> Decimal | None:
    """Parse one CSV cell. Blank cells stay empty. No interpolation."""
    if text is None:
        return None
    raw = str(text).strip()
    if raw.lower() in _BLANK:
        return None
    token = raw.replace("\u00a0", "").replace(" ", "")
    if "," in token and "." in token:
        token = token.replace(",", "")
    elif token.count(",") == 1 and "." not in token:
        token = token.replace(",", ".")
    try:
        return Decimal(token)
    except InvalidOperation:
        return None


def _name_unit(column_name: str) -> str | None:
    name = column_name.lower().replace("μ", "u").replace("µ", "u")
    if re.search(r"(?:microsecond|\bu\s*s\b|\[us\]|\(us\)|_us\b)", name):
        return "us"
    if re.search(r"(?:millisecond|\bms\b|\[ms\]|\(ms\)|_ms\b)", name):
        return "ms"
    if re.search(r"(?:second|\bsec\b|\bs\b|\[s\]|\(s\)|_s\b)", name):
        return "s"
    return None


def detect_unit(column_name: str, samples: list[Decimal]) -> tuple[str, str]:
    """Return (unit, source). Source is 'column name' or 'sample spacing'."""
    named = _name_unit(column_name)
    if named:
        return named, "column name"

    deltas: list[Decimal] = []
    previous: Decimal | None = None
    for value in samples:
        if previous is not None and value > previous:
            deltas.append(value - previous)
            if len(deltas) >= 400:
                break
        previous = value
    if not deltas:
        return "ms", "sample spacing"
    median_step = statistics.median(deltas)
    if median_step < Decimal("0.02"):
        return "s", "sample spacing"
    if median_step > Decimal(200):
        return "us", "sample spacing"
    return "ms", "sample spacing"


def count_elapsed_ms(values: list[Decimal | None]) -> tuple[list[float | None], int, int | None]:
    """Elapsed milliseconds from a 1 ms task counter.

    Rows stay in file order. Each count is 1 ms. A step backward is a wrap and
    the axis continues. Counts that were not recorded are not inserted.
    """
    present = [value for value in values if value is not None]
    modulus = _count_modulus(present)
    elapsed: list[float | None] = []
    previous: Decimal | None = None
    total = Decimal(0)
    wraps = 0
    for value in values:
        if value is None:
            elapsed.append(None)
            continue
        if previous is None:
            previous = value
            elapsed.append(0.0)
            continue
        delta = value - previous
        if modulus is not None and delta < 0:
            delta += modulus
            wraps += 1
        total += delta
        elapsed.append(float(total))
        previous = value
    return elapsed, wraps, int(modulus) if modulus is not None else None


def _count_modulus(samples: list[Decimal]) -> Decimal | None:
    """Period of a wrapping counter, such as 10000 for a 0..9999 task count."""
    if len(samples) < 2:
        return None
    diffs = [samples[index] - samples[index - 1] for index in range(1, len(samples))]
    negative = [diff for diff in diffs if diff < 0]
    if not negative:
        return None
    positive = [diff for diff in diffs if diff > 0]
    typical = statistics.median(positive) if positive else Decimal(1)
    maximum = max(samples)
    candidates = [maximum, maximum + 1]
    power = Decimal(10)
    limit = maximum * 10 if maximum > 0 else Decimal(10)
    while power <= limit:
        candidates.append(power)
        power *= 10
    scored: list[tuple[Decimal, Decimal]] = []
    for modulus in dict.fromkeys(candidates):
        if modulus <= 0:
            continue
        corrected: list[Decimal] = []
        valid = True
        for diff in negative:
            step = diff + modulus
            if step <= 0:
                valid = False
                break
            corrected.append(step)
        if not valid:
            continue
        scored.append((modulus, abs(statistics.median(corrected) - typical)))
    if not scored:
        return None
    best_score = min(score for _, score in scored)
    allowance = best_score + max(typical, Decimal(1))
    close = [item for item in scored if item[1] <= allowance]
    powers = [item for item in close if _is_power_of_ten(item[0])]
    pool = powers or close
    pool.sort(key=lambda item: (item[1], item[0]))
    return pool[0][0]


def _is_power_of_ten(value: Decimal) -> bool:
    if value < 10:
        return False
    logarithm = value.log10()
    return logarithm == logarithm.to_integral_value()


def to_elapsed_ms(values: list[Decimal | None], unit: str) -> list[float | None]:
    """Elapsed milliseconds from the earliest valid timestamp. Floats keep fractional milliseconds."""
    if unit not in SCALE_TO_MS:
        raise ValueError(f"Unknown timestamp unit '{unit}'. Use seconds, milliseconds, or microseconds.")
    scale = SCALE_TO_MS[unit]
    scaled = [None if value is None else value * scale for value in values]
    finite = [value for value in scaled if value is not None]
    if not finite:
        raise ValueError("No numeric timestamps were found in the selected time column.")
    origin = min(finite)
    elapsed: list[float | None] = []
    for value in scaled:
        elapsed.append(None if value is None else float(value - origin))
    return elapsed
