"""Authored demo log. The analyzer plots these cells; it does not regenerate the waveform."""

from __future__ import annotations

from decimal import Decimal

from core.csv_loader import Acquisition, build_acquisition, load_table


def demo_csv_text() -> str:
    times = _demo_times()
    lines = ["Time (ms),BlowerFlow,PWM_Command"]
    for moment in times:
        lines.append(f"{moment:.3f},{_flow_cell(moment)},{_pwm_cell(moment)}")
    return "\n".join(lines) + "\n"


def load_demo() -> Acquisition:
    payload = demo_csv_text().encode("utf-8")
    table = load_table(payload, "demo_fractional_ms.csv")
    return build_acquisition(table, "Time (ms)", ["BlowerFlow", "PWM_Command"])


def _demo_times() -> list[Decimal]:
    moments: list[Decimal] = []
    moment = Decimal("0")
    while moment <= Decimal("20"):
        if moment != Decimal("10"):
            moments.append(moment)
        moment += Decimal("0.25")
    extra = Decimal("2.375")
    if extra not in moments:
        moments.append(extra)
    moments.sort()
    return moments


def _pwm_cell(moment: Decimal) -> str:
    if moment < Decimal("5"):
        return "30"
    if moment < Decimal("12"):
        return "45"
    if moment < Decimal("16"):
        return "60"
    return "40"


def _flow_cell(moment: Decimal) -> str:
    if moment == Decimal("2.375"):
        return "9.25"
    if moment == Decimal("2.5"):
        return "10"
    if moment == Decimal("5.75"):
        return "16"
    if moment < Decimal("5"):
        return "8"
    if moment < Decimal("12"):
        return "14"
    if moment < Decimal("16"):
        return "18"
    return "15"
