"use strict";

/**
 * GitHub-only scheduler controller.
 * The workflow invokes this module every five minutes; this module never uses
 * Google Apps Script or Google Sheets to decide when a scan should run.
 */
// A successful job can be a deliberate no-op if the queued cron starts
// outside the real Vietnam window. Do not let it reset scan cadence. A failed
// setup is still a real failed attempt, and old jobs without this gate retain
// their existing behavior.
function isScanAttempt(job) {
  if (job.conclusion === "skipped") return false;
  const steps = Array.isArray(job.steps) ? job.steps : [];
  if (job.conclusion !== "success" ||
      !steps.some(step => step.name === "Check Vietnam scan window before setup")) return true;
  const scanner = steps.find(step => [
    "Run non-priority source scanner", "Run priority-source scanner",
    "Run priority sources only", "Run full live scan and send results to Google Sheets"
  ].includes(step.name));
  return !scanner || scanner.conclusion !== "skipped";
}

function latestCompletedJob(scanJobs, profile) {
  return scanJobs
    .filter(row => row.profile === profile &&
      row.job.completed_at &&
      isScanAttempt(row.job))
    .sort((a, b) => Date.parse(b.job.completed_at) - Date.parse(a.job.completed_at))[0] || null;
}

function isWithinVietnamScanWindow(value = Date.now()) {
  const timestamp = value instanceof Date ? value.getTime() : Number(value);
  if (!Number.isFinite(timestamp)) return false;
  const vietnamHour = new Date(timestamp + 7 * 60 * 60 * 1000).getUTCHours();
  return vietnamHour >= 6 && vietnamHour < 24;
}


// Count only 06:00–24:00 Vietnam operating minutes, not overnight idle time.
function scanMinutesBetween(from, to) {
  const workMinutes = value => {
    const local = value / 60000 + 420;
    const day = Math.floor(local / 1440);
    return day * 1080 + Math.max(0, Math.min(1080, local - day * 1440 - 360));
  };
  return Math.max(0, workMinutes(to) - workMinutes(from));
}

// Distinguish morning workflow creation from the actual scanner step start.
// A skipped gate or setup-only job is not evidence the 06:00 scan resumed.
// The job list is bounded; make an opening-delay warning only within the
// first operating hour, and label timestamps as observed, not exhaustive.
function openingScanHealth(scanJobs, now, latestReportAt = null) {
  const local = new Date(now + 420 * 60_000);
  const opening = Date.UTC(local.getUTCFullYear(),local.getUTCMonth(),local.getUTCDate(),6)-420*60_000;
  const elapsed = (now-opening)/60000;
  if (!isWithinVietnamScanWindow(now) || !Number.isFinite(elapsed)) return {rows:[], warnings:[]};
  const names = new Set([
    "Run non-priority source scanner", "Run priority-source scanner",
    "Run priority sources only", "Run full live scan and send results to Google Sheets"
  ]);
  const starts=[];
  for (const row of scanJobs || []) {
    const job=row.job || {};
    if (!["priority","priority-backup","full","recovery"].includes(row.profile)) continue;
    for (const step of Array.isArray(job.steps)?job.steps:[]) {
      if (!names.has(step.name) || step.conclusion==="skipped" || !["completed","in_progress"].includes(step.status)) continue;
      const start=Date.parse(step.started_at);
      if (Number.isFinite(start) && opening<=start && start<=now) {
        const workflowCreated=Date.parse(row.run?.created_at);
        starts.push({start,created:Number.isFinite(workflowCreated) && workflowCreated<=start?workflowCreated:null});
      }
    }
  }
  starts.sort((a,b)=>a.start-b.start);
  const first=starts.length?starts[0].start:null;
  const firstCreated=starts.length?starts[0].created:null;
  const minutes=first===null?null:Math.round((first-opening)/60000);
  const rows=[
    ["Lượt khởi động sáng (UTC, quan sát)",first===null?"Chưa thấy bước quét thực sự":new Date(first).toISOString()],
    ["Lúc tạo workflow tương ứng (UTC, quan sát)",firstCreated===null?"Chưa ghi nhận":new Date(firstCreated).toISOString()],
    ["Phút từ 06:00 đến bước quét quan sát",minutes===null?"Chưa đo được":String(minutes)]
  ];
  const warnings=[];
  const reportValid=Number.isFinite(latestReportAt) && latestReportAt<=now;
  const reportSinceOpening=reportValid && latestReportAt>=opening;
  // Later in the day bounded job history alone cannot prove a missing first
  // start. However, a real last report still before opening corroborates the
  // missing job evidence; do not silently lose that warning at 07:00.
  if (elapsed>15 && first===null && !reportSinceOpening &&
      (elapsed<=60 || reportValid)) {
    warnings.push("Đã qua "+Math.floor(elapsed)+" phút từ 06:00 nhưng chưa thấy bước quét thực sự trong danh sách job"+
      (reportValid ? " và báo cáo gần nhất vẫn trước 06:00" : "")+
      "; kiểm tra lịch GitHub/runner.");
  } else if (elapsed<=60 && elapsed>15 && first!==null && (first-opening)/60000>15) {
    warnings.push("Bước quét sáng sớm nhất quan sát được khởi động sau "+minutes+" phút; vượt mục tiêu 15 phút. Chưa phải bằng chứng mất văn bản.");
  }
  return {rows,warnings};
}

