"use strict";

const assert = require("node:assert/strict");
const { isWithinVietnamScanWindow, latestCompletedJob } = require("./github_scheduler");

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

const cadenceJobs = [
  { profile: "full", job: { completed_at: "2026-11-29T10:00:00Z", conclusion: "success" } },
  // A priority-only workflow creates a skipped full-scan job. It must not
  // reset the 30-minute full-scan clock.
  { profile: "full", job: { completed_at: "2026-11-29T10:05:00Z", conclusion: "skipped" } },
  { profile: "priority", job: { completed_at: "2026-11-29T10:10:00Z", conclusion: "success" } },
  // A full-only workflow creates a skipped priority job. It must not
  // reset the 5-minute priority-scan clock.
  { profile: "priority", job: { completed_at: "2026-11-29T10:05:00Z", conclusion: "skipped" } },
  // Failed real attempts still count as attempts so the retry cooldown applies.
  { profile: "full", job: { completed_at: "2026-11-29T10:15:00Z", conclusion: "failure" } }
];

assert.equal(
  latestCompletedJob(cadenceJobs, "full").job.completed_at,
  "2026-11-29T10:15:00Z",
  "A failed full scan is a real attempt, but a skipped job must be ignored"
);
assert.equal(
  latestCompletedJob(cadenceJobs, "priority").job.completed_at,
  "2026-11-29T10:10:00Z",
  "A skipped priority job must not reset the priority cadence"
);

console.log("GitHub scheduler time-window and skipped-job cadence tests passed.");
