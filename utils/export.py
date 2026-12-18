"""CSV export of the original cells plus elapsed milliseconds. No resampled rows."""

from __future__ import annotations

import csv
from io import StringIO

from core.format_numbers import format_export_number


def acquisition_csv(acquisition) -> bytes:
    buffer = StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        ["original_index", "elapsed_ms", acquisition.time_name, *[signal.name for signal in acquisition.signals]]
    )
    for index in range(len(acquisition.elapsed_ms)):
        writer.writerow(
            [
                int(acquisition.original_index[index]),
                format_export_number(float(acquisition.elapsed_ms[index])),
                acquisition.cell_time[index],
                *[signal.cells[index] for signal in acquisition.signals],
            ]
        )
    return buffer.getvalue().encode("utf-8")