// A priority-only report cannot prove the broader source lane is current.
function laneDataHealth(ordered, now) {
  if (!ordered.some(row => ["full", "remaining", "priority"].includes(row.scan_profile))) return {rows: [], warnings: []};
  const rows = [], warnings = [];
  const auditedReports = new Set();
  for (const [name, profiles, threshold] of [
    ["Ưu tiên", ["priority", "full"], 30],
    ["Nguồn còn lại", ["remaining", "full"], 60]
  ]) {
    const report = ordered.find(row => profiles.includes(row.scan_profile));
    if (!report) {
      rows.push(["Báo cáo riêng: " + name, "Chưa ghi nhận"]);
      warnings.push("Chưa có báo cáo dữ liệu riêng cho nhóm " + name + "; không suy từ nhóm khác.");
      continue;
    }
    const age = scanMinutesBetween(Date.parse(report.finished_at), now);
    rows.push(["Báo cáo riêng: " + name, report.finished_at + " (" + Math.round(age) + " phút quét)"]);
    if (age > threshold) warnings.push("Báo cáo nhóm " + name + " đã cũ hơn " + threshold + " phút trong khung quét; chưa xác nhận độ phủ hiện tại.");
    // A full report applies to both schedules, but its aggregate source
    // metrics must not be presented as two independent lane counts.
    if (auditedReports.has(report)) continue;
    auditedReports.add(report);
    const scope = report.scan_profile === "full" ? "Toàn bộ (full)" : name;
    const sourceCounts = report.source_outcome_audit?.counts;
    const needsReview = sourceCounts?.coverage_warnings;
    const pendingFiles = sourceCounts?.attachments_pending;
    const count = v => Number.isInteger(v) && v >= 0 ? String(v) : "Chưa ghi nhận";
    rows.push(["Nguồn cần đối chiếu: " + scope, count(needsReview)]);
    rows.push(["Mục tệp chưa xác minh: " + scope, count(pendingFiles)]);
    if (Number.isInteger(needsReview) && needsReview > 0)
      warnings.push("Nhóm " + scope + ": " + needsReview + " nguồn cần đối chiếu độ phủ; chưa phải số văn bản bị bỏ sót.");
    if (Number.isInteger(pendingFiles) && pendingFiles > 0)
      warnings.push("Nhóm " + scope + ": " + pendingFiles + " mục tệp chưa xác minh; chưa phải số PDF tồn duy nhất.");
  }
  return {rows, warnings};
}

// Receipt counts in reference samples are evidence strength, NOT a global
// synchronization success rate. Fail closed on inconsistent arithmetic.
function receiptSampleRows(label, evidence) {
  const keys = ["sample_size","recorded_exact_receipt","memory_without_exact_receipt","pending_without_memory","unaccounted"];
  if (!evidence || !keys.every(k => Number.isInteger(evidence[k]) && evidence[k] >= 0)
      || keys.slice(1).reduce((sum,k)=>sum+evidence[k],0) !== evidence.sample_size)
    return [[label, "Chưa có số liệu biên nhận hợp lệ"]];
  const n = evidence.sample_size;
  if (!n) return [[label, "Không có mẫu; chưa đo được"]];
  return [
    [label + " (có biên nhận chính xác)", evidence.recorded_exact_receipt + "/" + n + " (" + (100*evidence.recorded_exact_receipt/n).toFixed(1) + "%)"],
    [label + " (bộ nhớ / chờ / chưa đối chiếu)", evidence.memory_without_exact_receipt + " / " + evidence.pending_without_memory + " / " + evidence.unaccounted]
  ];
}

