"use strict";


const assert = require("node:assert/strict");
const scheduler = require("./github_scheduler");
const { isWithinVietnamScanWindow, latestCompletedJob } = scheduler;


async function testExternalScanWorkflowsBlockDuplicateDispatch() {
  const requestedWorkflows = [];
  const dispatches = [];
  const now = new Date().toISOString();
  const github = {
    rest: {
      actions: {
        listWorkflowRuns: async ({workflow_id}) => {
          requestedWorkflows.push(workflow_id);
          if (workflow_id === "recovery_scan_once.yml") {
            return {data: {workflow_runs: [{
              id: 9001, run_number: 7, created_at: now, sourceWorkflow: workflow_id
            }]}};
          }
          return {data: {workflow_runs: []}};
        },
        listJobsForWorkflowRun: async ({run_id}) => ({
          data: {jobs: run_id === 9001 ? [{
            name: "recovery-scan", status: "in_progress", started_at: now,
            conclusion: null
          }] : []}
        }),
        cancelWorkflowRun: async () => { throw new Error("Active recovery must not be cancelled"); },
        createWorkflowDispatch: async args => { dispatches.push(args); }
      }
    }
  };
  const summary = {
    addHeading() { return this; },
    addTable() { return this; },
    async write() { return this; }
  };
  const core = {summary, info() {}, warning() {}};
  await scheduler({github, context: {repo: {owner: "test", repo: "repo"}, runId: 1}, core});
  assert.deepEqual(
    requestedWorkflows.sort(),
    ["auto_scan.yml", "priority_backup.yml", "recovery_scan_once.yml"].sort(),
    "The watchdog must inspect every workflow that shares the scanner lock"
  );
  assert.equal(dispatches.length, 0, "An active recovery scan must block a duplicate auto scan");
}

async function testSkippedJobsDoNotResetGlobalCooldown() {
  const now = Date.now();
  const dispatches = [];
  const runs = [
    {id: 9002, run_number: 20, created_at: new Date(now - 6 * 60_000).toISOString()},
    {id: 9003, run_number: 19, created_at: new Date(now - 20 * 60_000).toISOString()}
  ];
  const jobsByRun = {
    9002: [
      {name: "priority-scan", status: "completed",
       completed_at: new Date(now - 6 * 60_000).toISOString(), conclusion: "success"},
      {name: "scan", status: "completed",
       completed_at: new Date(now - 4 * 60_000).toISOString(), conclusion: "skipped"}
    ],
    9003: [
      {name: "scan", status: "completed",
       completed_at: new Date(now - 20 * 60_000).toISOString(), conclusion: "success"}
    ]
  };
  const github = {
    rest: {
      actions: {
        listWorkflowRuns: async ({workflow_id}) => ({
          data: {workflow_runs: workflow_id === "auto_scan.yml" ? runs : []}
        }),
        listJobsForWorkflowRun: async ({run_id}) => ({data: {jobs: jobsByRun[run_id] || []}}),
        cancelWorkflowRun: async () => { throw new Error("No scan should be cancelled"); },
        createWorkflowDispatch: async args => { dispatches.push(args); }
      }
    }
  };
  const summary = {
    addHeading() { return this; },
    addTable() { return this; },
    async write() { return this; }
  };
  const core = {summary, info() {}, warning() {}};
  await scheduler({
    github,
    context: {repo: {owner: "test", repo: "repo"}, runId: 1},
    core
  });
  assert.equal(dispatches.length, 1,
    "A skipped full-scan placeholder must not postpone a due priority scan");
  assert.equal(dispatches[0].inputs.profile, "priority_only");
}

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

async function runSchedulerTests() {
  await testExternalScanWorkflowsBlockDuplicateDispatch();
  await testSkippedJobsDoNotResetGlobalCooldown();
  console.log("GitHub scheduler time-window, cadence, cross-workflow lock and skipped-job cooldown tests passed.");
}

runSchedulerTests().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
