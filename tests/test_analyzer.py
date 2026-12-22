"""Data-integrity and measurement tests for the waveform analyzer."""

from __future__ import annotations

import math
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np

from core.csv_loader import build_acquisition, detect_counter_column, detect_mapping, load_table
from core.timestamp_parser import count_elapsed_ms
from core.demo_data import load_demo
from core.format_numbers import format_ms
from core.measurements import delta_signal, delta_t, indices_in_window, nearest_index
from core.statistics import sampling_statistics
from utils.export import acquisition_csv
from utils.snapshot_server import save_snapshot
from visualization.axis_configuration import initial_x_range, major_dtick, padded_y_range
from visualization.page import render_page
from visualization.waveform_plot import build_figure, client_figure

SAMPLES = ROOT / "samples"


class MeasurementTests(unittest.TestCase):
    def test_delta_time_is_absolute_and_keeps_fractional_milliseconds(self):
        self.assertEqual(delta_t(2.5, 5.75), 3.25)
        self.assertEqual(delta_t(5.75, 2.5), 3.25)
        self.assertEqual(format_ms(delta_t(2.5, 5.75)), "3.250 ms")
        self.assertEqual(format_ms(2.5), "2.500 ms")
        self.assertEqual(format_ms(5.75), "5.750 ms")
        self.assertEqual(format_ms(2.375), "2.375 ms")

    def test_nearest_sample_does_not_interpolate_or_mutate(self):
        times = np.array([0.0, 2.375, 2.5, 5.75])
        flow = np.array([8.0, 9.25, 10.0, 16.0])
        original_times = times.copy()
        original_flow = flow.copy()
        self.assertEqual(nearest_index(times, 2.4), 1)
        self.assertEqual(nearest_index(times, 2.4375), 1)
        self.assertEqual(nearest_index(times, 5.75), 3)
        self.assertEqual(delta_signal(flow, 2, 3), 6.0)
        self.assertIsNone(delta_signal(np.array([1.0, np.nan]), 0, 1))
        self.assertTrue(np.array_equal(times, original_times))
        self.assertTrue(np.array_equal(flow, original_flow))
        self.assertEqual(indices_in_window(times, 2.0, 3.0), [1, 2])

    def test_measurements_do_not_create_samples(self):
        times = np.array([0.0, 2.375, 2.5, 5.75])
        window = indices_in_window(times, 2.4, 2.4)
        self.assertEqual(window, [])
        free_delta = delta_t(2.4, 5.75)
        self.assertEqual(free_delta, 3.35)
        self.assertEqual(len(times), 4)


