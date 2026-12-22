(function () {
  const A = window.STM32Analysis;
  const PAIR_COLORS = [
    { a: "#ff5a5a", b: "#ffc857" },
    { a: "#5ce1e6", b: "#d56bff" },
    { a: "#ff8a3d", b: "#7aa2ff" },
    { a: "#b6f25c", b: "#ff6ea9" },
  ];
  const MAX_PAIRS = 4;

  const figure = JSON.parse(document.getElementById("figure-json").textContent);
  const meta = JSON.parse(document.getElementById("meta-json").textContent);
  const X_UNIT = typeof meta.xUnit === "string" ? meta.xUnit : "ms";
  const X_TITLE = meta.xTitle || "Time (ms)";
  const X_SUFFIX = X_UNIT ? " " + X_UNIT : "";
  A.setXUnit(X_UNIT);
  document.querySelectorAll(".x-unit").forEach(function (node) {
    node.textContent = X_UNIT;
  });
  if (X_UNIT !== "ms") {
    const oneMs = document.getElementById("tool-1ms");
    if (oneMs) oneMs.style.display = "none";
    const deltaCell = document.getElementById("delta-time");
    if (deltaCell && deltaCell.previousElementSibling) {
      deltaCell.previousElementSibling.textContent = "Δ X";
    }
  }
  const times = meta.t.slice();
  const signals = (meta.signals || []).map(function (signal) {
    return { name: signal.name, color: signal.color, y: signal.y.slice(), scale: 1, display: null };
  });
  const Y_RANGE = (meta.yRange || [0, 100000]).slice();
  const gd = document.getElementById("plot");
  const canvas = document.getElementById("overlay");
  const tip = document.getElementById("tip");
  const scroller = document.getElementById("scroller");
  const scrollerBar = document.getElementById("scroller-bar");
  const plotWrap = document.getElementById("plot-wrap");
  const inputA = document.getElementById("cursor-a");
  const inputB = document.getElementById("cursor-b");

  signals.forEach(function (signal, index) {
    figure.data[index].x = times;
    figure.data[index].y = signal.y;
  });

  const state = {
    mode: "pan",
    snap: false,
    pairs: [],
    active: 0,
    armed: "a",
    showVertical: false,
    showHorizontal: false,
    h: null,
    view: null,
    history: [],
    future: [],
    pointerX: null,
    pointerInside: false,
    applying: false,
    gesture: false,
    dirty: false,
    relayouting: false,
    nextPairId: 1,
  };
  let drag = null;
  let scrollerDrag = null;
  let panDrag = null;

  function boot() {
    if (gd.clientHeight < 40) {
      requestAnimationFrame(boot);
      return;
    }
    const layout = figure.layout;
    layout.height = plotWrap.clientHeight;
    layout.width = plotWrap.clientWidth;
    layout.autosize = true;
    Plotly.newPlot(gd, figure.data, layout, {
      responsive: true,
      scrollZoom: false,
      displayModeBar: false,
      displaylogo: false,
      doubleClick: "reset",
    }).then(start).catch(function (error) {
      document.getElementById("boot").textContent = "Could not draw the waveform: " + error.message;
    });
  }

  function start() {
    document.getElementById("boot").style.display = "none";
    state.view = readView();
    bindControls();
    gd.on("plotly_relayouting", onRelayouting);
    gd.on("plotly_relayout", onRelayout);
    const fitLater = { frame: 0 };
    const fitPlot = function () {
      const width = plotWrap.clientWidth;
      const height = plotWrap.clientHeight;
      if (width < 40 || height < 40) return;
      const current = gd._fullLayout;
      if (current && current.width === width && current.height === height) {
        updateScroller();
        return;
      }
      state.applying = true;
      Plotly.relayout(gd, { width: width, height: height }).then(function () {
        state.applying = false;
        updateScroller();
        drawOverlay();
      }, function () {
        state.applying = false;
      });
    };
    if (window.ResizeObserver) {
      const observer = new ResizeObserver(function () {
        cancelAnimationFrame(fitLater.frame);
        fitLater.frame = requestAnimationFrame(fitPlot);
      });
      observer.observe(plotWrap);
    }
    window.addEventListener("resize", function () {
      cancelAnimationFrame(fitLater.frame);
      fitLater.frame = requestAnimationFrame(fitPlot);
    });
    requestAnimationFrame(fitPlot);
    bindRailResize();
    setMode("pan");
    setSnap(false);
    updateStatus();
    updateScroller();
    drawOverlay();
  }

  function bindRailResize() {
    const rail = document.getElementById("readout");
    const handle = document.getElementById("rail-resize");
    if (!rail || !handle) return;
    const stored = Number(localStorage.getItem("stm32-rail-width"));
    if (stored >= 180 && stored <= 560) rail.style.width = stored + "px";
    handle.addEventListener("pointerdown", function (event) {
      event.preventDefault();
      handle.classList.add("dragging");
      const startX = event.clientX;
      const startWidth = rail.getBoundingClientRect().width;
      const move = function (ev) {
        const limit = Math.max(220, Math.round(document.getElementById("main").clientWidth * 0.55));
        const next = Math.max(180, Math.min(limit, startWidth + ev.clientX - startX));
        rail.style.width = next + "px";
      };
      const up = function () {
        handle.classList.remove("dragging");
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", up);
        localStorage.setItem("stm32-rail-width", String(Math.round(rail.getBoundingClientRect().width)));
      };
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", up);
    });
  }

  function bindControls() {
    buildScaleRows();
    document.getElementById("tool-pan").addEventListener("click", function () { setMode("pan"); });
    document.getElementById("tool-cursors").addEventListener("click", function () { setMode("cursors"); });
    document.getElementById("tool-hcursors").addEventListener("click", function () { setMode("hcursors"); });
    document.getElementById("tool-x-in").addEventListener("click", function () { zoomX(0.5); });
    document.getElementById("tool-x-out").addEventListener("click", function () { zoomX(2); });
    document.getElementById("tool-y-in").addEventListener("click", function () { zoomY(0.5); });
    document.getElementById("tool-y-out").addEventListener("click", function () { zoomY(2); });
    document.getElementById("tool-x-left").addEventListener("click", function () { panBy(-0.2, 0); });
    document.getElementById("tool-x-right").addEventListener("click", function () { panBy(0.2, 0); });
    document.getElementById("tool-y-down").addEventListener("click", function () { panBy(0, -0.2); });
    document.getElementById("tool-y-up").addEventListener("click", function () { panBy(0, 0.2); });
    document.getElementById("tool-autoscale").addEventListener("click", autoscale);
    document.getElementById("tool-reset").addEventListener("click", resetView);
    document.getElementById("tool-fit").addEventListener("click", fitAll);
    document.getElementById("tool-back").addEventListener("click", goBack);
    document.getElementById("tool-forward").addEventListener("click", goForward);
    document.getElementById("tool-1ms").addEventListener("click", oneMillisecond);
    document.getElementById("tool-clear").addEventListener("click", clearMeasurements);
    const snapName = document.getElementById("snap-name");
    const snapFolder = document.getElementById("snap-folder");
    if (snapName) snapName.value = localStorage.getItem("stm32-snap-name") || "";
    if (snapFolder) snapFolder.value = meta.sharedFolder || localStorage.getItem("stm32-snap-folder") || "";
    document.getElementById("snap-save").addEventListener("click", takeSnapshot);
    document.getElementById("snap-browse").addEventListener("click", browseFolder);
    document.getElementById("mode-free").addEventListener("click", function () { setSnap(false); });
    document.getElementById("mode-snap").addEventListener("click", function () { setSnap(true); });
    document.getElementById("arm-a").addEventListener("click", function () { state.armed = "a"; updateReadout(); });
    document.getElementById("arm-b").addEventListener("click", function () { state.armed = "b"; updateReadout(); });
    buildYTools();
    bindCursorInput(inputA, "a");
    bindCursorInput(inputB, "b");
    canvas.addEventListener("pointerdown", onPointerDown);
    canvas.addEventListener("pointermove", onPointerMove);
    canvas.addEventListener("pointerup", onPointerUp);
    canvas.addEventListener("pointerleave", onPointerUp);
    gd.addEventListener("pointermove", onPointerMove);
    gd.addEventListener("pointerleave", function () {
      state.pointerInside = false;
      tip.style.display = "none";
      drawOverlay();
    });
    plotWrap.addEventListener("wheel", onWheel, { passive: false, capture: true });
    plotWrap.addEventListener("pointerdown", onCtrlDown, true);
    plotWrap.addEventListener("pointermove", onCtrlMove, true);
    plotWrap.addEventListener("pointerup", onCtrlUp, true);
    plotWrap.addEventListener("pointercancel", onCtrlUp, true);
    document.addEventListener("keydown", function (event) {
      if (event.key === "Control" || event.key === "Meta") plotWrap.classList.add("can-move");
    });
    document.addEventListener("keyup", function (event) {
      if (event.key === "Control" || event.key === "Meta") plotWrap.classList.remove("can-move");
    });
    window.addEventListener("blur", function () { plotWrap.classList.remove("can-move"); });
    scroller.addEventListener("pointerdown", onScrollerDown);
    scroller.addEventListener("pointermove", onScrollerMove);
    scroller.addEventListener("pointerup", function () { scrollerDrag = null; });
    document.addEventListener("keydown", onKey);
  }

  function setMode(mode) {
    state.mode = mode;
    document.querySelectorAll("[data-mode]").forEach(function (button) {
      button.classList.toggle("active", button.dataset.mode === mode);
    });
    if (mode === "cursors") {
      ensurePair();
      state.showVertical = true;
    }
    if (mode === "hcursors") ensureHorizontal();
    canvas.style.pointerEvents = mode === "cursors" || mode === "hcursors" ? "auto" : "none";
    const dragmode = mode === "box" ? "zoom" : mode === "pan" ? "pan" : false;
    state.applying = true;
    Plotly.relayout(gd, { dragmode: dragmode }).then(function () {
      state.applying = false;
      updateReadout();
      drawOverlay();
    });
  }

  function setSnap(enabled) {
    state.snap = enabled;
    document.getElementById("mode-free").classList.toggle("active", !enabled);
    document.getElementById("mode-snap").classList.toggle("active", enabled);
    if (enabled) {
      state.pairs.forEach(function (pair) {
        pair.a = snapTime(pair.a);
        pair.b = snapTime(pair.b);
      });
      if (state.h) {
        state.h.a = snapSharedY(state.h.a);
        state.h.b = snapSharedY(state.h.b);
      }
    }
    updateReadout();
    drawOverlay();
  }

  function ensurePair() {
    if (state.pairs.length) return;
    const span = state.view.x[1] - state.view.x[0] || 1;
    addPair(state.view.x[0] + span * 0.3, state.view.x[0] + span * 0.7);
  }

  function addPair(timeA, timeB) {
    if (state.pairs.length >= MAX_PAIRS) return;
    state.pairs.push({
      id: state.nextPairId,
      a: state.snap ? snapTime(timeA) : timeA,
      b: state.snap ? snapTime(timeB) : timeB,
    });
    state.nextPairId += 1;
    state.active = state.pairs.length - 1;
    state.showVertical = true;
  }

  function deletePair(index) {
    state.pairs.splice(index, 1);
    if (state.active >= state.pairs.length) state.active = Math.max(0, state.pairs.length - 1);
    if (!state.pairs.length) state.showVertical = false;
    updateReadout();
    drawOverlay();
  }

  function ensureHorizontal() {
    state.showHorizontal = true;
    if (state.h) return;
    let lower = fraction(state.view.y, 0.35);
    let upper = fraction(state.view.y, 0.65);
    if (state.snap) {
      lower = snapSharedY(lower);
      upper = snapSharedY(upper);
    }
    state.h = { a: lower, b: upper };
  }

  function buildYTools() {
    const host = document.getElementById("y-tools");
    host.replaceChildren();
    const label = document.createElement("span");
    label.textContent = "Y  0 to 100000";
    host.appendChild(label);
    host.appendChild(yButton("Zoom in", function () { zoomY(0.5); }));
    host.appendChild(yButton("Zoom out", function () { zoomY(2); }));
    host.appendChild(yButton("0 to 100000", function () { resetY(); }));
  }

  function yButton(text, action) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = text;
    button.addEventListener("click", action);
    return button;
  }

  function clearMeasurements() {
    state.pairs = [];
    state.active = 0;
    state.h = null;
    state.showVertical = false;
    state.showHorizontal = false;
    updateReadout();
    drawOverlay();
    setStatusText("Measurements cleared. Sample count is unchanged.");
  }

  function fraction(range, amount) {
    return range[0] + (range[1] - range[0]) * amount;
  }

  function snapTime(moment) {
    const index = A.nearestIndex(times, moment);
    return index < 0 ? moment : times[index];
  }

  function snapY(values, yValue) {
    const indices = A.samplesInWindow(times, state.view.x[0], state.view.x[1]);
    let best = -1;
    let bestDistance = Infinity;
    indices.forEach(function (index) {
      const value = values[index];
      if (typeof value !== "number" || !Number.isFinite(value)) return;
      const distance = Math.abs(value - yValue);
      if (distance < bestDistance || (distance === bestDistance && (best < 0 || index < best))) {
        bestDistance = distance;
        best = index;
      }
    });
    return best < 0 ? yValue : values[best];
  }

  function snapSharedY(yValue) {
    let best = yValue;
    let bestDistance = Infinity;
    signals.forEach(function (signal) {
      const snapped = snapY(signal.y, yValue);
      const distance = Math.abs(snapped - yValue);
      if (distance < bestDistance) {
        bestDistance = distance;
        best = snapped;
      }
    });
    return best;
  }

  function yTick(span) {
    const steps = [0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000];
    const target = Math.abs(span) / 8 || 10000;
    for (let index = 0; index < steps.length; index += 1) {
      if (steps[index] >= target) return steps[index];
    }
    return 10000;
  }

  function setCursorTime(index, end, moment) {
    const pair = state.pairs[index];
    if (!pair || !Number.isFinite(moment)) return;
    pair[end] = state.snap ? snapTime(moment) : moment;
    state.active = index;
    updateReadout();
  }

  function activePair() {
    return state.pairs[state.active] || null;
  }

  function readView() {
    const layout = gd._fullLayout;
    return {
      x: [Number(layout.xaxis.range[0]), Number(layout.xaxis.range[1])],
      y: [Number(layout.yaxis.range[0]), Number(layout.yaxis.range[1])],
    };
  }

  function axisPatch(view, dtick) {
    const format = A.tickFormat(dtick);
    const yStep = yTick(view.y[1] - view.y[0]);
    return {
      "xaxis.range": view.x,
      "xaxis.dtick": dtick,
      "xaxis.tick0": 0,
      "xaxis.tickformat": format,
      "xaxis.minor.dtick": dtick / 5,
      "xaxis.showticklabels": true,
      "xaxis.title.text": X_TITLE,
      "yaxis.range": view.y,
      "yaxis.tick0": 0,
      "yaxis.dtick": yStep,
      "yaxis.tickformat": yStep >= 1 ? ",.0f" : ",.3f",
      "yaxis.exponentformat": "none",
      "yaxis.showticklabels": true,
    };
  }

  function cloneView(view) {
    return { x: view.x.slice(), y: view.y.slice() };
  }

  function signalY(xRange) {
    let lo = Infinity;
    let hi = -Infinity;
    const indices = A.samplesInWindow(times, xRange[0], xRange[1]);
    indices.forEach(function (index) {
      signals.forEach(function (signal) {
        const value = scaledAt(signal, index);
        if (typeof value !== "number" || !Number.isFinite(value)) return;
        if (value < lo) lo = value;
        if (value > hi) hi = value;
      });
    });
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) return Y_RANGE.slice();
    if (lo === hi) return [lo - 1, hi + 1];
    const pad = (hi - lo) * 0.08;
    return [lo - pad, hi + pad];
  }

  function viewForX(xRange) {
    return { x: xRange.slice(), y: signalY(xRange) };
  }

  function scaledAt(signal, index) {
    const value = signal.y[index];
    if (typeof value !== "number" || !Number.isFinite(value) || signal.scale === 1) return value;
    return value * signal.scale;
  }

  function displaySeries(signal) {
    if (signal.scale === 1) return signal.y;
    if (signal.display) return signal.display;
    signal.display = signal.y.map(function (value) {
      return typeof value === "number" && Number.isFinite(value) ? value * signal.scale : value;
    });
    return signal.display;
  }

  function formatScale(scale) {
    const rounded = Math.round(scale * 1e6) / 1e6;
    return String(rounded);
  }

  function traceName(signal) {
    return signal.scale === 1 ? signal.name : signal.name + " × " + formatScale(signal.scale);
  }

  function applyScales() {
    const jobs = signals.map(function (signal, index) {
      const series = displaySeries(signal);
      const name = traceName(signal);
      figure.data[index].y = series;
      figure.data[index].name = name;
      if (!gd._fullLayout) return Promise.resolve();
      return Plotly.restyle(gd, { y: [series], name: name }, [index]);
    });
    if (!state.view) {
      drawOverlay();
      return;
    }
    state.applying = true;
    Promise.all(jobs).then(function () {
      state.applying = false;
      const next = cloneView(state.view);
      next.y = signalY(state.view.x);
      scheduleApply(next);
    }, function () {
      state.applying = false;
      drawOverlay();
    });
  }

  function setSignalScale(signal, scale, input) {
    if (!Number.isFinite(scale)) return;
    signal.scale = scale;
    signal.display = null;
    if (input) input.value = formatScale(scale);
    if (state.view) pushHistory();
    applyScales();
  }

  function buildScaleRows() {
    const host = document.getElementById("scale-rows");
    if (!host) return;
    host.replaceChildren();
    signals.forEach(function (signal) {
      const row = document.createElement("div");
      row.className = "scale-row";
      const swatch = document.createElement("span");
      swatch.className = "swatch";
      swatch.style.background = signal.color;
      const name = document.createElement("span");
      name.className = "scale-name";
      name.textContent = signal.name;
      name.title = signal.name;
      const down = document.createElement("button");
      down.type = "button";
      down.textContent = "÷10";
      down.title = "Scale down by 10";
      const input = document.createElement("input");
      input.type = "number";
      input.step = "any";
      input.value = "1";
      input.title = "Scale factor. 1 keeps the recorded size. 0.1 draws it ten times smaller. 10 draws it ten times taller.";
      const up = document.createElement("button");
      up.type = "button";
      up.textContent = "×10";
      up.title = "Scale up by 10";
      down.addEventListener("click", function () { setSignalScale(signal, signal.scale / 10, input); });
      up.addEventListener("click", function () { setSignalScale(signal, signal.scale * 10, input); });
      input.addEventListener("change", function () {
        const scale = Number(input.value);
        if (!Number.isFinite(scale)) {
          input.value = formatScale(signal.scale);
          return;
        }
        setSignalScale(signal, scale, input);
      });
      row.append(swatch, name, down, input, up);
      host.appendChild(row);
    });
  }

  function pushHistory() {
    if (!state.view) return;
    state.history.push(cloneView(state.view));
    if (state.history.length > 50) state.history.shift();
    state.future = [];
    updateHistoryButtons();
  }

  function scheduleApply(view) {
    state.view = cloneView(view);
    state.dirty = true;
    flushView();
  }

  function flushView() {
    if (!state.dirty || state.relayouting) return;
    state.dirty = false;
    state.relayouting = true;
    state.applying = true;
    const current = cloneView(state.view);
    const dtick = A.majorDtick(current.x[1] - current.x[0]);
    Plotly.relayout(gd, axisPatch(current, dtick)).then(function () {
      state.applying = false;
      state.relayouting = false;
      state.view = readView();
      afterView();
      if (state.dirty) flushView();
    }, function () {
      state.applying = false;
      state.relayouting = false;
    });
  }

  function afterView() {
    updateScroller();
    updateStatus();
    updateReadout();
    updateHistoryButtons();
    drawOverlay();
  }

  function onRelayouting() {
    if (state.applying || state.gesture) return;
    state.gesture = true;
    pushHistory();
  }

  function onRelayout(event) {
    if (state.applying || !event) return;
    const keys = Object.keys(event);
    const changed = keys.some(function (key) {
      return key.indexOf("range") !== -1 || key.indexOf("autorange") !== -1;
    });
    if (!changed) {
      state.gesture = false;
      return;
    }
    if (!state.gesture) pushHistory();
    state.gesture = false;
    state.view = readView();
    const dtick = A.majorDtick(state.view.x[1] - state.view.x[0]);
    if (gd.layout.xaxis.dtick !== dtick) {
      state.applying = true;
      const patch = axisPatch(state.view, dtick);
      Plotly.relayout(gd, patch).then(function () {
        state.applying = false;
        afterView();
      });
      return;
    }
    afterView();
  }

  function zoomX(factor) {
    pushHistory();
    const x0 = state.view.x[0];
    const x1 = state.view.x[1];
    const anchor = state.pointerInside && state.pointerX != null ? state.pointerX : (x0 + x1) / 2;
    const next = cloneView(state.view);
    next.x = zoomSpan(x0, x1, anchor, factor);
    scheduleApply(next);
  }

  function zoomSpan(start, end, anchor, factor) {
    const span = end - start;
    const fractionAlong = span ? (anchor - start) / span : 0.5;
    const full = Math.max(meta.full.x1 - meta.full.x0, 1);
    const nextSpan = Math.min(Math.max(span * factor, 0.001), full * 30);
    const nextStart = anchor - fractionAlong * nextSpan;
    return [nextStart, nextStart + nextSpan];
  }

  function zoomYSpan(start, end, anchor, factor) {
    const span = end - start;
    if (!(span !== 0) || !(factor > 0)) return [start, end];
    const point = Number.isFinite(anchor) ? anchor : (start + end) / 2;
    const fraction = (point - start) / span;
    const nextSpan = Math.max(Math.abs(span) * factor, Math.abs(span) * 1e-6);
    const nextStart = point - fraction * nextSpan;
    return [nextStart, nextStart + nextSpan];
  }

  function yUnchanged(left, right) {
    const scale = Math.max(1, Math.abs(left[0]), Math.abs(left[1]), Math.abs(right[0]), Math.abs(right[1]));
    return Math.abs(left[0] - right[0]) <= scale * 1e-9 && Math.abs(left[1] - right[1]) <= scale * 1e-9;
  }

  function zoomY(factor) {
    if (!state.view) return;
    const mid = (state.view.y[0] + state.view.y[1]) / 2;
    const scaled = zoomYSpan(state.view.y[0], state.view.y[1], mid, factor);
    if (yUnchanged(scaled, state.view.y)) return;
    pushHistory();
    const next = cloneView(state.view);
    next.y = scaled;
    scheduleApply(next);
  }

  function panBy(xFraction, yFraction) {
    if (!state.view) return;
    pushHistory();
    const next = cloneView(state.view);
    const dx = (next.x[1] - next.x[0]) * xFraction;
    const dy = (next.y[1] - next.y[0]) * yFraction;
    next.x = [next.x[0] + dx, next.x[1] + dx];
    next.y = [next.y[0] + dy, next.y[1] + dy];
    scheduleApply(next);
  }

  function onCtrlDown(event) {
    if ((!event.ctrlKey && !event.metaKey) || event.button !== 0 || !state.view) return;
    const point = localPoint(event);
    if (!insidePlot(point)) return;
    event.preventDefault();
    event.stopPropagation();
    panDrag = {
      x: point.x,
      y: point.y,
      view: cloneView(state.view),
      moved: false,
      pointerId: event.pointerId,
      restorePan: state.mode === "pan",
    };
    plotWrap.classList.add("moving");
    if (panDrag.restorePan) {
      state.applying = true;
      Plotly.relayout(gd, { dragmode: false }).then(function () { state.applying = false; });
    }
    try { plotWrap.setPointerCapture(event.pointerId); } catch (error) { /* synthetic */ }
  }

  function onCtrlMove(event) {
    if (!panDrag) return;
    event.preventDefault();
    event.stopPropagation();
    const point = localPoint(event);
    const box = axisBox();
    if (!box) return;
    const dxPx = point.x - panDrag.x;
    const dyPx = point.y - panDrag.y;
    if (!panDrag.moved) {
      if (Math.hypot(dxPx, dyPx) < 2) return;
      pushHistory();
      panDrag.moved = true;
    }
    const xSpan = panDrag.view.x[1] - panDrag.view.x[0];
    const ySpan = panDrag.view.y[1] - panDrag.view.y[0];
    const dx = box.x._length ? (dxPx / box.x._length) * xSpan : 0;
    const dy = box.y._length ? (dyPx / box.y._length) * ySpan : 0;
    const next = cloneView(panDrag.view);
    next.x = [panDrag.view.x[0] - dx, panDrag.view.x[1] - dx];
    next.y = [panDrag.view.y[0] - dy, panDrag.view.y[1] - dy];
    scheduleApply(next);
  }

  function onCtrlUp(event) {
    if (!panDrag) return;
    const restorePan = panDrag.restorePan;
    try {
      if (event.pointerId === panDrag.pointerId) plotWrap.releasePointerCapture(event.pointerId);
    } catch (error) { /* synthetic */ }
    panDrag = null;
    plotWrap.classList.remove("moving");
    event.stopPropagation();
    if (restorePan && state.mode === "pan") {
      state.applying = true;
      Plotly.relayout(gd, { dragmode: "pan" }).then(function () {
        state.applying = false;
        drawOverlay();
      });
    }
  }

  function resetY() {
    pushHistory();
    const next = cloneView(state.view);
    next.y = Y_RANGE.slice();
    scheduleApply(next);
  }

  function autoscale() {
    pushHistory();
    scheduleApply(viewForX(state.view.x.slice()));
  }

  function fitAll() {
    pushHistory();
    scheduleApply(viewForX([meta.full.x0, meta.full.x1]));
  }

  function resetView() {
    pushHistory();
    scheduleApply(viewForX([meta.initial.x0, meta.initial.x1]));
  }

  function oneMillisecond() {
    pushHistory();
    const anchor = state.pointerInside && state.pointerX != null
      ? state.pointerX
      : (state.view.x[0] + state.view.x[1]) / 2;
    const next = cloneView(state.view);
    next.x = [anchor - 10, anchor + 10];
    scheduleApply(next);
  }

  function goBack() {
    if (!state.history.length) return;
    state.future.push(cloneView(state.view));
    scheduleApply(state.history.pop());
    updateHistoryButtons();
  }

  function goForward() {
    if (!state.future.length) return;
    state.history.push(cloneView(state.view));
    scheduleApply(state.future.pop());
    updateHistoryButtons();
  }

  function updateHistoryButtons() {
    document.getElementById("tool-back").disabled = state.history.length === 0;
    document.getElementById("tool-forward").disabled = state.future.length === 0;
  }

  function onWheel(event) {
    if (!state.view) return;
    event.preventDefault();
    const point = localPoint(event);
    const moment = pxToX(point.x);
    const factor = event.deltaY < 0 ? 0.8 : 1.25;
    const next = cloneView(state.view);
    if (event.shiftKey) {
      const anchorY = pxToY(point.y);
      if (anchorY == null) return;
      next.y = zoomYSpan(next.y[0], next.y[1], anchorY, factor);
      if (yUnchanged(state.view.y, next.y)) return;
    } else {
      const anchor = insidePlot(point) ? moment : (next.x[0] + next.x[1]) / 2;
      next.x = zoomSpan(next.x[0], next.x[1], anchor, factor);
    }
    if (!state.wheelTimer) pushHistory();
    clearTimeout(state.wheelTimer);
    state.wheelTimer = setTimeout(function () { state.wheelTimer = 0; }, 220);
    scheduleApply(next);
  }

  function onScrollerDown(event) {
    event.preventDefault();
    const track = scroller.getBoundingClientRect();
    const bar = scrollerBar.getBoundingClientRect();
    const width = state.view.x[1] - state.view.x[0];
    pushHistory();
    const onBar = event.clientX >= bar.left && event.clientX <= bar.right;
    if (!onBar) {
      const ratio = (event.clientX - track.left) / track.width;
      const full = meta.full.x1 - meta.full.x0 || 1;
      const start = clampWindow(meta.full.x0 + ratio * full - width / 2, width);
      const next = cloneView(state.view);
      next.x = [start, start + width];
      scheduleApply(next);
      return;
    }
    scrollerDrag = {
      origin: event.clientX,
      start: state.view.x[0],
      width: width,
      track: track.width,
    };
    scroller.setPointerCapture(event.pointerId);
  }

  function onScrollerMove(event) {
    if (!scrollerDrag) return;
    const full = meta.full.x1 - meta.full.x0 || 1;
    const delta = (event.clientX - scrollerDrag.origin) / scrollerDrag.track * full;
    const start = clampWindow(scrollerDrag.start + delta, scrollerDrag.width);
    const next = cloneView(state.view);
    next.x = [start, start + scrollerDrag.width];
    scheduleApply(next);
  }

  function clampWindow(start, width) {
    const min = meta.full.x0;
    const max = meta.full.x1;
    if (width >= max - min) return min;
    if (start < min) return min;
    if (start + width > max) return max - width;
    return start;
  }

  function onPointerDown(event) {
    if (state.mode !== "cursors" && state.mode !== "hcursors") return;
    const point = localPoint(event);
    if (state.mode === "cursors" && state.showVertical) {
      const hit = hitVertical(point.x, point.y);
      if (hit) {
        drag = { kind: "v", index: hit.index, end: hit.end, x0: point.x, y0: point.y, moved: 0 };
        state.active = hit.index;
      } else if (insidePlot(point)) {
        drag = { kind: "v", index: state.active, end: state.armed, x0: point.x, y0: point.y, moved: 0 };
        setCursorTime(state.active, state.armed, pxToX(point.x));
      } else {
        return;
      }
    } else if (state.mode === "hcursors" && state.h) {
      const hit = hitHorizontal(point.x, point.y);
      const graph = plotAt(point.y);
      if (hit) {
        drag = { kind: "h", end: hit.end, x0: point.x, y0: point.y, moved: 0 };
      } else if (graph != null) {
        drag = { kind: "h", end: state.armed, x0: point.x, y0: point.y, moved: 0 };
        let yValue = pxToY(axisBox().y, point.y);
        if (state.snap) yValue = snapSharedY(yValue);
        state.h[state.armed] = yValue;
        updateReadout();
      } else {
        return;
      }
    } else {
      return;
    }
    try { canvas.setPointerCapture(event.pointerId); } catch (error) { /* already captured or synthetic */ }
    drawOverlay();
  }

  function onPointerMove(event) {
    if (!state.view) return;
    const point = localPoint(event);
    state.pointerX = pxToX(point.x);
    state.pointerInside = insidePlot(point);
    if (drag) {
      drag.moved = Math.hypot(point.x - drag.x0, point.y - drag.y0);
      if (drag.kind === "v") {
        setCursorTime(drag.index, drag.end, state.pointerX);
      } else if (drag.kind === "h" && state.h) {
        let yValue = pxToY(axisBox().y, point.y);
        if (state.snap) yValue = snapSharedY(yValue);
        state.h[drag.end] = yValue;
        updateReadout();
      }
    }
    drawOverlay();
    if (state.pointerInside) showTip(point, state.pointerX);
    else tip.style.display = "none";
    updateStatus();
  }

  function onPointerUp() {
    if (drag && drag.kind === "v") state.armed = drag.end === "a" ? "b" : "a";
    drag = null;
    updateReadout();
    drawOverlay();
  }

  function onKey(event) {
    if (event.target.matches("input, textarea")) return;
    const key = event.key;
    if (key === "+" || key === "=") zoomX(0.5);
    else if (key === "-" || key === "_") zoomX(2);
    else if (key === "PageUp") zoomY(0.5);
    else if (key === "PageDown") zoomY(2);
    else if (key === "ArrowLeft") panBy(event.shiftKey ? -0.5 : -0.12, 0);
    else if (key === "ArrowRight") panBy(event.shiftKey ? 0.5 : 0.12, 0);
    else if (key === "ArrowUp") panBy(0, event.shiftKey ? 0.5 : 0.12);
    else if (key === "ArrowDown") panBy(0, event.shiftKey ? -0.5 : -0.12);
    else if (key === "f" || key === "F") fitAll();
    else if (key === "0") resetView();
    else if (key === "m" || key === "M") setMode("cursors");
    else if (key === "h" || key === "H") setMode("hcursors");
    else if (key === "Escape") setMode("pan");
    else if (key === "[") goBack();
    else if (key === "]") goForward();
    else return;
    event.preventDefault();
  }

  function bindCursorInput(input, end) {
    const commit = function () {
      const value = Number(input.value);
      if (!state.pairs.length || !Number.isFinite(value)) {
        updateReadout();
        return;
      }
      setCursorTime(state.active, end, value);
      drawOverlay();
    };
    input.addEventListener("change", commit);
    input.addEventListener("keydown", function (event) {
      if (event.key === "Enter") {
        commit();
        input.blur();
      }
    });
  }

  function updateReadout() {
    const pair = activePair();
    inputA.disabled = !pair;
    inputB.disabled = !pair;
    document.getElementById("arm-a").classList.toggle("active", state.armed === "a");
    document.getElementById("arm-b").classList.toggle("active", state.armed === "b");
    const delta = document.getElementById("delta-time");
    if (!pair) {
      if (document.activeElement !== inputA) inputA.value = "";
      if (document.activeElement !== inputB) inputB.value = "";
      delta.textContent = "-";
    } else {
      syncInput(inputA, pair.a);
      syncInput(inputB, pair.b);
      delta.textContent = A.formatMs(A.deltaTime(pair.a, pair.b));
    }
    renderDerived(pair);
    renderHorizontal();
    renderPairs();
  }

  function syncInput(input, value) {
    if (document.activeElement === input) return;
    const text = A.formatMs(value).replace(/ ms$/, "");
    if (input.value !== text) input.value = text;
  }

  function renderDerived(pair) {
    const host = document.getElementById("derived");
    host.replaceChildren();
    if (!pair) {
      addField(host, "Coordinates", "Turn on Measurement Cursors");
      return;
    }
    const indexA = A.nearestIndex(times, pair.a);
    const indexB = A.nearestIndex(times, pair.b);
    addField(host, "Nearest sample A", sampleLabel(indexA));
    signals.forEach(function (signal) {
      addField(host, signal.name + " A", signalLabel(signal.y, indexA));
    });
    addField(host, "Nearest sample B", sampleLabel(indexB));
    signals.forEach(function (signal) {
      addField(host, signal.name + " B", signalLabel(signal.y, indexB));
    });
    signals.forEach(function (signal) {
      const delta = A.deltaSignal(signal.y, indexA, indexB);
      addField(host, "Δ " + signal.name + " (B - A)", delta == null ? "-" : A.formatNumber(delta));
    });
    addField(host, "Coordinates", "A " + A.formatMs(pair.a) + "    B " + A.formatMs(pair.b));
    addField(host, "Cursor mode", state.snap ? "Snap to sample" : "Free cursor");
  }

  function takeSnapshot() {
    const nameInput = document.getElementById("snap-name");
    const folderInput = document.getElementById("snap-folder");
    const status = document.getElementById("snap-status");
    const testName = nameInput.value.trim();
    const folder = folderInput.value.trim();
    if (!testName) {
      status.textContent = "Enter a test name.";
      return;
    }
    if (!folder) {
      status.textContent = "Enter a folder path.";
      return;
    }
    if (!meta.snapshotUrl) {
      status.textContent = "Snapshot saving is available from the analyzer app.";
      return;
    }
    localStorage.setItem("stm32-snap-name", testName);
    localStorage.setItem("stm32-snap-folder", folder);
    status.textContent = "Saving snapshot…";
    tip.style.display = "none";
    updateReadout();
    capturePng(testName).then(function (pngBase64) {
      return fetch(meta.snapshotUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          folder: folder,
          testName: testName,
          pngBase64: pngBase64,
          report: snapshotReport(testName, folder),
        }),
      });
    }).then(function (response) {
      return response.json().then(function (body) {
        if (!response.ok || !body.ok) throw new Error(body.message || "Could not save the snapshot.");
        status.textContent = "Saved " + body.message;
      });
    }).catch(function (error) {
      status.textContent = error && error.message ? error.message : "Could not save the snapshot.";
    });
  }

  function browseFolder() {
    const status = document.getElementById("snap-status");
    const folderInput = document.getElementById("snap-folder");
    const button = document.getElementById("snap-browse");
    if (!meta.snapshotUrl) {
      status.textContent = "Type a folder path. Folder browsing is available from the analyzer app.";
      return;
    }
    if (button) button.disabled = true;
    status.textContent = "Choose a folder in the dialog.";
    fetch(meta.snapshotUrl.replace(/\/snapshot$/, "/browse"), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current: folderInput.value.trim() }),
    }).then(function (response) {
      return response.json().then(function (body) {
        return { response: response, body: body || {} };
      });
    }).then(function (result) {
      const body = result.body;
      if (!result.response.ok || !body.ok || !body.folder) {
        status.textContent = "The typed folder path stays.";
        return;
      }
      folderInput.value = body.folder;
      localStorage.setItem("stm32-snap-folder", body.folder);
      status.textContent = body.folder;
    }).catch(function () {
      status.textContent = "The typed folder path stays.";
    }).finally(function () {
      if (button) button.disabled = false;
    });
  }

  function measurementLines(testName) {
    const lines = ["Test name: " + (testName || "")];
    const shownWindow = document.getElementById("window-label");
    if (shownWindow && shownWindow.textContent.trim()) {
      lines.push("Time window: " + shownWindow.textContent.trim());
    } else if (state.view) {
      lines.push("Time window: " + A.formatMs(state.view.x[0]) + " to " + A.formatMs(state.view.x[1]));
    }
    const cursorA = (document.getElementById("cursor-a").value || "").trim();
    const cursorB = (document.getElementById("cursor-b").value || "").trim();
    const delta = (document.getElementById("delta-time").textContent || "").trim();
    lines.push("Cursor A: " + (cursorA ? cursorA + X_SUFFIX : "-"));
    lines.push("Cursor B: " + (cursorB ? cursorB + X_SUFFIX : "-"));
    lines.push("Δt: " + (delta || "-"));
    const labels = document.querySelectorAll("#derived .label");
    const values = document.querySelectorAll("#derived .value");
    for (let index = 0; index < labels.length; index += 1) {
      const label = labels[index].textContent || "";
      const value = values[index] ? values[index].textContent : "";
      lines.push(label + ": " + value);
    }
    return lines;
  }

  function snapshotReport(testName, folder) {
    return ["Folder: " + folder, "File: " + (meta.filename || "")].concat(measurementLines(testName)).join("\n");
  }

  function wrapCaption(ctx, text, maxWidth) {
    const words = String(text || "").split(/\s+/).filter(Boolean);
    if (!words.length) return [""];
    const rows = [];
    let current = "";
    words.forEach(function (word) {
      const trial = current ? current + " " + word : word;
      if (ctx.measureText(trial).width <= maxWidth) {
        current = trial;
        return;
      }
      if (current) rows.push(current);
      if (ctx.measureText(word).width <= maxWidth) {
        current = word;
        return;
      }
      let chunk = "";
      for (let index = 0; index < word.length; index += 1) {
        const next = chunk + word.charAt(index);
        if (ctx.measureText(next).width > maxWidth && chunk) {
          rows.push(chunk);
          chunk = word.charAt(index);
        } else {
          chunk = next;
        }
      }
      current = chunk;
    });
    if (current) rows.push(current);
    return rows;
  }

  function capturePng(testName) {
    return Plotly.toImage(gd, {
      format: "png",
      width: Math.max(640, gd.clientWidth),
      height: Math.max(360, gd.clientHeight),
    }).then(function (url) {
      return new Promise(function (resolve, reject) {
        const image = new Image();
        image.onload = function () {
          const probe = document.createElement("canvas").getContext("2d");
          const font = "15px Consolas, 'Cascadia Mono', 'Segoe UI', sans-serif";
          probe.font = font;
          const maxWidth = Math.max(280, image.width - 28);
          const lines = [];
          measurementLines(testName).forEach(function (line) {
            wrapCaption(probe, line, maxWidth).forEach(function (row) { lines.push(row); });
          });
          const lineH = 20;
          const bandH = 16 + lines.length * lineH + 14;
          const board = document.createElement("canvas");
          board.width = image.width;
          board.height = image.height + bandH;
          const ctx = board.getContext("2d");
          ctx.fillStyle = "#0c0f14";
          ctx.fillRect(0, 0, board.width, bandH);
          ctx.fillStyle = "#3ee08f";
          ctx.fillRect(0, bandH - 3, board.width, 3);
          ctx.font = font;
          ctx.fillStyle = "#d5dde6";
          ctx.textBaseline = "top";
          lines.forEach(function (line, index) {
            ctx.fillText(line, 14, 12 + index * lineH);
          });
          ctx.drawImage(image, 0, bandH);
          if (canvas.width && canvas.height) ctx.drawImage(canvas, 0, bandH, image.width, image.height);
          resolve(board.toDataURL("image/png").split(",")[1]);
        };
        image.onerror = function () { reject(new Error("Could not draw the graph.")); };
        image.src = url;
      });
    });
  }

  function sampleLabel(index) {
    if (index < 0) return "-";
    return "#" + meta.originalIndex[index] + " at " + A.formatMs(times[index]);
  }

  function signalLabel(values, index) {
    if (index < 0) return "-";
    return A.formatNumber(values[index]);
  }

  function renderHorizontal() {
    const host = document.getElementById("h-block");
    host.replaceChildren();
    if (!state.showHorizontal || !state.h) return;
    addField(host, "Y cursor A", A.formatNumber(state.h.a));
    addField(host, "Y cursor B", A.formatNumber(state.h.b));
    addField(host, "Δ Y", A.formatNumber(Math.abs(state.h.b - state.h.a)));
    const remove = document.createElement("button");
    remove.type = "button";
    remove.textContent = "Delete horizontal cursors";
    remove.addEventListener("click", function () {
      state.h = null;
      state.showHorizontal = false;
      updateReadout();
      drawOverlay();
    });
    host.appendChild(remove);
  }

  function renderPairs() {
    const host = document.getElementById("pairs");
    host.replaceChildren();
    state.pairs.forEach(function (pair, index) {
      const row = document.createElement("div");
      row.className = "pair-row";
      const select = document.createElement("button");
      select.type = "button";
      select.textContent = "Pair " + (index + 1) + "  Δt " + A.formatMs(A.deltaTime(pair.a, pair.b));
      select.classList.toggle("active", index === state.active);
      select.addEventListener("click", function () {
        state.active = index;
        state.showVertical = true;
        updateReadout();
        drawOverlay();
      });
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "Delete";
      remove.addEventListener("click", function () { deletePair(index); });
      row.appendChild(select);
      row.appendChild(remove);
      host.appendChild(row);
    });
    const add = document.createElement("button");
    add.type = "button";
    add.textContent = "Add measurement pair";
    add.disabled = state.pairs.length >= MAX_PAIRS;
    add.addEventListener("click", function () {
      const span = state.view.x[1] - state.view.x[0] || 1;
      const shift = state.pairs.length * span * 0.04;
      addPair(state.view.x[0] + span * 0.25 + shift, state.view.x[0] + span * 0.7 + shift);
      setMode("cursors");
    });
    host.appendChild(add);
  }

  function addField(host, label, value) {
    const name = document.createElement("div");
    name.className = "label";
    name.textContent = label;
    const number = document.createElement("div");
    number.className = "value";
    number.textContent = value;
    if (label.indexOf("Δ ") === 0 && label.indexOf("(B - A)") > 0 && !document.getElementById("delta-signal")) {
      number.id = "delta-signal";
    }
    host.appendChild(name);
    host.appendChild(number);
  }

  function updateStatus() {
    if (!state.view) return;
    document.getElementById("file-label").textContent = meta.filename;
    document.getElementById("sample-count").textContent = meta.sampleCount + " samples";
    const dtick = A.majorDtick(state.view.x[1] - state.view.x[0]);
    document.getElementById("window-label").textContent =
      A.formatMs(state.view.x[0]) + " to " + A.formatMs(state.view.x[1]) + " · " + dtick + X_SUFFIX + "/div";
    let nearest = "";
    if (state.pointerInside && state.pointerX != null) {
      const index = A.nearestIndex(times, state.pointerX);
      if (index >= 0) {
        nearest = " · Nearest sample " + A.formatMs(times[index]) +
          signals.map(function (signal) {
            return " · " + signal.name + " " + A.formatNumber(signal.y[index]);
          }).join("");
      }
    }
    setStatusText(
      "Samples " + times.length + " unchanged · " +
      (state.snap ? "Snap to sample" : "Free cursor") + nearest
    );
  }

  function setStatusText(text) {
    const line = document.getElementById("status-text");
    if (line) line.textContent = text;
  }

  function updateScroller() {
    const full = meta.full.x1 - meta.full.x0 || 1;
    let left = (state.view.x[0] - meta.full.x0) / full;
    let width = (state.view.x[1] - state.view.x[0]) / full;
    width = Math.max(0.02, Math.min(1, width));
    left = Math.max(0, Math.min(1 - width, left));
    scrollerBar.style.left = (left * 100) + "%";
    scrollerBar.style.width = (width * 100) + "%";
    const fullLayout = gd._fullLayout;
    const xAxis = fullLayout && fullLayout.xaxis;
    const yAxis = fullLayout && fullLayout.yaxis;
    if (xAxis && yAxis && fullLayout.width) {
      const plotLeft = yAxis._offset || 0;
      const plotRight = fullLayout.width - ((xAxis._offset || 0) + (xAxis._length || 0));
      scroller.style.marginLeft = Math.max(0, plotLeft) + "px";
      scroller.style.marginRight = Math.max(8, plotRight) + "px";
    }
  }

  function showTip(point, moment) {
    const index = A.nearestIndex(times, moment);
    if (index < 0) {
      tip.style.display = "none";
      return;
    }
    tip.replaceChildren();
    const lines = ["Nearest recorded sample", A.formatMs(times[index])];
    signals.forEach(function (signal) {
      lines.push(signal.name + "  " + A.formatNumber(signal.y[index]));
    });
    lines.push("Pointer offset  " + A.formatMs(Math.abs(times[index] - moment)));
    lines.forEach(function (line) {
      const row = document.createElement("div");
      row.textContent = line;
      tip.appendChild(row);
    });
    tip.style.display = "block";
    const width = gd.clientWidth;
    const height = gd.clientHeight;
    let left = point.x + 14;
    let top = point.y + 14;
    if (left + 210 > width) left = point.x - 210;
    if (top + 90 > height) top = point.y - 90;
    tip.style.left = left + "px";
    tip.style.top = top + "px";
  }

  function drawOverlay() {
    const box = axisBox();
    const ctx = resizeCanvas();
    if (!ctx) return;
    ctx.clearRect(0, 0, canvas.clientWidth, canvas.clientHeight);
    if (!box) return;
    const rect = rectOf(box.x, box.y);
    signals.forEach(function (signal) {
      drawSamples(ctx, rect, box.y, displaySeries(signal), signal.color);
    });
    if (state.showHorizontal && state.h) {
      drawHorizontal(ctx, rect, box.y, state.h.a, "#5ce1e6", [2, 3]);
      drawHorizontal(ctx, rect, box.y, state.h.b, "#d56bff", [7, 3]);
    }
    if (state.showVertical) {
      state.pairs.forEach(function (pair, index) {
        const colors = PAIR_COLORS[index % PAIR_COLORS.length];
        drawVertical(ctx, rect, pair, colors, index === state.active, index);
      });
    }
    if (state.pointerInside && state.pointerX != null && !drag) {
      const x = xToPx(state.pointerX);
      ctx.save();
      ctx.strokeStyle = "rgba(214, 221, 230, 0.35)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(x, rect.top);
      ctx.lineTo(x, rect.top + rect.height);
      ctx.stroke();
      ctx.restore();
    }
  }

  function drawSamples(ctx, rect, yAxis, values, color) {
    const indices = A.samplesInWindow(times, state.view.x[0], state.view.x[1]);
    if (!indices.length || indices.length > 900) return;
    ctx.save();
    clipRect(ctx, rect);
    ctx.fillStyle = color;
    indices.forEach(function (index) {
      const value = values[index];
      if (typeof value !== "number" || !Number.isFinite(value)) return;
      ctx.beginPath();
      ctx.arc(xToPx(times[index]), yToPx(yAxis, value), 2.3, 0, Math.PI * 2);
      ctx.fill();
    });
    ctx.restore();
  }

  function drawVertical(ctx, rect, pair, colors, active, index) {
    const xA = xToPx(pair.a);
    const xB = xToPx(pair.b);
    const left = Math.min(xA, xB);
    const right = Math.max(xA, xB);
    ctx.save();
    clipRect(ctx, rect);
    const shadeLeft = Math.max(left, rect.left);
    const shadeRight = Math.min(right, rect.left + rect.width);
    if (shadeRight > shadeLeft) {
      ctx.fillStyle = active ? "rgba(255, 200, 87, 0.10)" : "rgba(255, 255, 255, 0.04)";
      ctx.fillRect(shadeLeft, rect.top, shadeRight - shadeLeft, rect.height);
    }
    strokeCursor(ctx, xA, rect, colors.a, []);
    strokeCursor(ctx, xB, rect, colors.b, [5, 4]);
    tag(ctx, xA, rect.top + 12, index === 0 ? "A" : "A" + (index + 1), colors.a);
    tag(ctx, xB, rect.top + 12, index === 0 ? "B" : "B" + (index + 1), colors.b);
    if (active) {
      bracket(ctx, xA, xB, rect.top + 28, "Δt " + A.formatMs(A.deltaTime(pair.a, pair.b)));
    }
    ctx.restore();
  }

  function strokeCursor(ctx, x, rect, color, dash) {
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.6;
    ctx.setLineDash(dash);
    ctx.beginPath();
    ctx.moveTo(x, rect.top);
    ctx.lineTo(x, rect.top + rect.height);
    ctx.stroke();
    ctx.restore();
  }

  function tag(ctx, x, y, text, color) {
    ctx.save();
    ctx.font = "12px Consolas, monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const width = ctx.measureText(text).width + 8;
    ctx.fillStyle = "rgba(12, 15, 20, 0.9)";
    ctx.fillRect(x - width / 2, y - 8, width, 16);
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
    ctx.restore();
  }

  function bracket(ctx, xA, xB, y, text) {
    const left = Math.min(xA, xB);
    const right = Math.max(xA, xB);
    if (right - left < 8) return;
    const mid = (left + right) / 2;
    ctx.save();
    ctx.strokeStyle = "#ffc857";
    ctx.fillStyle = "#ffc857";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(left, y);
    ctx.lineTo(right, y);
    ctx.moveTo(left, y - 4);
    ctx.lineTo(left, y + 4);
    ctx.moveTo(right, y - 4);
    ctx.lineTo(right, y + 4);
    ctx.stroke();
    ctx.font = "12px Consolas, monospace";
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    const width = ctx.measureText(text).width + 8;
    ctx.fillStyle = "rgba(12, 15, 20, 0.88)";
    ctx.fillRect(mid - width / 2, y - 16, width, 14);
    ctx.fillStyle = "#ffc857";
    ctx.fillText(text, mid, y - 3);
    ctx.restore();
  }

  function drawHorizontal(ctx, rect, yAxis, yValue, color, dash) {
    if (!Number.isFinite(yValue)) return;
    const y = yToPx(yAxis, yValue);
    ctx.save();
    clipRect(ctx, rect);
    ctx.strokeStyle = color;
    ctx.lineWidth = 1.5;
    ctx.setLineDash(dash);
    ctx.beginPath();
    ctx.moveTo(rect.left, y);
    ctx.lineTo(rect.left + rect.width, y);
    ctx.stroke();
    ctx.restore();
  }

  function clipRect(ctx, rect) {
    ctx.beginPath();
    ctx.rect(rect.left, rect.top, rect.width, rect.height);
    ctx.clip();
  }

  function resizeCanvas() {
    const rect = canvas.getBoundingClientRect();
    const ratio = window.devicePixelRatio || 1;
    const width = Math.max(1, Math.round(rect.width * ratio));
    const height = Math.max(1, Math.round(rect.height * ratio));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    return ctx;
  }

  function axisBox() {
    const layout = gd._fullLayout;
    if (!layout || !layout.xaxis || !layout.xaxis._length || !layout.yaxis || !layout.yaxis._length) return null;
    return { x: layout.xaxis, y: layout.yaxis };
  }

  function rectOf(xAxis, yAxis) {
    return {
      left: xAxis._offset,
      top: yAxis._offset,
      width: xAxis._length,
      height: yAxis._length,
    };
  }

  function xToPx(moment) {
    const axis = gd._fullLayout.xaxis;
    const span = axis.range[1] - axis.range[0];
    return axis._offset + axis._length * ((moment - axis.range[0]) / span);
  }

  function pxToX(pixel) {
    const axis = gd._fullLayout.xaxis;
    const span = axis.range[1] - axis.range[0];
    return axis.range[0] + ((pixel - axis._offset) / axis._length) * span;
  }

  function yToPx(axis, value) {
    const span = axis.range[1] - axis.range[0];
    const fractionAlong = (value - axis.range[0]) / span;
    return axis._offset + axis._length * (1 - fractionAlong);
  }

  function pxToY(axis, pixel) {
    const span = axis.range[1] - axis.range[0];
    const fractionAlong = 1 - ((pixel - axis._offset) / axis._length);
    return axis.range[0] + fractionAlong * span;
  }

  function localPoint(event) {
    const rect = gd.getBoundingClientRect();
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  }

  function insidePlot(point) {
    return plotAt(point.y) != null && insideX(point.x);
  }

  function insideX(pixel) {
    const axis = gd._fullLayout.xaxis;
    return pixel >= axis._offset && pixel <= axis._offset + axis._length;
  }

  function pxToY(pixelY) {
    const box = axisBox();
    if (!box || !state.view) return null;
    const axis = box.y;
    if (pixelY < axis._offset || pixelY > axis._offset + axis._length) return null;
    const fraction = (pixelY - axis._offset) / Math.max(axis._length, 1);
    return state.view.y[1] + fraction * (state.view.y[0] - state.view.y[1]);
  }

  function plotAt(pixelY) {
    const box = axisBox();
    if (!box) return null;
    const axis = box.y;
    if (pixelY >= axis._offset && pixelY <= axis._offset + axis._length) return 0;
    return null;
  }

  function hitVertical(pixelX, pixelY) {
    const box = axisBox();
    if (!box) return null;
    const top = box.y._offset;
    const bottom = box.y._offset + box.y._length;
    if (pixelY < top - 6 || pixelY > bottom + 6) return null;
    let best = null;
    let bestDistance = 8;
    state.pairs.forEach(function (pair, index) {
      ["a", "b"].forEach(function (end) {
        const distance = Math.abs(pixelX - xToPx(pair[end]));
        if (distance <= bestDistance) {
          bestDistance = distance;
          best = { index: index, end: end };
        }
      });
    });
    return best;
  }

  function hitHorizontal(pixelX, pixelY) {
    const box = axisBox();
    if (!box || !state.h || !insideX(pixelX)) return null;
    if (pixelY < box.y._offset - 6 || pixelY > box.y._offset + box.y._length + 6) return null;
    let best = null;
    let bestDistance = 8;
    ["a", "b"].forEach(function (end) {
      const distance = Math.abs(pixelY - yToPx(box.y, state.h[end]));
      if (distance <= bestDistance) {
        bestDistance = distance;
        best = { end: end };
      }
    });
    return best;
  }

  function exportMeasurements() {
    if (!state.pairs.length && !state.h) {
      setStatusText("No measurements to export.");
      return;
    }
    const header = [
      "section", "pair", "cursor", "time_ms", "nearest_index", "nearest_time_ms",
    ].concat(signals.map(function (signal) { return "nearest_" + signal.name; }))
      .concat(["delta_time_ms"])
      .concat(signals.map(function (signal) { return "delta_" + signal.name; }))
      .concat(["cursor_y"]);
    const rows = [header];
    state.pairs.forEach(function (pair, index) {
      const indexA = A.nearestIndex(times, pair.a);
      const indexB = A.nearestIndex(times, pair.b);
      const dt = A.deltaTime(pair.a, pair.b);
      const deltas = signals.map(function (signal) { return A.deltaSignal(signal.y, indexA, indexB); });
      rows.push(measurementRow("vertical", index + 1, "A", pair.a, indexA, "", dt, deltas));
      rows.push(measurementRow("vertical", index + 1, "B", pair.b, indexB, "", dt, deltas));
      rows.push(measurementRow("vertical", index + 1, "delta", "", -1, "", dt, deltas));
    });
    if (state.h) {
      rows.push(blankMeasurement("Y A", state.h.a));
      rows.push(blankMeasurement("Y B", state.h.b));
    }
    download("measurements.csv", toCsv(rows));
    setStatusText("Exported measurements.csv. Original samples were not modified.");
  }

  function measurementRow(section, pair, cursor, time, index, cursorY, dt, deltas) {
    const nearest = signals.map(function (signal) {
      return index < 0 ? "" : csvNumber(signal.y[index]);
    });
    return [
      section,
      pair,
      cursor,
      csvNumber(time),
      index < 0 ? "" : meta.originalIndex[index],
      index < 0 ? "" : csvNumber(times[index]),
    ].concat(nearest).concat([csvNumber(dt)]).concat(deltas.map(csvNumber)).concat([cursorY]);
  }

  function blankMeasurement(label, cursorY) {
    const width = 8 + signals.length * 2;
    const row = new Array(width).fill("");
    row[0] = "horizontal";
    row[2] = label;
    row[width - 1] = csvNumber(cursorY);
    return row;
  }

  function exportWindow() {
    const indices = A.samplesInWindow(times, state.view.x[0], state.view.x[1]);
    const rows = [["original_index", "elapsed_ms", meta.timeName].concat(signals.map(function (signal) {
      return signal.name;
    }))];
    indices.forEach(function (index) {
      rows.push([
        meta.originalIndex[index],
        csvNumber(times[index]),
        csvNumber(meta.originalTime[index]),
      ].concat(signals.map(function (signal) { return csvNumber(signal.y[index]); })));
    });
    download("window.csv", toCsv(rows));
    setStatusText("Exported " + indices.length + " original samples in the visible time window.");
  }

  function csvNumber(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "";
    return String(value);
  }

  function toCsv(rows) {
    return rows.map(function (row) {
      return row.map(csvCell).join(",");
    }).join("\n");
  }

  function csvCell(value) {
    const text = value == null ? "" : String(value);
    if (/[",\n]/.test(text)) return '"' + text.replace(/"/g, '""') + '"';
    return text;
  }

  function download(name, text) {
    const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = name;
    link.click();
    setTimeout(function () { URL.revokeObjectURL(link.href); }, 1000);
  }

  if (!A || typeof Plotly === "undefined") {
    document.getElementById("boot").textContent = "The waveform viewer failed to load its libraries.";
    return;
  }
  window.addEventListener("error", function (event) {
    const status = document.getElementById("status-text");
    if (status && event.message) status.textContent = "Error: " + event.message;
  });
  boot();
})();
