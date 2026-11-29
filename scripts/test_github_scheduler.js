"use strict";

const assert = require("node:assert/strict");
const { isWithinVietnamScanWindow } = require("./github_scheduler");

const cases = [
  ["2026-11-29T22:59:00Z", false], // 05:59 Vietnam
  ["2026-11-29T23:00:00Z", true],  // 06:00 Vietnam
  ["2026-11-29T16:59:00Z", true],  // 23:59 Vietnam
  ["2026-11-29T17:00:00Z", false] // 00:00 Vietnam
];

for (const [utc, expected] of cases) {
  assert.equal(
    isWithinVietnamScanWindow(Date.parse(utc)),
    expected,
    `Unexpected scan-window result for ${utc}`
  );
}

assert.equal(isWithinVietnamScanWindow(Number.NaN), false);
console.log("GitHub scheduler Vietnam time-window tests passed.");