class TimestampTests(unittest.TestCase):
    def test_seconds_keep_fractional_elapsed_milliseconds(self):
        acquisition = _load(SAMPLES / "seconds_log.csv")
        self.assertEqual(acquisition.time_unit, "s")
        self.assertEqual(acquisition.elapsed_ms.tolist(), [0.0, 2.375, 2.5, 5.75])
        self.assertEqual(_values(acquisition, "Flow").tolist(), [1.0, 9.25, 10.0, 16.0])
        self.assertEqual(_values(acquisition, "PWM").tolist(), [10.0, 30.0, 30.0, 45.0])

    def test_microseconds_convert_without_shifting_samples(self):
        acquisition = _load(SAMPLES / "microseconds_log.csv")
        self.assertEqual(acquisition.time_unit, "us")
        self.assertEqual(acquisition.elapsed_ms.tolist(), [0.0, 2.375, 2.5, 5.75])

    def test_semicolon_and_decimal_comma(self):
        acquisition = _load(SAMPLES / "semicolon_decimal.csv")
        self.assertEqual(acquisition.time_unit, "s")
        self.assertEqual(acquisition.elapsed_ms.tolist(), [0.0, 2.5, 5.75])
        self.assertEqual(_values(acquisition, "Blower Flow").tolist(), [1.5, 2.5, 4.0])

    def test_blank_signal_stays_blank(self):
        acquisition = _load(SAMPLES / "blank_flow.csv")
        self.assertEqual(len(acquisition.elapsed_ms), 3)
        flow = _values(acquisition, "Flow")
        self.assertTrue(math.isnan(float(flow[1])))
        self.assertEqual(float(flow[0]), 1.0)
        self.assertEqual(float(flow[2]), 3.0)
        self.assertTrue(any("not interpolated" in warning for warning in acquisition.warnings))

    def test_unordered_rows_keep_their_values(self):
        acquisition = _load(SAMPLES / "unordered.csv")
        self.assertEqual(acquisition.elapsed_ms.tolist(), [0.0, 2.5, 5.0])
        self.assertEqual(_values(acquisition, "Flow").tolist(), [10.0, 25.0, 50.0])
        self.assertEqual(_values(acquisition, "PWM").tolist(), [1.0, 3.0, 5.0])

    def test_renamed_columns_map_without_fixed_names(self):
        table = load_table((SAMPLES / "renamed_columns.csv").read_bytes(), "renamed_columns.csv")
        mapping = detect_mapping(list(table.frame.columns))
        self.assertEqual(mapping["time"], "t_ms")
        self.assertEqual(mapping["signals"], ["blower_lpm", "duty_cmd"])
        acquisition = build_acquisition(table, mapping["time"], mapping["signals"])
        self.assertEqual(float(acquisition.elapsed_ms[1]), 2.375)
        self.assertEqual(float(_values(acquisition, "blower_lpm")[1]), 9.25)

    def test_stm_studio_txt_log_uses_d_rows(self):
        text = (
            "Syntax version=4\n"
            "Wed Dec 16 14:25:10 2026\n"
            "Starting process (10000000 clocks per sec)\n"
            "\n"
            "LogRawData=false\n"
            "VarHeader=1\n"
            "D:\t\tpid_air_ins.output\thfot_sensor_raw_data.ins_air_flow\n"
            "D:\ttime(ms)\t(0x20014f88,7)\t(0x2000bc58,6)\n"
            "D:\t0.07\t0.000000\t0.000000\n"
            "D:\t1.04\t250.000000\t0.057398\n"
        )
        table = load_table(text.encode("utf-8"), "Step_Stair_Response.txt")
        mapping = detect_mapping(list(table.frame.columns))
        self.assertEqual(mapping["time"], "time(ms)")
        self.assertEqual(
            mapping["signals"], ["pid_air_ins.output", "hfot_sensor_raw_data.ins_air_flow"]
        )
        acquisition = build_acquisition(table, mapping["time"], mapping["signals"])
        self.assertEqual(acquisition.time_unit, "ms")
        self.assertAlmostEqual(float(acquisition.elapsed_ms[1]), 0.97)
        self.assertEqual(float(_values(acquisition, "pid_air_ins.output")[1]), 250.0)

    def test_file_without_time_column_opens_on_sample_number(self):
        table = load_table(b"flow,pwm\n1.5,10\n2.5,20\n3.5,30\n", "no_time.csv")
        mapping = detect_mapping(list(table.frame.columns))
        self.assertFalse(mapping["has_time"])
        acquisition = build_acquisition(table, "", ["flow", "pwm"], time_mode="sample")
        self.assertEqual(acquisition.elapsed_ms.tolist(), [0.0, 1.0, 2.0])
        self.assertEqual(acquisition.x_title, "Sample number")
        self.assertEqual(acquisition.x_unit, "")
        self.assertEqual(_values(acquisition, "flow").tolist(), [1.5, 2.5, 3.5])

    def test_single_column_file_is_not_blocked(self):
        table = load_table(b"flow\n1\n2\n", "one.csv")
        acquisition = build_acquisition(table, "", ["flow"], time_mode="sample")
        self.assertEqual(acquisition.elapsed_ms.tolist(), [0.0, 1.0])

    def test_any_column_can_be_x_without_unit_conversion(self):
        table = load_table(b"time_ms,pwm,flow\n0,30,3\n1,10,1\n2,20,2\n", "xy.csv")
        acquisition = build_acquisition(table, "pwm", ["flow"], time_mode="column")
        self.assertEqual(acquisition.elapsed_ms.tolist(), [10.0, 20.0, 30.0])
        self.assertEqual(_values(acquisition, "flow").tolist(), [1.0, 2.0, 3.0])
        self.assertEqual(acquisition.x_title, "pwm")
        self.assertTrue(any("in order of pwm" in text for text in acquisition.warnings))

    def test_one_millisecond_task_count_continues_through_wraps_and_jumps(self):
        elapsed, wraps, modulus = count_elapsed_ms(
            [Decimal(value) for value in (9998, 9999, 2, 5)]
        )
        self.assertEqual(modulus, 10000)
        self.assertEqual(wraps, 1)
        self.assertEqual(elapsed, [0.0, 1.0, 4.0, 7.0])

        text = (
            "time_ms,flow,hfot_task_var.task_1msec_cnt\n"
            "10,1,9998\n"
            "10,2,10000\n"
            "10,3,1\n"
            "20,4,8\n"
        )
        table = load_table(text.encode("utf-8"), "capture.csv")
        self.assertEqual(detect_counter_column(list(table.frame.columns)), "hfot_task_var.task_1msec_cnt")
        counted = build_acquisition(
            table,
            "hfot_task_var.task_1msec_cnt",
            ["flow"],
            time_mode="count",
        )
        self.assertEqual(len(counted.elapsed_ms), 4)
        self.assertEqual(counted.elapsed_ms.tolist(), [0.0, 2.0, 3.0, 10.0])
        self.assertEqual(_values(counted, "flow").tolist(), [1.0, 2.0, 3.0, 4.0])
        self.assertEqual(counted.time_name, "hfot_task_var.task_1msec_cnt")
        self.assertTrue(any("wrapped" in warning for warning in counted.warnings))

        clock = build_acquisition(table, "time_ms", ["flow"], time_mode="time")
        self.assertEqual(clock.elapsed_ms.tolist(), [0.0, 0.0, 0.0, 10.0])
        self.assertEqual(_values(clock, "flow").tolist(), [1.0, 2.0, 3.0, 4.0])


