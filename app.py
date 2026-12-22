"""Local STM32 Studio CSV waveform analyzer."""

from __future__ import annotations

import streamlit as st

from desktop_launcher import write_build_stamp

write_build_stamp()

from core.csv_loader import build_acquisition, detect_counter_column, detect_mapping, list_sheets, load_table
from core.demo_data import demo_csv_text
from core.format_numbers import format_ms
from core.statistics import sampling_statistics
from utils.export import acquisition_csv
from utils.shared_folder import list_capture_files, read_capture_folder, write_capture_folder
from utils.snapshot_server import choose_folder, snapshot_url
from visualization.page import plotly_js_text, render_analyzer

UNIT_OPTIONS = {
    "Auto": None,
    "Milliseconds": "ms",
    "Seconds": "s",
    "Microseconds": "us",
}
UNIT_LABEL = {"ms": "milliseconds", "s": "seconds", "us": "microseconds"}


st.set_page_config(page_title="Noccarc Waveform Analyzer", layout="wide")
st.markdown(
    """
    <style>
    [data-testid="stDecoration"],
    [data-testid="stMainMenu"],
    [data-testid="stHeaderLogoContainer"] { display: none !important; }
    header[data-testid="stHeader"],
    [data-testid="stToolbar"] {
      background: transparent !important;
      height: 0 !important;
      min-height: 0 !important;
      overflow: visible !important;
    }
    [data-testid="stExpandSidebarButton"] {
      position: fixed !important;
      top: 8px !important;
      left: 8px !important;
      z-index: 100000 !important;
      display: flex !important;
      visibility: visible !important;
      width: 28px !important;
      height: 28px !important;
      background: #18222e !important;
      border: 1px solid #2a3848 !important;
      border-radius: 4px !important;
    }
    html, body, .stApp,
    [data-testid="stAppViewContainer"],
    [data-testid="stMain"] {
      height: 100vh !important;
      max-height: 100vh !important;
      margin-top: 0 !important;
      padding-top: 0 !important;
      overflow: hidden !important;
    }
    [data-testid="stMainBlockContainer"],
    .block-container {
      height: 100% !important;
      padding: 0 !important;
      max-width: 100% !important;
      overflow: hidden !important;
    }
    [data-testid="stSidebar"] {
      height: 100vh;
      overflow: auto;
      border-right: 1px solid #2a3848;
    }
    [data-testid="stSidebar"] > div:first-child { padding-top: 0.8rem; }
    iframe {
      border: 0;
      display: block;
      height: calc(100vh - 2px) !important;
      max-height: calc(100vh - 2px) !important;
      min-height: 0 !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

if "force_demo" not in st.session_state:
    st.session_state["force_demo"] = True
if "seen_upload" not in st.session_state:
    st.session_state["seen_upload"] = None


def _remember_file(data: bytes, name: str, token: str) -> None:
    st.session_state["seen_capture"] = token
    st.session_state["upload_bytes"] = data
    st.session_state["upload_name"] = name
    st.session_state["force_demo"] = False


def _load_source():
    folder = read_capture_folder()
    st.sidebar.caption("Capture folder, shared with Studio")
    st.sidebar.text(folder or "Not set")
    if st.sidebar.button("Choose capture folder", use_container_width=True):
        chosen = choose_folder(folder)
        if chosen:
            write_capture_folder(chosen)
            st.rerun()
    captures = list_capture_files(folder)
    if captures:
        labels = [item.relative for item in captures]
        pick = st.sidebar.selectbox("CSV in this folder", ["—"] + labels, key="capture_pick")
        if pick != "—":
            item = next(entry for entry in captures if entry.relative == pick)
            token = f"{item.path}:{item.mtime_ns}:{item.size}"
            if token != st.session_state.get("seen_capture"):
                _remember_file(item.path.read_bytes(), item.path.name, token)
    uploaded = st.sidebar.file_uploader(
        "CSV or Excel",
        type=["csv", "txt", "xlsx", "xlsm"],
        help="Time goes on X in milliseconds when the file has it; otherwise pick Sample number or any column for X. "
        "Every selected column is drawn on the same graph. The scale opens on the captured values.",
    )
    if uploaded is not None:
        token = f"{uploaded.name}:{uploaded.size}"
        if token != st.session_state["seen_upload"]:
            st.session_state["seen_upload"] = token
            st.session_state["upload_bytes"] = uploaded.getvalue()
            st.session_state["upload_name"] = uploaded.name
            st.session_state["force_demo"] = False
    if st.sidebar.button("Load demo waveform", use_container_width=True):
        st.session_state["force_demo"] = True
    saved_name = st.session_state.get("upload_name")
    if st.session_state["force_demo"] and saved_name:
        if st.sidebar.button(f"Open {saved_name}", use_container_width=True):
            st.session_state["force_demo"] = False
            st.rerun()
    if not st.session_state["force_demo"] and st.session_state.get("upload_bytes"):
        return st.session_state["upload_bytes"], st.session_state["upload_name"], True
    payload = demo_csv_text().encode("utf-8")
    return payload, "demo_fractional_ms.csv", False


st.sidebar.header("Acquisition")
raw_bytes, filename, from_upload = _load_source()
st.sidebar.caption("Close this panel from its header. The arrow at the top left opens the file upload again.")
if not from_upload:
    st.sidebar.caption("Demo waveform is loaded. Upload a CSV or Excel file to replace it.")
else:
    st.sidebar.caption(f"Showing {filename}. Loading the demo keeps this file, and Open {filename} brings it back.")

try:
    sheets = list_sheets(raw_bytes, filename)
except ValueError as error:
    st.sidebar.error(str(error))
    st.stop()

sheet = None
if len(sheets) > 1:
    sheet = st.sidebar.selectbox("Sheet", sheets)
elif sheets:
    sheet = sheets[0]

try:
    table = load_table(raw_bytes, filename, sheet)
except ValueError as error:
    st.sidebar.error(str(error))
    st.stop()

columns = list(table.frame.columns)
detected = detect_mapping(columns)
counter_name = detect_counter_column(columns)
file_key = f"{filename}|{sheet or ''}"
if st.session_state.get("ref_source") != file_key:
    st.session_state["ref_source"] = file_key
    if counter_name:
        st.session_state["time_reference"] = "1 ms task count"
    elif detected["has_time"]:
        st.session_state["time_reference"] = "Time"
    else:
        st.session_state["time_reference"] = "Sample number"
time_reference = st.sidebar.radio(
    "X axis",
    ["Time", "1 ms task count", "Sample number", "Other column"],
    key="time_reference",
    help="Time and 1 ms task count put elapsed ms on X. Sample number needs no time column. "
    "Other column puts any parameter on X, using its values as recorded.",
)
if time_reference == "Sample number":
    time_col = ""
    unit_override = None
    time_mode = "sample"
    st.sidebar.caption("X is the row number in the file, from 0. No time column is needed.")
elif time_reference == "Other column":
    time_col = st.sidebar.selectbox("X column", columns, key="x_other_column")
    unit_override = None
    time_mode = "column"
    st.sidebar.caption("X uses this column's values as recorded. No unit conversion is applied.")
elif time_reference == "1 ms task count":
    if st.session_state.get("count_source") != file_key:
        st.session_state["count_source"] = file_key
        st.session_state["count_column"] = counter_name if counter_name in columns else columns[0]
    time_col = st.sidebar.selectbox("1 ms task column", columns, key="count_column")
    unit_override = None
    time_mode = "count"
    st.sidebar.caption(
        "Each count is 1 ms. A wrap, such as 9999 back to 0, continues the time axis. Jumps stay empty."
    )
else:
    time_index = columns.index(detected["time"]) if detected["time"] in columns else 0
    time_col = st.sidebar.selectbox("Time column (X)", columns, index=time_index)
    unit_label = st.sidebar.selectbox("Timestamp unit", list(UNIT_OPTIONS))
    unit_override = UNIT_OPTIONS[unit_label]
    time_mode = "time"
others = [column for column in columns if column != time_col]
source_key = f"{filename}|{sheet or ''}|{time_mode}|{time_col}"
if st.session_state.get("y_source") != source_key:
    st.session_state["y_source"] = source_key
    st.session_state["y_columns"] = others[:8]
chosen = st.sidebar.multiselect(
    "Y columns",
    others,
    key="y_columns",
    help="Select one or more columns. They are drawn together on one graph, using the exact names from the file.",
)
signal_columns = [name for name in others if name in chosen]

if not signal_columns:
    st.info("Choose at least one Y column.")
    st.stop()

try:
    acquisition = build_acquisition(
        table,
        time_col,
        signal_columns,
        unit_override,
        time_mode=time_mode,
    )
except ValueError as error:
    st.sidebar.error(str(error))
    st.stop()

stats = sampling_statistics(acquisition.elapsed_ms)
if acquisition.unit_source == "1 ms task count":
    st.sidebar.caption("X is elapsed milliseconds from the 1 ms task count, including its jumps.")
elif acquisition.x_unit == "ms":
    st.sidebar.caption(
        f"Time axis is elapsed milliseconds. Source unit: {UNIT_LABEL[acquisition.time_unit]} ({acquisition.unit_source})."
    )
for warning in acquisition.warnings:
    st.sidebar.warning(warning)

if acquisition.x_unit == "ms":
    stat_rows = [
        ("Samples", str(stats["sample_count"])),
        ("Duration", format_ms(stats["duration_ms"])),
        ("Minimum Δt", format_ms(stats["min_interval_ms"])),
        ("Maximum Δt", format_ms(stats["max_interval_ms"])),
        ("Average Δt", format_ms(stats["average_interval_ms"])),
        ("Jitter (std dev)", format_ms(stats["jitter_ms"])),
    ]
else:
    stat_rows = [("Samples", str(stats["sample_count"])), ("X axis", acquisition.x_title)]
st.sidebar.table({"Parameter": [row[0] for row in stat_rows], "Value": [row[1] for row in stat_rows]})
st.sidebar.download_button(
    "Download elapsed CSV",
    data=acquisition_csv(acquisition),
    file_name="waveform_elapsed.csv",
    mime="text/csv",
    use_container_width=True,
)
st.sidebar.download_button(
    "Download original file",
    data=raw_bytes,
    file_name=filename,
    mime="text/csv",
    use_container_width=True,
)

st.sidebar.caption("Preview of recorded samples")
st.sidebar.dataframe(acquisition.frame.head(8), hide_index=True, width="stretch")

try:
    try:
        saver = snapshot_url()
    except OSError:
        saver = ""
    page = render_analyzer(
        acquisition,
        embedded=True,
        plotly_js=plotly_js_text(),
        snapshot_url=saver,
        shared_folder=read_capture_folder(),
    )
except FileNotFoundError as error:
    st.error(str(error))
    st.stop()

st.iframe(page, width="stretch", height="stretch")