// Read-only data health: GitHub job success alone cannot prove Sheets delivery.
// These values are recorded by quet_vb.py from scanner and receiver receipts.
function summarizeDataHealth(history, now = Date.now()) {
  const ordered = Array.isArray(history) ? history
    .filter(row => row && typeof row.finished_at === "string" &&
      Number.isFinite(Date.parse(row.finished_at)))
    .sort((a, b) => Date.parse(b.finished_at) - Date.parse(a.finished_at)) : [];
  const latest = ordered[0];
  if (!latest) return { rows: [["Báo cáo dữ liệu", "Chưa có báo cáo hợp lệ"]], warnings: ["Không có báo cáo quét hợp lệ trên GitHub; chưa xác nhận dữ liệu."] };
  const age = (now - Date.parse(latest.finished_at)) / 60000;
  const count = name => Number.isInteger(latest[name]) && latest[name] >= 0 ? latest[name] : null;
  const label = value => value === null ? "Chưa ghi nhận" : String(value);
  const scanned = count("sources");
  const failed = count("failed_sources");
  const pending = count("pending_sheets_exports");
  const added = count("new_to_sheets");
  const review = count("review_queue_total");
  const warnings = [];
  if (age < -5) warnings.push("Thời điểm báo cáo nằm trong tương lai; kiểm tra đồng hồ hệ thống.");
  // Stale data is reported separately from job health and never used to dispatch.
  const activeAge = scanMinutesBetween(Date.parse(latest.finished_at), now);
  if (activeAge > 60) warnings.push("Báo cáo dữ liệu đã cũ hơn 60 phút trong khung quét; chưa thể xác nhận tình trạng hiện tại.");
  const zeroRuns = [];
  const seenRuns = new Set();
  for (const row of ordered) {
    const key = row.run_id ? String(row.run_id) + ":" + String(row.scan_profile || "") : row.finished_at;
    if (seenRuns.has(key)) continue;
    seenRuns.add(key);
    if (row.new_to_sheets !== 0) break;
    zeroRuns.push(row);
  }
  const quietMinutes = zeroRuns.length ? scanMinutesBetween(Date.parse(zeroRuns[zeroRuns.length - 1].finished_at), now) : 0;
  if (zeroRuns.length >= 2 && quietMinutes >= 90) warnings.push("Nhiều lượt liên tiếp ghi 0 văn bản mới trong ít nhất 90 phút quét; cần đối chiếu nguồn và Sheets, chưa phải lỗi đã chứng minh.");
  const coverage = latest.observed_reference_coverage;
  const uncovered = coverage?.not_accounted_for;
  const adjusted = coverage?.unaccounted_after_historical_audit;
  const audits = coverage?.audited_historical_gaps;
  // Preserve raw counts; suppress a gap warning only when the report's
  // supplemental arithmetic is complete and reconciles exactly.
  const auditValid = Number.isInteger(uncovered) && uncovered >= 0 &&
    Number.isInteger(adjusted) && adjusted >= 0 && adjusted <= uncovered &&
    Array.isArray(audits) && audits.length === uncovered - adjusted &&
    new Set(audits.map(a => a?.number).filter(n => typeof n === "string" && n)).size === audits.length;
  const unresolved = auditValid ? adjusted : uncovered;
  if (Number.isInteger(unresolved) && unresolved > 0) warnings.push("Có " + unresolved + " số hiệu quan sát được còn chưa đối chiếu; cần xác minh, không tự kết luận bỏ sót.");
  if (failed > 0) warnings.push("Lượt báo cáo có nguồn lỗi: " + failed + ".");
  if (pending > 0) warnings.push("Còn gói dữ liệu Sheets chưa được xác nhận: " + pending + ".");
  if (pending === null || added === null) warnings.push("Báo cáo thiếu số liệu xác nhận Sheets.");
  const laneHealth = laneDataHealth(ordered, now);
  warnings.push(...laneHealth.warnings);
  return {latestReportAt: Date.parse(latest.finished_at), rows: [
    ["Báo cáo dữ liệu gần nhất (UTC)", latest.finished_at],
    ["Tuổi báo cáo (phút)", String(Math.round(age))],
    ["Tuổi báo cáo trong giờ quét (phút)", String(Math.round(activeAge))],
    ["Lượt liên tiếp ghi 0 văn bản mới", String(zeroRuns.length)],
    ["Thời gian dãy lượt 0 trong giờ quét (phút)", String(Math.round(quietMinutes))],
    ["Số hiệu quan sát chưa đối chiếu (thô)", label(Number.isInteger(uncovered) && uncovered >= 0 ? uncovered : null)],
    ["Số hiệu còn chưa đối chiếu sau kiểm toán lịch sử", label(auditValid ? adjusted : null)],
    ["Profile báo cáo", typeof latest.scan_profile === "string" ? latest.scan_profile : "Chưa ghi nhận"],
    ["Nguồn đã quét", label(scanned)],
    ["Nguồn lỗi", label(failed)],
    ["Văn bản mới theo xác nhận Sheets trong lượt", label(added)],
    ["Gói chưa xác nhận", label(pending)],
    ["Hồ sơ chờ xác minh", label(review)],
    ...laneHealth.rows,
    ...receiptSampleRows("Mẫu số hiệu quan sát", coverage?.receipt_evidence),
    ...receiptSampleRows("Mẫu đa nguồn có ngày", coverage?.dated_multi_publisher_receipt_evidence),
    ["Ý nghĩa mẫu biên nhận", "Không phải tỷ lệ đồng bộ toàn hệ thống; bộ nhớ/chờ không thay biên nhận"],
    ["Kết luận dữ liệu", warnings.length ? "Cần kiểm tra" : "Không có cảnh báo theo báo cáo; không phải kiểm chứng toàn bộ Sheets"]
  ], warnings};
}