class DemoAndPlotTests(unittest.TestCase):
    def test_demo_samples_stay_on_their_timestamps(self):
        acquisition = load_demo()
        elapsed = acquisition.elapsed_ms.tolist()
        flow = _values(acquisition, "BlowerFlow").tolist()
        pwm = _values(acquisition, "PWM_Command").tolist()
        self.assertIn(2.375, elapsed)
        self.assertIn(2.5, elapsed)
        self.assertIn(5.75, elapsed)
        at_2375 = elapsed.index(2.375)
        at_25 = elapsed.index(2.5)
        at_575 = elapsed.index(5.75)
        self.assertEqual(flow[at_2375], 9.25)
        self.assertEqual(flow[at_25], 10.0)
        self.assertEqual(flow[at_575], 16.0)
        self.assertEqual(pwm[at_25], 30.0)
        self.assertEqual(pwm[at_575], 45.0)
        self.assertEqual(len(elapsed), len(flow))
        self.assertEqual(elapsed[0], 0.0)
        self.assertEqual(elapsed[-1], 20.0)

        stats = sampling_statistics(acquisition.elapsed_ms)
        intervals = np.diff(acquisition.elapsed_ms)
        self.assertEqual(stats["sample_count"], len(elapsed))
        self.assertEqual(stats["min_interval_ms"], float(intervals.min()))
        self.assertEqual(stats["max_interval_ms"], float(intervals.max()))
        self.assertEqual(stats["min_interval_ms"], 0.125)
        self.assertEqual(stats["max_interval_ms"], 0.5)

        exported = acquisition_csv(acquisition).decode("utf-8")
        self.assertEqual(exported.count("\n"), len(elapsed) + 1)
        self.assertIn("9.25", exported)
        self.assertIn("2.375", exported)

    def test_figure_plots_original_coordinates_on_a_one_millisecond_grid(self):
        acquisition = load_demo()
        figure = build_figure(
            acquisition.elapsed_ms,
            [(signal.name, signal.values) for signal in acquisition.signals],
        )
        self.assertEqual(figure.data[0].name, "BlowerFlow")
        self.assertEqual(figure.data[1].name, "PWM_Command")
        visible = []
        for signal in acquisition.signals:
            visible.extend(float(value) for value in signal.values.tolist())
        self.assertEqual(list(figure.layout.yaxis.range), list(padded_y_range(visible)))
        self.assertLess(figure.layout.yaxis.range[1], 100000)
        self.assertEqual(figure.layout.xaxis.title.text, "Time (ms)")
        self.assertTrue(figure.layout.xaxis.showticklabels)
        self.assertNotIn("xaxis2", figure.layout)
        plotted_time = list(figure.data[0].x)
        plotted_flow = list(figure.data[0].y)
        self.assertEqual(plotted_time, acquisition.elapsed_ms.tolist())
        self.assertEqual(plotted_flow[plotted_time.index(2.375)], 9.25)
        self.assertEqual(len(figure.data), 2)
        self.assertEqual(figure.layout.xaxis.dtick, 1)
        self.assertEqual(figure.layout.xaxis.tick0, 0)
        x0, x1 = initial_x_range(0.0, 20.0)
        self.assertEqual((x0, x1), (0.0, 20.0))
        self.assertEqual(major_dtick(20), 1)
        self.assertEqual(major_dtick(100), 10)
        client = client_figure(figure)
        self.assertNotIn("x", client["data"][0])
        self.assertNotIn("template", client["layout"])

    def test_large_log_is_not_decimated(self):
        lines = ["Time (ms),Flow,PWM"]
        for index in range(20000):
            lines.append(f"{index},{index * 0.5},{100 if index % 2 == 0 else 0}")
        table = load_table("\n".join(lines).encode("utf-8"), "large.csv")
        mapping = detect_mapping(list(table.frame.columns))
        acquisition = build_acquisition(table, mapping["time"], mapping["signals"])
        self.assertEqual(len(acquisition.elapsed_ms), 20000)
        self.assertEqual(float(_values(acquisition, "Flow")[12345]), 12345 * 0.5)
        self.assertEqual(float(_values(acquisition, "PWM")[12345]), 100.0 if 12345 % 2 == 0 else 0.0)

    def test_page_contains_the_measurement_toolbar_and_escapes_names(self):
        shell = (ROOT / "visualization" / "viewer_shell.html").read_text(encoding="utf-8")
        for label in [
            "Select / Pan",
            "Measurement Cursors",
            "Horizontal Cursors",
            "Autoscale",
            "Reset View",
            "Clear Measurements",
            "Fit entire acquisition",
            "Previous view",
            "Next view",
            "Free cursor",
            "Snap to sample",
        ]:
            self.assertIn(label, shell)
        self.assertIn("Δt = |Time B - Time A|", shell)
        for label in ("tool-x-in", "tool-y-in", "Move left", "Move up", "scalebar"):
            self.assertIn(label, shell)
        acquisition = load_demo()
        acquisition.filename = "<script>alert(1)</script>.csv"
        page = render_page(
            {"data": [{}, {}], "layout": {}},
            {
                "filename": acquisition.filename,
                "t": [0, 2.375, 2.5, 5.75],
                "signals": [
                    {"name": "Blower Flow (L/min)", "color": "#3ee08f", "y": [8, 9.25, 10, 16]},
                    {"name": "PWM Command", "color": "#4aa3ff", "y": [30, 30, 30, 45]},
                ],
                "originalIndex": [0, 1, 2, 3],
                "originalTime": [0, 2.375, 2.5, 5.75],
                "timeName": "Time",
                "timeUnit": "ms",
                "initial": {"x0": 0, "x1": 20},
                "full": {"x0": 0, "x1": 20},
                "sampleCount": 4,
                "embedded": False,
            },
            "var Plotly = {};",
        )
        self.assertNotIn("<script>alert", page)
        self.assertIn("2.375", page)
        self.assertIn("Blower Flow (L/min)", page)
        self.assertIn("Measurement Cursors", page)
        self.assertIn("More info", page)
        self.assertIn("Take snapshot", page)
        self.assertIn("Browse", page)
        self.assertIn("Test name", page)

    def test_y_columns_keep_the_exact_file_names(self):
        text = "Time (ms),Blower Flow (L/min),PWM Command,Motor Current\n0,1.5,20,0.2\n2.5,10,40,0.4\n"
        table = load_table(text.encode("utf-8"), "log.csv")
        chosen = ["PWM Command", "Blower Flow (L/min)"]
        acquisition = build_acquisition(table, "Time (ms)", chosen)
        self.assertEqual([signal.name for signal in acquisition.signals], chosen)
        self.assertEqual(float(acquisition.signals[1].values[1]), 10.0)
        figure = build_figure(
            acquisition.elapsed_ms,
            [(signal.name, signal.values) for signal in acquisition.signals],
        )
        self.assertEqual([trace.name for trace in figure.data], chosen)
        self.assertEqual(list(figure.layout.yaxis.range), list(padded_y_range([1.5, 10, 20, 40])))
        self.assertEqual(figure.layout.xaxis.title.text, "Time (ms)")
        self.assertNotIn("yaxis2", figure.layout)

    def test_excel_sheet_keeps_exact_headers(self):
        from io import BytesIO

        from openpyxl import Workbook

        book = Workbook()
        sheet = book.active
        sheet.title = "Capture"
        sheet.append(["Time (ms)", "Blower Flow (L/min)", "PWM Command"])
        sheet.append([0, 1.5, 20])
        sheet.append([2.375, 9.25, 30])
        buffer = BytesIO()
        book.save(buffer)
        table = load_table(buffer.getvalue(), "studio.xlsx")
        self.assertEqual(table.sheet, "Capture")
        self.assertEqual(list(table.frame.columns), ["Time (ms)", "Blower Flow (L/min)", "PWM Command"])
        mapping = detect_mapping(list(table.frame.columns))
        acquisition = build_acquisition(table, mapping["time"], mapping["signals"])
        self.assertEqual([signal.name for signal in acquisition.signals], ["Blower Flow (L/min)", "PWM Command"])
        self.assertEqual(float(acquisition.elapsed_ms[1]), 2.375)
        self.assertEqual(float(acquisition.signals[0].values[1]), 9.25)


