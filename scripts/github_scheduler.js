"use strict";

/**
 * GitHub-only scheduler controller.
 * The workflow invokes this module every five minutes; this module never uses
 * Google Apps Script or Google Sheets to decide when a scan should run.
 */
function latestCompletedJob(scanJobs, profile) {
  return scanJobs
    .filter(row => row.profile === profile &&
      row.job.completed_at &&
      row.job.conclusion !== "skipped")
    .sort((a, b) => Date.parse(b.job.completed_at) - Date.parse(a.job.completed_at))[0] || null;
}

function isWithinVietnamScanWindow(value = Date.now()) {
  const timestamp = value instanceof Date ? value.getTime() : Number(value);
  if (!Number.isFinite(timestamp)) return false;
  const vietnamHour = new Date(timestamp + 7 * 60 * 60 * 1000).getUTCHours();
  return vietnamHour >= 6 && vietnamHour < 24;
}

module.exports = async function runScheduler({ github, context, core }) {
  const { owner, repo } = context.repo;
  // All scan workflows share the same scanner concurrency lock. Inspect
  // every one so a recovery/backup run cannot be invisible to this controller.
  const workflowIds = ["auto_scan.yml", "priority_backup.yml", "recovery_scan_once.yml"];
  const workflowResponses = await Promise.all(workflowIds.map(async workflowId => {
    const response = await github.rest.actions.listWorkflowRuns({
      owner, repo, workflow_id: workflowId, branch: "main", per_page: 15
    });
    return response.data.workflow_runs.map(run => ({...run, sourceWorkflow: workflowId}));
  }));
  const runs = workflowResponses.flat()
    .filter(run => run.id !== context.runId)
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    .slice(0, 45);
  
  // One GitHub controller owns both schedules. It never dispatches
  // while any scan job is queued/running, and measures cooldown from
  // the job's completed_at timestamp (not the dispatch/start time).
  const jobResults = await Promise.all(runs.map(async run => {
    const result = await github.rest.actions.listJobsForWorkflowRun({
      owner, repo, run_id: run.id, per_page: 30
    });
    return { run, jobs: result.data.jobs };
  }));
  
  const scanJobs = [];
  for (const entry of jobResults) {
    for (const job of entry.jobs) {
      if (job.name === "priority-scan" || job.name === "scan") {
        scanJobs.push({
          run: entry.run,
          job,
          profile: job.name === "priority-scan" ? "priority" : "full"
        });
      } else if (entry.run.sourceWorkflow === "priority_backup.yml" &&
                 /priority[- ]backup/i.test(job.name)) {
        scanJobs.push({run: entry.run, job, profile: "priority-backup"});
      } else if (entry.run.sourceWorkflow === "recovery_scan_once.yml" &&
                 /recovery[- ]scan/i.test(job.name)) {
        scanJobs.push({run: entry.run, job, profile: "recovery"});
      }
    }
  }
  
  const now = Date.now();
  const vietnamNow = new Date(now + 7 * 60 * 60 * 1000);
  const vietnamClock = `${String(vietnamNow.getUTCHours()).padStart(2, "0")}:${String(vietnamNow.getUTCMinutes()).padStart(2, "0")}`;
  const inScanWindow = isWithinVietnamScanWindow(now);
  const activeJobs = scanJobs.filter(({ job }) =>
    ["queued", "pending", "in_progress"].includes(job.status)
  );
  // A new workflow_dispatch or scheduled run can be queued before GitHub has
  // created its jobs. Previously we saw zero active jobs in this window and
  // dispatched a duplicate run. Guard at workflow level as well.
  const activeRunsWithoutJobs = runs.filter(run =>
    ["queued", "requested", "waiting", "pending", "in_progress"].includes(run.status) &&
    !activeJobs.some(({run: candidate}) => candidate.id === run.id)
  );
  const stale = activeJobs.find(({ run, job, profile }) => {
    // External recovery/backup workflows have their own hard timeout and are
    // not cancelled by the cadence controller while legitimately in progress.
    if (profile !== "priority" && profile !== "full") return false;
    // A full job can legitimately be queued after the priority job finishes.
    // Workflow creation time is not the queued job's age. Do not cancel
    // such a run on an invented queue duration; GitHub owns the runner queue.
    if (job.status !== "in_progress") return false;
    const reference = job.started_at;
    const age = (now - Date.parse(reference)) / 60000;
    // Allow the workflow's own timeout and cleanup to complete first.
    const limit = profile === "priority" ? 20 : 50;
    return Number.isFinite(age) && age > limit;
  });
  
  let action = "WAIT_ACTIVE";
  let reason = "";
  let dispatchedProfile = "";
  let priorityAge = null;
  let fullAge = null;
  if (stale) {
    await github.rest.actions.cancelWorkflowRun({
      owner, repo, run_id: stale.run.id
    });
    action = "CANCEL_STALE";
    reason = `Cancelled stale ${stale.profile} run #${stale.run.run_number}; re-evaluate on next controller tick`;
    core.warning(reason);
  } else if (activeRunsWithoutJobs.length) {
    const active = activeRunsWithoutJobs[0];
    action = "WAIT_ACTIVE";
    reason = `Workflow ${active.sourceWorkflow} #${active.run_number} is ${active.status} before job creation; no duplicate dispatch`;
    core.info(reason);
  } else if (activeJobs.length) {
    const active = activeJobs[0];
    action = "WAIT_ACTIVE";
    reason = `${active.profile} run #${active.run.run_number} is ${active.job.status}; no duplicate dispatch`;
    core.info(reason);
  } else {
    const latestCompleted = profile => latestCompletedJob(scanJobs, profile);
  
    const priorityLast = latestCompletedJob(scanJobs.map(row => row.profile === "priority-backup" ? {...row, profile:"priority"} : row), "priority");
    const fullLast = latestCompleted("full");
    priorityAge = priorityLast ? (now - Date.parse(priorityLast.job.completed_at)) / 60000 : Number.POSITIVE_INFINITY;
    fullAge = fullLast ? (now - Date.parse(fullLast.job.completed_at)) / 60000 : Number.POSITIVE_INFINITY;
    // Priority repeats no sooner than 5 minutes after completion.
    // Full retains its 30-minute cadence; after a failed full scan,
    // retry after a 5-minute post-completion cooldown.
    const priorityDue = priorityAge >= 5;
    const fullRetryDue = Boolean(fullLast && fullLast.job.conclusion !== "success" && fullAge >= 5);
    const fullDue = fullAge >= 30;
    const latestAnyCompleted = scanJobs
      // A skipped matrix/job placeholder is not a scan attempt and must not
      // reset the global post-completion cooldown.
      .filter(row => row.job.completed_at && row.job.conclusion !== "skipped")
      .sort((a, b) => Date.parse(b.job.completed_at) - Date.parse(a.job.completed_at))[0] || null;
    const globalCooldownAge = latestAnyCompleted
      ? (now - Date.parse(latestAnyCompleted.job.completed_at)) / 60000
      : Number.POSITIVE_INFINITY;
  
    if (!inScanWindow) {
      action = "OUTSIDE_SCAN_WINDOW";
      reason = `Giờ Việt Nam ${vietnamClock}; chỉ quét trong khung 06:00–24:00.`;
    } else if (globalCooldownAge < 5) {
      action = "POST_COMPLETION_COOLDOWN";
      reason = `Last scan completed ${Math.round(globalCooldownAge)}m ago; wait until 5 minutes after completion`;
    } else if (fullDue) {
      dispatchedProfile = "full";
      action = "DISPATCH_FULL";
      reason = `30-minute full-scan cadence reached; last full completion: ${Number.isFinite(fullAge) ? Math.round(fullAge) + "m ago" : "not found"}`;
    } else if (fullRetryDue) {
      dispatchedProfile = "full";
      action = "DISPATCH_FULL";
      reason = `Retrying failed full scan after cooldown; last full completion: ${Math.round(fullAge)}m ago`;
    } else if (priorityDue) {
      dispatchedProfile = "priority_only";
      action = "DISPATCH_PRIORITY";
      reason = `No active scan; last priority completion: ${Number.isFinite(priorityAge) ? Math.round(priorityAge) + "m ago" : "not found"}`;
    } else {
      action = "COOLDOWN";
      reason = `Priority completed ${Math.round(priorityAge)}m ago; full completed ${Math.round(fullAge)}m ago`;
    }
  
    if (dispatchedProfile) {
      await github.rest.actions.createWorkflowDispatch({
        owner, repo, workflow_id: "auto_scan.yml", ref: "main",
        inputs: { profile: dispatchedProfile }
      });
      core.info(`GitHub accepted ${dispatchedProfile}; next controller tick verifies job creation.`);
    }
  }
  
  await core.summary
    .addHeading("Trạm Tin Tức – Bộ điều phối GitHub")
    .addTable([
      [{data: "Thông tin", header: true}, {data: "Giá trị", header: true}],
      ["Hành động", action],
      ["Lý do", reason],
      ["Giờ Việt Nam", vietnamClock],
      ["Trong khung giờ quét", inScanWindow ? "Có" : "Không"],
      ["Lượt được gửi", dispatchedProfile || "Không gửi lệnh"],
      ["Tuổi lượt ưu tiên (phút)", Number.isFinite(priorityAge) ? String(Math.round(priorityAge)) : "Chưa có"],
      ["Tuổi lượt toàn bộ (phút)", Number.isFinite(fullAge) ? String(Math.round(fullAge)) : "Chưa có"],
      ["Job đang hoạt động", String(activeJobs.length)],
      ["Workflow đang chờ tạo job", String(activeRunsWithoutJobs.length)]
    ])
    .write();
  core.info(`Scheduler decision: ${action}. ${reason}`);
};

module.exports.isWithinVietnamScanWindow = isWithinVietnamScanWindow;
module.exports.latestCompletedJob = latestCompletedJob;