function readDataHealth(now) {
  try {
    const fs = require("node:fs");
    const path = require("node:path");
    return summarizeDataHealth(JSON.parse(fs.readFileSync(path.join(__dirname, "../data/scan_history.json"), "utf8")), now);
  } catch {
    return { rows: [["Báo cáo dữ liệu", "Không đọc được lịch sử quét"]], warnings: ["Chưa xác nhận tình trạng dữ liệu: lịch sử quét thiếu hoặc không đọc được."] };
  }
}

// Recovery for the independently scheduled PDF verifier. This is a fallback,
// not another cron: only an idle scanner tick may request one overdue attempt.
// Its publisher already shares the scanner's serialization lock.
function hasDuePdfBacklog(queue, now) {
  const items = queue?.items;
  if (!items || typeof items !== "object" || Array.isArray(items)) return false;
  return Object.values(items).some(row => row && row.status === "pending" &&
    (!row.retry_after || (Number.isFinite(Date.parse(row.retry_after)) && Date.parse(row.retry_after) <= now)));
}

function pdfRecoveryDecision(runs, queue, now) {
  if (!isWithinVietnamScanWindow(now) || !hasDuePdfBacklog(queue, now)) return false;
  if (!Array.isArray(runs) || runs.some(r => r.status !== "completed")) return false;
  const recent = runs.map(r => Date.parse(r.updated_at || r.created_at));
  if (recent.some(t => !Number.isFinite(t) || t > now)) return false;
  // Count unsuccessful completed attempts too; never hot-loop because of a
  // failing worker. With no history, allow a normal morning schedule first.
  const local = new Date(now + 420 * 60_000);
  const opening = Date.UTC(local.getUTCFullYear(),local.getUTCMonth(),local.getUTCDate(),6)-420*60_000;
  const last = recent.length ? Math.max(...recent) : opening;
  return scanMinutesBetween(last,now) >= 90;
}

function readPdfQueue() {
  try {
    const fs=require("node:fs"), path=require("node:path");
    return JSON.parse(fs.readFileSync(path.join(__dirname,"../data/pdf_completion_queue.json"),"utf8"));
  } catch { return null; }
}