class SharedFolderTests(unittest.TestCase):
    def test_capture_folder_matches_the_studio_file_and_lists_one_level(self):
        from unittest.mock import patch

        from utils import shared_folder

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            memory = root / "memory"
            captures = root / "captures"
            nested = captures / "Studio_Capture_1"
            nested.mkdir(parents=True)
            (captures / "measurement_data.csv").write_text("t,a\n0,1\n", encoding="utf-8")
            (nested / "measurement_data.csv").write_text("t,a\n0,2\n", encoding="utf-8")
            deeper = nested / "extra"
            deeper.mkdir()
            (deeper / "skip.csv").write_text("t\n", encoding="utf-8")
            with patch.object(shared_folder, "memory_dir", return_value=memory):
                self.assertEqual(shared_folder.read_capture_folder(), "")
                self.assertEqual(shared_folder.write_capture_folder("not-a-folder"), "")
                self.assertEqual(shared_folder.write_capture_folder(str(captures)), str(captures))
                self.assertEqual(shared_folder.read_capture_folder(), str(captures))
                names = [item.relative for item in shared_folder.list_capture_files(str(captures))]
            self.assertEqual(
                set(names),
                {"measurement_data.csv", "Studio_Capture_1/measurement_data.csv"},
            )
            self.assertEqual((memory / "studio_snap_dir.txt").read_text(encoding="utf-8"), str(captures))


