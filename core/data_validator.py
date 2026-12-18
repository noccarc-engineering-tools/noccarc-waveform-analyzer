"""Checks that report data problems without changing samples."""

from __future__ import annotations


def require_signal_columns(time_col: str, signal_columns: list[str]) -> None:
    if not signal_columns:
        raise ValueError("Choose at least one column for the Y axis. Time stays on X.")
    if time_col in signal_columns:
        raise ValueError("The time column stays on X. Choose other columns for Y.")
    if len(signal_columns) != len(set(signal_columns)):
        raise ValueError("Each Y-axis column can be selected once.")


def collect_warnings(
    *,
    dropped_timestamps: int,
    reordered: bool,
    duplicate_timestamps: int,
    blank_signals: int,
    sample_count: int,
) -> list[str]:
    warnings: list[str] = []
    if dropped_timestamps:
        warnings.append(
            f"Dropped {dropped_timestamps} row(s) with a blank or invalid timestamp."
        )
    if reordered:
        warnings.append(
            "Timestamps were not in order. Samples were reordered by time. Values were not changed."
        )
    if duplicate_timestamps:
        warnings.append(
            f"{duplicate_timestamps} timestamp(s) are duplicated. Each row is kept as its own sample."
        )
    if blank_signals:
        warnings.append(
            f"{blank_signals} sample(s) have a blank signal cell. Those values are left empty and are not interpolated."
        )
    if sample_count == 1:
        warnings.append("Only one sample was found. The time axis is padded so the point can be seen.")
    if sample_count == 0:
        raise ValueError("The selected columns did not produce any samples.")
    return warnings