async function recoverIndependentPdf({github, owner, repo, core, now, queue}) {
  if (!isWithinVietnamScanWindow(now) || !hasDuePdfBacklog(queue,now)) return false;
  try {
    const response=await github.rest.actions.listWorkflowRuns({
      owner,repo,workflow_id:"pdf_worker.yml",branch:"main",per_page:15
    });
    if (!pdfRecoveryDecision(response.data.workflow_runs,queue,now)) return false;
    await github.rest.actions.createWorkflowDispatch({owner,repo,workflow_id:"pdf_worker.yml",ref:"main"});
    core.info("GitHub accepted one overdue independent PDF verification attempt.");
    return true;
  } catch (error) {
    // Uncertain dispatch response is not a reason to retry in the same tick.
    core.warning("Independent PDF recovery unavailable: " + (error.name || "Error"));
    return false;
  }
}

// GitHub's default concurrency queue retains only one pending member. A
// discretionary catch-up dispatch must not evict a queued PDF/delivery/other
// writer. Inspect the real shared group, not only scan workflow run lists.
// The public endpoint is available for this repository (read-only).
async function sharedScanLease(github,owner,repo) {
  try {
    const response=await github.request("GET /repos/{owner}/{repo}/actions/concurrency_groups",{
      owner,repo,per_page:100,headers:{"X-GitHub-Api-Version":"2026-03-10"}
    });
    const data=response.data, groups=data?.concurrency_groups;
    if(!Array.isArray(groups)||!Number.isInteger(data.total_count)||
       data.total_count!==groups.length||groups.length>100||
       groups.some(g=>typeof g?.group_name!=="string"||!g.group_name.trim()))
      return "unknown";
    return groups.some(g=>g.group_name.toLowerCase()==="tram-tin-tuc-scan")?"busy":"idle";
  } catch (_) {
    // A failed or incomplete read is not evidence that the group is idle.
    // Existing direct cron remains independent; never retry/dispatch blindly.
    return "unknown";
  }
}