class SnapshotTests(unittest.TestCase):
    def test_snapshot_uses_the_test_name_inside_the_chosen_folder(self):
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
        with tempfile.TemporaryDirectory() as folder:
            saved = save_snapshot(folder, "hfot step/response", png, "Cursor A\t5286.000 ms")
            image = Path(saved["png"])
            report = Path(saved["report"])
            self.assertTrue(image.is_file())
            self.assertTrue(report.is_file())
            self.assertTrue(image.name.startswith("hfot_step_response_"))
            self.assertEqual(image.parent, Path(folder))
            self.assertEqual(image.read_bytes(), png)
            self.assertIn("5286.000 ms", report.read_text(encoding="utf-8"))

    def test_browse_returns_the_folder_from_the_dialog(self):
        import json
        import urllib.request
        from unittest.mock import patch

        from utils.snapshot_server import snapshot_url

        url = snapshot_url().replace("/snapshot", "/browse")
        payload = json.dumps({"current": ""}).encode("utf-8")
        request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with patch("utils.snapshot_server.choose_folder", return_value=r"C:\Captures\HFOT"):
            with urllib.request.urlopen(request, timeout=5) as response:
                body = json.loads(response.read().decode("utf-8"))
        self.assertTrue(body["ok"])
        self.assertEqual(body["folder"], r"C:\Captures\HFOT")

    def test_browse_keeps_the_typed_path_when_the_dialog_is_cancelled(self):
        import json
        import urllib.request
        from unittest.mock import patch

        from utils.snapshot_server import snapshot_url

        url = snapshot_url().replace("/snapshot", "/browse")
        payload = json.dumps({"current": r"C:\Captures\HFOT"}).encode("utf-8")
        request = urllib.request.Request(url, data=payload, headers={"Content-Type": "application/json"})
        with patch("utils.snapshot_server.choose_folder", return_value=""):
            with urllib.request.urlopen(request, timeout=5) as response:
                body = json.loads(response.read().decode("utf-8"))
        self.assertTrue(body["ok"])
        self.assertEqual(body["folder"], "")

    def test_choose_folder_remembers_the_last_directory_and_stays_blank_on_failure(self):
        from unittest.mock import patch

        from utils import snapshot_server

        snapshot_server._LAST_FOLDER = ""
        try:
            with tempfile.TemporaryDirectory() as folder:
                with patch.object(snapshot_server, "_open_folder_dialog", return_value=folder) as dialog:
                    chosen = snapshot_server.choose_folder("not a folder")
                self.assertEqual(Path(chosen), Path(folder))
                self.assertEqual(dialog.call_args.args[0], "")

                seen = {}

                def capture(initial):
                    seen["initial"] = initial
                    return ""

                with patch.object(snapshot_server, "_open_folder_dialog", side_effect=capture):
                    self.assertEqual(snapshot_server.choose_folder(""), "")
                self.assertEqual(Path(seen["initial"]), Path(folder))

            with patch.object(snapshot_server, "_open_folder_dialog", side_effect=OSError("no display")):
                self.assertEqual(snapshot_server.choose_folder(r"C:\Captures"), "")
        finally:
            snapshot_server._LAST_FOLDER = ""


def _load(path: Path):
    table = load_table(path.read_bytes(), path.name)
    mapping = detect_mapping(list(table.frame.columns))
    return build_acquisition(table, mapping["time"], mapping["signals"])


def _values(acquisition, name: str):
    for signal in acquisition.signals:
        if signal.name == name:
            return signal.values
    raise AssertionError(name)


if __name__ == "__main__":
    unittest.main()
