# Noccarc Waveform Analyzer

Local viewer for CSV and Excel logs exported from Keil STM Studio. Time in milliseconds stays on X. You choose one or more other columns and they are drawn together on one graph, under their exact file names. The Y axis is numbers from 0 to 100000. Zoom and measurement cursors work like an oscilloscope.

## Run

Double-click **Noccarc Waveform Analyzer** on the desktop. The analyzer opens in its own window. Closing that window stops it.

You can also double-click `launch_analyzer.pyw` or `run_analyzer.bat` in this folder.

```bat
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Or install as a package from this folder:

```bat
python -m pip install .
python -m noccarc-waveform-analyzer
```

`python -m noccarc-waveform-analyzer` runs the same desktop launcher as `launch_analyzer.pyw`.

The app opens with a demo waveform. Upload a CSV or .xlsx file to replace it. Time reference is either the time column or a 1 ms task count such as `hfot_task_var.task_1msec_cnt`. The task count keeps running through a wrap, and jumps are left empty. In Y columns, pick any other columns from the file. They share one graph, and the legend uses the headers from that file.

## Time axis

Timestamps are converted to elapsed milliseconds starting at 0. Fractional milliseconds stay where they were recorded. A sample at 2.5 ms is halfway between the 2 ms and 3 ms grid lines. The 1 ms grid is only a scale. It is not a new sample interval.

## Measurements

`Δt = |Time B - Time A|`

Flow and PWM differences use the nearest original samples. Free cursor mode can sit between samples. Snap to sample mode moves a cursor to the nearest recorded timestamp. Neither mode creates, interpolates, smooths, or edits signal values.

## View controls

- **Time:** mouse wheel at the pointer, or the **Time** row directly above the graph (**Zoom in/out**, **Move left/right**).
- **Y:** the **Y** row directly above the graph (**Zoom in/out**, **Move up/down**), or **0 to 100000** in the side panel.
- **Arrow keys** move the view when the graph area is focused (click the plot first). **Shift+arrows** move faster.
- **+ / -** zoom time. **F** fit all time. **0** reset the opening view. **[ / ]** undo/redo zoom history.