module.exports = async function runScheduler({ github, context, core, pdfQueue = readPdfQueue }) {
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
  const fetchJobs = async selected => Promise.all(selected.map(async run => {
    const result = await github.rest.actions.listJobsForWorkflowRun({
      owner, repo, run_id: run.id, per_page: 30
    });
    return { run, jobs: result.data.jobs };
  }));
  // Terminal workflow history cannot change into a running writer. Outside
  // operating hours, inspect every nonterminal/unknown run for stale work,
  // but avoid querying details of completed runs solely to compute cadence.
  // If the initial read crosses 06:00, restore full history BEFORE deciding.
  const deferredCompleted = !isWithinVietnamScanWindow(Date.now())
    ? runs.filter(run => run.status === "completed") : [];
  const deferredIds = new Set(deferredCompleted.map(run => run.id));
  const jobResults = await fetchJobs(runs.filter(run => !deferredIds.has(run.id)));
  let now = Date.now();
  let omittedCompleted = deferredCompleted.length;
  if (omittedCompleted && isWithinVietnamScanWindow(now)) {
    jobResults.push(...await fetchJobs(deferredCompleted));
    omittedCompleted = 0;
    now = Date.now();
  }
  if (omittedCompleted) {
    core.info(`[WATCHDOG-QUIET] skipped_completed_job_reads=${omittedCompleted}; active and unknown runs still inspected`);
  }
  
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
    const limit = profile === "priority" ? 30 : 50; // 25-minute job cap + cleanup grace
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
      .filter(row => row.job.completed_at && isScanAttempt(row.job))
      .sort((a, b) => Date.parse(b.job.completed_at) - Date.parse(a.job.completed_at))[0] || null;
    const globalCooldownAge = latestAnyCompleted
      ? (now - Date.parse(latestAnyCompleted.job.completed_at)) / 60000
      : Number.POSITIVE_INFINITY;
  
    // When GitHub creates its first controller very late in the morning,
    // the independent PDF timer may already be overdue. Do not let that
    // backlog consume the first source-scan slot of the day. An actual
    // source attempt (even a failed setup) releases this preference, so
    // an unhealthy source never permanently starves independent recovery.
    const openingUtc = Date.UTC(vietnamNow.getUTCFullYear(), vietnamNow.getUTCMonth(),
      vietnamNow.getUTCDate(), 6) - 420 * 60_000;
    const sourceAttemptedToday = scanJobs.some(row => {
      const completed = Date.parse(row.job.completed_at);
      return Number.isFinite(completed) && openingUtc <= completed &&
        completed <= now && isScanAttempt(row.job);
    });
    const preferOpeningSource = inScanWindow && !sourceAttemptedToday &&
      (fullDue || fullRetryDue || priorityDue);
    const dueQueue=inScanWindow&&globalCooldownAge>=5?pdfQueue():null;
    const mayDispatch=inScanWindow&&globalCooldownAge>=5&&
      (fullDue||fullRetryDue||priorityDue||hasDuePdfBacklog(dueQueue,now));
    const sharedLease=mayDispatch?await sharedScanLease(github,owner,repo):null;
    if(sharedLease)core.info("Shared scanner concurrency group: "+sharedLease);
    if (!inScanWindow) {
      action = "OUTSIDE_SCAN_WINDOW";
      reason = `Giờ Việt Nam ${vietnamClock}; chỉ quét trong khung 06:00–24:00.`;
    } else if (globalCooldownAge < 5) {
      action = "POST_COMPLETION_COOLDOWN";
      reason = `Last scan completed ${Math.round(globalCooldownAge)}m ago; wait until 5 minutes after completion`;
    } else if (sharedLease==="busy") {
      action="WAIT_SHARED_WRITER";
      reason="Shared scanner concurrency group already holds or queues a job; no catch-up dispatch.";
    } else if (sharedLease==="unknown") {
      action="WAIT_SHARED_UNKNOWN";
      reason="Shared scanner group could not be verified; leave normal cron unchanged and do not dispatch blindly.";
      core.warning(reason);
    } else if (!preferOpeningSource && await recoverIndependentPdf({github,owner,repo,core,now,queue:dueQueue})) {
      action = "DISPATCH_PDF_RECOVERY";
      reason = "Independent PDF verification overdue by at least 90 operating minutes; pending work is due. Resume source cadence next controller tick.";
    } else if (fullDue) {
      dispatchedProfile = "full";
      action = "DISPATCH_FULL";
      reason = preferOpeningSource
        ? "No source attempt completed today; resume sources before independent PDF catch-up."
        : `30-minute full-scan cadence reached; last full completion: ${Number.isFinite(fullAge) ? Math.round(fullAge) + "m ago" : "not found"}`;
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
  
  const health = readDataHealth(now);
  const openingHealth = openingScanHealth(scanJobs,now,health.latestReportAt);
  if (inScanWindow) for (const warning of [...health.warnings,...openingHealth.warnings]) core.warning(warning);
  await core.summary
    .addHeading("Trạm Tin Tức – Bộ điều phối GitHub")
    .addTable([
      [{data: "Thông tin", header: true}, {data: "Giá trị", header: true}],
      ["Hành động", action],
      ["Lý do", reason],
      ["Giờ Việt Nam", vietnamClock],
      ["Trong khung giờ quét", inScanWindow ? "Có" : "Không"],
      ["Lượt được gửi", dispatchedProfile || "Không gửi lệnh"],
      ["Tuổi lượt ưu tiên (phút)", omittedCompleted ? "Không đọc lịch sử ngoài giờ" : Number.isFinite(priorityAge) ? String(Math.round(priorityAge)) : "Chưa có"],
      ["Tuổi lượt toàn bộ (phút)", omittedCompleted ? "Không đọc lịch sử ngoài giờ" : Number.isFinite(fullAge) ? String(Math.round(fullAge)) : "Chưa có"],
      ["Job đang hoạt động", String(activeJobs.length)],
      ["Workflow đang chờ tạo job", String(activeRunsWithoutJobs.length)],
      ["Lượt hoàn tất không đọc chi tiết ngoài giờ", String(omittedCompleted)],
      ...openingHealth.rows,
      ...health.rows
    ])
    .write();
  core.info(`Scheduler decision: ${action}. ${reason}`);
};

module.exports.isWithinVietnamScanWindow = isWithinVietnamScanWindow;
module.exports.latestCompletedJob = latestCompletedJob;

module.exports.summarizeDataHealth = summarizeDataHealth;
module.exports.openingScanHealth = openingScanHealth;

module.exports.scanMinutesBetween = scanMinutesBetween;

module.exports.isScanAttempt = isScanAttempt;

module.exports.pdfRecoveryDecision = pdfRecoveryDecision;
module.exports.recoverIndependentPdf = recoverIndependentPdf;

module.exports.sharedScanLease = sharedScanLease;
