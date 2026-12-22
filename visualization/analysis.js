/* Measurement and axis helpers. Keep the results aligned with core/measurements.py and axis_configuration.py. */
(function (root, factory) {
  const api = factory();
  if (typeof module === "object" && module.exports) {
    module.exports = api;
  }
  root.STM32Analysis = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  function deltaTime(timeA, timeB) {
    return Math.abs(timeB - timeA);
  }

  function nearestIndex(times, moment) {
    const count = times.length;
    if (!count || !Number.isFinite(moment)) return -1;
    let lo = 0;
    let hi = count - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (times[mid] < moment) lo = mid + 1;
      else hi = mid;
    }
    if (lo === 0) return 0;
    const previous = lo - 1;
    const previousDistance = Math.abs(times[previous] - moment);
    const nextDistance = Math.abs(times[lo] - moment);
    return previousDistance <= nextDistance ? previous : lo;
  }

  function deltaSignal(values, indexA, indexB) {
    if (indexA < 0 || indexB < 0 || indexA >= values.length || indexB >= values.length) return null;
    const left = values[indexA];
    const right = values[indexB];
    if (typeof left !== "number" || typeof right !== "number") return null;
    if (!Number.isFinite(left) || !Number.isFinite(right)) return null;
    return right - left;
  }

  // X unit shown after every X value. "ms" for time; "" when X is sample number or another column.
  let xUnit = "ms";

  function setXUnit(unit) {
    xUnit = typeof unit === "string" ? unit : "ms";
  }

  function formatMs(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "-";
    const trimmed = value.toFixed(6).replace(/0+$/, "").replace(/\.$/, "");
    const dot = trimmed.indexOf(".");
    const decimals = dot === -1 ? 0 : trimmed.length - dot - 1;
    const body = decimals >= 3 ? trimmed : value.toFixed(3);
    return xUnit ? body + " " + xUnit : body;
  }

  function formatNumber(value) {
    if (typeof value !== "number" || !Number.isFinite(value)) return "-";
    const trimmed = value.toFixed(6).replace(/0+$/, "").replace(/\.$/, "");
    return trimmed === "-0" ? "0" : trimmed;
  }

  function majorDtick(spanMs) {
    const span = Math.abs(spanMs);
    if (span <= 0.3) return 0.01;
    if (span <= 1.2) return 0.05;
    if (span <= 3) return 0.1;
    if (span <= 40) return 1;
    const rough = span / 10;
    const magnitude = 10 ** Math.floor(Math.log10(rough));
    const residual = rough / magnitude;
    let nice = 10;
    if (residual <= 1) nice = 1;
    else if (residual <= 2) nice = 2;
    else if (residual <= 5) nice = 5;
    return nice * magnitude;
  }

  function tickFormat(dtick) {
    if (dtick >= 1) return ".0f";
    if (dtick >= 0.1) return ".1f";
    return ".3f";
  }

  function lowerBound(times, moment) {
    let lo = 0;
    let hi = times.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (times[mid] < moment) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  function upperBound(times, moment) {
    let lo = 0;
    let hi = times.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (times[mid] <= moment) lo = mid + 1;
      else hi = mid;
    }
    return lo;
  }

  function samplesInWindow(times, x0, x1) {
    const lo = Math.min(x0, x1);
    const hi = Math.max(x0, x1);
    const start = lowerBound(times, lo);
    const end = upperBound(times, hi);
    const indices = [];
    for (let index = start; index < end; index += 1) indices.push(index);
    return indices;
  }

  function yLimits(times, values, x0, x1) {
    const indices = samplesInWindow(times, x0, x1);
    let lo = Infinity;
    let hi = -Infinity;
    for (let cursor = 0; cursor < indices.length; cursor += 1) {
      const value = values[indices[cursor]];
      if (typeof value !== "number" || !Number.isFinite(value)) continue;
      if (value < lo) lo = value;
      if (value > hi) hi = value;
    }
    if (!Number.isFinite(lo) || !Number.isFinite(hi)) return null;
    if (lo === hi) return [lo - 1, hi + 1];
    const pad = (hi - lo) * 0.08;
    return [lo - pad, hi + pad];
  }

  return {
    deltaTime: deltaTime,
    nearestIndex: nearestIndex,
    deltaSignal: deltaSignal,
    formatMs: formatMs,
    setXUnit: setXUnit,
    formatNumber: formatNumber,
    majorDtick: majorDtick,
    tickFormat: tickFormat,
    samplesInWindow: samplesInWindow,
    yLimits: yLimits,
  };
});
