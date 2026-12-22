"""Load an STM32 Studio CSV and map it onto elapsed milliseconds.

Flow and PWM cells are parsed and stored. They are not filtered, resampled, or interpolated.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from io import StringIO

import numpy as np
import pandas as pd

from core.data_validator import collect_warnings, require_signal_columns
from core.timestamp_parser import count_elapsed_ms, detect_unit, parse_decimal, to_elapsed_ms


@dataclass
class RawTable:
    frame: pd.DataFrame
    filename: str
    sheet: str = ""


@dataclass
class Signal:
    """One Y-axis series. `name` is the column header from the file, unchanged."""

    name: str
    values: np.ndarray
    cells: list[str]


@dataclass
class Acquisition:
    filename: str
    time_name: str
    time_unit: str
    unit_source: str
    original_index: np.ndarray
    original_time: np.ndarray
    elapsed_ms: np.ndarray
    cell_time: list[str]
    signals: list[Signal]
    warnings: list[str]
    frame: pd.DataFrame
    x_title: str = "Time (ms)"
    x_unit: str = "ms"


def list_sheets(data: bytes, filename: str) -> list[str]:
    if not _is_excel(filename):
        return []
    book = _excel_book(data)
    return list(book.sheet_names)


def load_table(data: bytes, filename: str, sheet: str | None = None) -> RawTable:
    if _is_excel(filename):
        return _load_excel(data, filename, sheet)
    text = _decode(data)
    studio = _studio_log_text(text)
    if studio is not None:
        blob, separator = studio, "\t"
    else:
        blob, separator = _prepare_text(text)
    reader = csv.reader(StringIO(blob), delimiter=separator)
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        raise ValueError("The CSV file is empty.")

    header_cells = [cell.strip() for cell in rows[0]]
    has_header = any(any(character.isalpha() for character in cell) for cell in header_cells)
    if has_header:
        headers = _unique_headers(header_cells)
        body = rows[1:]
    else:
        width = max(len(row) for row in rows)
        headers = [f"column_{index + 1}" for index in range(width)]
        body = rows

    if not body:
        raise ValueError("The CSV file has a header but no sample rows.")

    width = len(headers)
    normalized = [_pad(row, width) for row in body]
    frame = pd.DataFrame(normalized, columns=headers)
    frame = frame.loc[:, [column for column in frame.columns if _column_has_value(frame[column])]]
    if frame.shape[1] < 1:
        raise ValueError("The file has no columns with values.")
    return RawTable(frame=frame, filename=filename)


def detect_counter_column(columns: list[str]) -> str | None:
    """A 1 ms task counter, such as hfot_task_var.task_1msec_cnt."""
    for column in columns:
        name = column.lower().replace("_", "")
        if "1msec" in name or "1ms" in name or "msecnt" in name:
            return column
    return None


def detect_mapping(columns: list[str]) -> dict[str, str | list[str] | bool]:
    """Time on X when the file has a time column. Every other column is available for Y.

    `has_time` is False when no column name looks like time; the caller then offers
    sample number on X instead of blocking the file.
    """
    time_col = None
    for column in columns:
        if _column_kind(column) == "time" and time_col is None:
            time_col = column
    has_time = time_col is not None
    if time_col is None and columns:
        time_col = columns[0]
    signals = [column for column in columns if column != time_col]
    return {"time": time_col or "", "signals": signals, "has_time": has_time}


def build_acquisition(
    table: RawTable,
    time_col: str,
    signal_columns: list[str],
    unit_override: str | None = None,
    *,
    time_mode: str = "time",
) -> Acquisition:
    """Map the rows onto X. time_mode is one of:

    time    elapsed ms from a time column (unit detected or selected)
    count   elapsed ms from a 1 ms task counter
    sample  row number, 0 upwards; no time column needed
    column  any column's values on X, unchanged
    """
    if time_mode == "sample":
        time_col = ""
    require_signal_columns(time_col, signal_columns)
    needed = (*signal_columns,) if time_mode == "sample" else (time_col, *signal_columns)
    missing = [name for name in needed if name not in table.frame.columns]
    if missing:
        raise ValueError("Column not found: " + ", ".join(missing) + ".")

    signal_text = {name: table.frame[name].tolist() for name in signal_columns}
    if time_mode == "sample":
        time_col = "sample_number"
        time_text = [str(index) for index in range(len(table.frame))]
    else:
        time_text = table.frame[time_col].tolist()
    time_decimals = [parse_decimal(cell) for cell in time_text]
    wraps = 0
    modulus: int | None = None
    x_title = "Time (ms)"
    x_unit = "ms"
    if time_mode in ("sample", "column"):
        unit = ""
        unit_source = "sample number" if time_mode == "sample" else "column values"
        elapsed_all = [None if value is None else float(value) for value in time_decimals]
        x_title = "Sample number" if time_mode == "sample" else time_col
        x_unit = ""
    elif time_mode == "count":
        elapsed_all, wraps, modulus = count_elapsed_ms(time_decimals)
        unit = "ms"
        unit_source = "1 ms task count"
    elif time_mode == "time":
        if unit_override:
            unit = unit_override
            unit_source = "selected"
        else:
            present = [value for value in time_decimals if value is not None]
            unit, unit_source = detect_unit(time_col, present)
        elapsed_all = to_elapsed_ms(time_decimals, unit)
    else:
        raise ValueError("X reference must be Time, 1 ms task count, Sample number or Other column.")
    kept_index: list[int] = []
    dropped = 0
    for index, moment in enumerate(elapsed_all):
        if moment is None:
            dropped += 1
            continue
        kept_index.append(index)
    if not kept_index:
        raise ValueError(f"No numeric values were found in the X column {time_col}.")

    order = sorted(kept_index, key=lambda index: (elapsed_all[index], index))
    reordered = order != kept_index

    original_index = np.asarray(order, dtype=np.int64)
    elapsed = np.asarray([elapsed_all[index] for index in order], dtype=np.float64)
    original_time = np.asarray(
        [float(time_decimals[index]) for index in order],
        dtype=np.float64,
    )
    cell_time = [time_text[index].strip() for index in order]
    signals: list[Signal] = []
    for name in signal_columns:
        cells = [signal_text[name][index].strip() for index in order]
        values = np.asarray([_float_or_nan(parse_decimal(cell)) for cell in cells], dtype=np.float64)
        signals.append(Signal(name=name, values=values, cells=cells))

    duplicate_timestamps = int(np.sum(np.diff(elapsed) == 0)) if len(elapsed) > 1 else 0
    blank_signals = 0
    for index in range(len(elapsed)):
        if any(not np.isfinite(signal.values[index]) for signal in signals):
            blank_signals += 1
    warnings = collect_warnings(
        dropped_timestamps=dropped,
        reordered=reordered,
        duplicate_timestamps=duplicate_timestamps,
        blank_signals=blank_signals,
        sample_count=len(elapsed),
    )
    if time_mode == "column":
        # Repeated X values are normal when a parameter is on X, so that warning is dropped.
        warnings = [
            f"Samples are drawn in order of {time_col}, not in capture order. Values were not changed."
            if "reordered" in text
            else text
            for text in warnings
            if "duplicated" not in text
        ]
    if time_mode == "count" and wraps and modulus:
        warnings.append(
            f"The 1 ms task count wrapped {wraps} time(s) at {modulus}. "
            "The time axis continues through each wrap. Jumps are left empty and no samples are added."
        )

    frame_columns: dict[str, object] = {
        "original_index": original_index,
        "elapsed_ms": elapsed,
        time_col: original_time,
    }
    for signal in signals:
        frame_columns[signal.name] = signal.values
    return Acquisition(
        filename=table.filename,
        time_name=time_col,
        time_unit=unit,
        unit_source=unit_source,
        original_index=original_index,
        original_time=original_time,
        elapsed_ms=elapsed,
        cell_time=cell_time,
        signals=signals,
        warnings=warnings,
        frame=pd.DataFrame(frame_columns),
        x_title=x_title,
        x_unit=x_unit,
    )


def _is_excel(filename: str) -> bool:
    return filename.lower().endswith((".xlsx", ".xlsm", ".xls"))


def _excel_book(data: bytes):
    from io import BytesIO

    try:
        return pd.ExcelFile(BytesIO(data), engine="openpyxl")
    except Exception as error:
        raise ValueError(
            "Could not read this Excel file. Save it as .xlsx and upload it again."
        ) from error


def _load_excel(data: bytes, filename: str, sheet: str | None) -> RawTable:
    book = _excel_book(data)
    chosen = sheet or book.sheet_names[0]
    if chosen not in book.sheet_names:
        raise ValueError(f"Sheet not found: {chosen}")
    grid = pd.read_excel(book, sheet_name=chosen, header=None, dtype=object)
    if grid.empty:
        raise ValueError("The Excel sheet is empty.")
    headers = _unique_headers([_cell_text(value) for value in grid.iloc[0].tolist()])
    body = []
    for row in grid.iloc[1:].itertuples(index=False, name=None):
        body.append([_cell_text(value) for value in row])
    if not body:
        raise ValueError("The Excel sheet has a header but no sample rows.")
    width = len(headers)
    frame = pd.DataFrame([_pad(row, width) for row in body], columns=headers)
    frame = frame.loc[:, [column for column in frame.columns if _column_has_value(frame[column])]]
    if frame.shape[1] < 1:
        raise ValueError("The Excel sheet has no columns with values.")
    return RawTable(frame=frame, filename=filename, sheet=chosen)


def _cell_text(value: object) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return ""
    text = str(value).strip()
    return "" if text.lower() == "nan" else text


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="replace")


_STUDIO_PREFIX = "D:"


def _studio_log_text(text: str) -> str | None:
    """Turn an STMStudio "Syntax version" log into a tab-separated table.

    Layout: a free-text preamble, then rows starting with "D:". The first D: row holds
    variable names (time cell blank), the second holds "time(ms)" and the variable
    addresses, and the rest are samples. Returns None when the text is not such a log.
    """
    lines = text.lstrip("\ufeff").splitlines()
    head = [line.strip().lower() for line in lines[:20]]
    if not any(line.startswith("syntax version") for line in head):
        return None
    rows = [line.split("\t")[1:] for line in lines if line.startswith(_STUDIO_PREFIX)]
    if len(rows) < 3:
        return None
    names, units = rows[0], rows[1]
    width = max(len(names), len(units))
    header = []
    for index in range(width):
        name = names[index].strip() if index < len(names) else ""
        unit = units[index].strip() if index < len(units) else ""
        header.append(name or unit or f"column_{index + 1}")
    body = ["\t".join(row) for row in rows[2:]]
    return "\t".join(header) + "\n" + "\n".join(body)


def _prepare_text(text: str) -> tuple[str, str]:
    if text.startswith("\ufeff"):
        text = text[1:]
    kept: list[str] = []
    separator: str | None = None
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("//"):
            continue
        if stripped.lower().startswith("sep=") and len(stripped) <= 6:
            separator = stripped.split("=", 1)[1]
            continue
        kept.append(line)
    if not kept:
        raise ValueError("The CSV file is empty.")
    blob = "\n".join(kept)
    if separator is None:
        separator = _sniff_separator(blob)
    return blob, separator


def _sniff_separator(blob: str) -> str:
    sample = blob[:8192]
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        counts = {delimiter: sample.count(delimiter) for delimiter in ",;\t"}
        best = max(counts, key=counts.get)
        return best if counts[best] else ","


def _unique_headers(headers: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    unique: list[str] = []
    for index, header in enumerate(headers):
        name = header.strip() or f"column_{index + 1}"
        count = seen.get(name, 0)
        seen[name] = count + 1
        unique.append(name if count == 0 else f"{name}_{count + 1}")
    return unique


def _pad(row: list[str], width: int) -> list[str]:
    cells = [cell.strip() for cell in row[:width]]
    if len(cells) < width:
        cells.extend([""] * (width - len(cells)))
    return cells


def _column_has_value(series: pd.Series) -> bool:
    return any(str(value).strip() for value in series.tolist())


def _column_kind(column: str) -> str | None:
    name = column.lower().replace("_", " ")
    if any(token in name for token in ("time", "timestamp", "elapsed")):
        return "time"
    if "pwm" in name or "duty" in name:
        return "pwm"
    if any(token in name for token in ("flow", "l/min", "lpm", "slm")):
        return "flow"
    if "command" in name:
        return "pwm"
    return None


def _float_or_nan(value) -> float:
    if value is None:
        return float("nan")
    return float(value)
