const assert = require("assert");
const A = require("../visualization/analysis.js");

assert.strictEqual(A.deltaTime(2.5, 5.75), 3.25);
assert.strictEqual(A.deltaTime(5.75, 2.5), 3.25);
assert.strictEqual(A.formatMs(A.deltaTime(2.5, 5.75)), "3.250 ms");
assert.strictEqual(A.formatMs(2.5), "2.500 ms");
assert.strictEqual(A.formatMs(5.75), "5.750 ms");
assert.strictEqual(A.formatMs(2.375), "2.375 ms");

const times = [0, 2.375, 2.5, 5.75];
const flow = [8, 9.25, 10, 16];
const before = times.slice();
assert.strictEqual(A.nearestIndex(times, 2.4), 1);
assert.strictEqual(A.nearestIndex(times, 2.4375), 1);
assert.strictEqual(A.nearestIndex(times, 5.75), 3);
assert.strictEqual(A.deltaSignal(flow, 2, 3), 6);
assert.strictEqual(A.deltaSignal([1, null], 0, 1), null);
assert.deepStrictEqual(A.samplesInWindow(times, 2, 3), [1, 2]);
assert.deepStrictEqual(A.samplesInWindow(times, 2.4, 2.4), []);
assert.deepStrictEqual(times, before);
assert.strictEqual(A.majorDtick(20), 1);
assert.strictEqual(A.majorDtick(5), 1);
assert.strictEqual(A.majorDtick(100), 10);
assert.strictEqual(A.deltaTime(2.4, 5.75), 3.35);

console.log("analysis.js checks passed");
