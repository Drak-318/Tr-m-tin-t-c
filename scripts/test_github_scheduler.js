"use strict";


const assert = require("node:assert/strict");
const scheduler = require("./github_scheduler");
const { isWithinVietnamScanWindow, latestCompletedJob } = scheduler;
const idleLease=async()=>({data:{total_count:0,concurrency_groups:[]}});


async function testExternalScanWorkflowsBlockDuplicateDispatch() {
  const requestedWorkflows = [];
  const dispatches = [];
  const now = new Date().toISOString();
  const github = {
    request: idleLease,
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
  await scheduler({pdfQueue:()=>null,github, context: {repo: {owner: "test", repo: "repo"}, runId: 1}, core});
  assert.deepEqual(
    requestedWorkflows.sort(),
    ["auto_scan.yml", "priority_backup.yml", "recovery_scan_once.yml"].sort(),
    "The watchdog must inspect every workflow that shares the scanner lock"
  );
  assert.equal(dispatches.length, 0, "An active recovery scan must block a duplicate auto scan");
}

async function testSkippedJobsDoNotResetGlobalCooldown() {
  const originalDateNow = Date.now;
  Date.now = () => Date.parse("2026-12-01T03:00:00Z");
  try {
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
    request: idleLease,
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
  await scheduler({pdfQueue:()=>null,
    github,
    context: {repo: {owner: "test", repo: "repo"}, runId: 1},
    core
  });
  assert.equal(dispatches.length, 1,
    "A skipped full-scan placeholder must not postpone a due priority scan");
  assert.equal(dispatches[0].inputs.profile, "priority_only");
  } finally { Date.now = originalDateNow; }
}

async function testQueuedWorkflowWithoutJobsBlocksDispatch() {
  // GitHub can expose a requested/queued workflow before its jobs exist.
  // The watchdog must not treat that as an idle system and start a duplicate.
  const originalDateNow = Date.now;
  Date.now = () => Date.parse("2026-12-01T03:00:00Z"); // 10:00 Vietnam
  try {
    for (const status of ["queued", "requested", "waiting", "pending", "in_progress"]) {
      const dispatches = [];
      let summaryRows = [];
      const github = {
    request: idleLease,
        rest: {actions: {
          listWorkflowRuns: async ({workflow_id}) => ({data: {workflow_runs:
            workflow_id === "auto_scan.yml" ? [{
              id: 90, run_number: 17, status,
              created_at: "2026-12-01T02:59:00Z"
            }] : []
          }}),
          listJobsForWorkflowRun: async () => ({data: {jobs: []}}),
          cancelWorkflowRun: async () => { throw new Error("Must not cancel a newly queued workflow"); },
          createWorkflowDispatch: async args => { dispatches.push(args); }
        }}
      };
      const summary = {
        addHeading() { return this; },
        addTable(rows) { summaryRows = rows; return this; },
        async write() { return this; }
      };
      await scheduler({pdfQueue:()=>null,
        github,
        context: {repo: {owner: "test", repo: "repo"}, runId: 91},
        core: {summary, info() {}, warning() {}}
      });
      assert.equal(dispatches.length, 0, `Duplicate dispatch for workflow status ${status}`);
      assert.equal(summaryRows[1][1], "WAIT_ACTIVE", `Wrong watchdog action for ${status}`);
    }
  } finally {
    Date.now = originalDateNow;
  }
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

async function testActiveRunBetweenJobsBlocksDispatch() {
  const originalDateNow=Date.now;
  Date.now=()=>Date.parse("2026-12-01T03:00:00Z");
  try {
    const dispatches=[];
    const github={request:idleLease,rest:{actions:{
      listWorkflowRuns:async ({workflow_id})=>({data:{workflow_runs:workflow_id==="auto_scan.yml"?[
        {id:101,status:"in_progress",run_number:101,created_at:"2026-12-01T02:50:00Z"}]:[]}}),
      listJobsForWorkflowRun:async ()=>({data:{jobs:[{name:"priority-scan",status:"completed",conclusion:"success",completed_at:"2026-12-01T02:55:00Z"}]}}),
      createWorkflowDispatch:async args=>dispatches.push(args),
      cancelWorkflowRun:async ()=>{throw Error("must not cancel between jobs");}
    }}};
    const summary={addHeading(){return this},addTable(){return this},async write(){return this}};
    await scheduler({pdfQueue:()=>null,github,context:{repo:{owner:"test",repo:"repo"},runId:1},core:{summary,info(){},warning(){}}});
    assert.equal(dispatches.length,0);
  } finally {Date.now=originalDateNow;}
}

async function testQueuedDownstreamJobIsNotCancelled() {
  const originalDateNow=Date.now;
  Date.now=()=>Date.parse("2026-12-01T03:00:00Z");
  try {
    const github={request:idleLease,rest:{actions:{
      listWorkflowRuns:async ({workflow_id})=>({data:{workflow_runs:workflow_id==="auto_scan.yml"?[
        {id:102,status:"in_progress",run_number:102,created_at:"2026-12-01T02:30:00Z"}]:[]}}),
      listJobsForWorkflowRun:async ()=>({data:{jobs:[
        {name:"priority-scan",status:"completed",conclusion:"success",completed_at:"2026-12-01T02:59:00Z"},
        {name:"scan",status:"queued",conclusion:null}
      ]}}),
      createWorkflowDispatch:async ()=>{throw Error("must not dispatch duplicate")},
      cancelWorkflowRun:async ()=>{throw Error("must not cancel newly queued downstream job")}
    }}};
    const summary={addHeading(){return this},addTable(){return this},async write(){return this}};
    await scheduler({pdfQueue:()=>null,github,context:{repo:{owner:"test",repo:"repo"},runId:1},core:{summary,info(){},warning(){}}});
  } finally {Date.now=originalDateNow;}
}


function testDataHealth() {
  const now = Date.parse("2026-12-19T02:30:00Z");
  const row = {finished_at:"2026-12-19T02:25:00Z",sources:35,failed_sources:0,new_to_sheets:0,pending_sheets_exports:0,review_queue_total:2};
  const good = scheduler.summarizeDataHealth([row], now);
  assert.equal(good.warnings.length, 0, "Zero new documents is not a sync failure");
  assert.equal(good.rows.find(r=>r[0].startsWith("Văn bản mới"))[1], "0");
  const bad = scheduler.summarizeDataHealth([{...row,finished_at:"2026-12-19T00:00:00Z",failed_sources:5,pending_sheets_exports:2}], now);
  assert.equal(bad.warnings.length, 3, "Stale report, source failures, pending delivery are distinct");
  assert.ok(scheduler.summarizeDataHealth([],now).warnings.length);
  assert.ok(scheduler.summarizeDataHealth([{finished_at:row.finished_at}],now).warnings.some(w=>w.includes("thiếu")));
  assert.equal(scheduler.summarizeDataHealth([{...row,finished_at:"invalid"},row],now).warnings.length,0);
}

testDataHealth();
function testQuietDataWindow() {
  const now = Date.parse("2026-12-19T02:30:00Z"); // 09:30 ICT
  const row = {sources:35,failed_sources:0,new_to_sheets:0,pending_sheets_exports:0};
  const history = [{...row,finished_at:"2026-12-19T02:20:00Z",observed_reference_coverage:{not_accounted_for:6}},
    {...row,finished_at:"2026-12-19T00:00:00Z"}];
  const health = scheduler.summarizeDataHealth(history, now);
  assert.ok(health.warnings.some(w=>w.includes("90 phút")));
  assert.ok(health.warnings.some(w=>w.includes("6 số hiệu")));
  assert.equal(scheduler.scanMinutesBetween(Date.parse("2026-12-18T16:15:00Z"),Date.parse("2026-12-18T23:30:00Z")),75);
  assert.equal(scheduler.summarizeDataHealth([{...row,finished_at:"2026-12-18T16:50:00Z"}],Date.parse("2026-12-18T23:15:00Z")).warnings.length,0);
}
testQuietDataWindow();

async function testPrioritySetupGraceAndStaleCancellation() {
  const originalDateNow=Date.now;
  Date.now=()=>Date.parse("2026-12-01T03:00:00Z");
  try {
    for (const [age, expected] of [[22,false],[29,false],[31,true]]) {
      const cancellations=[];
      const start=new Date(Date.now()-age*60_000).toISOString();
      const github={request:idleLease,rest:{actions:{
        listWorkflowRuns:async ({workflow_id})=>({data:{workflow_runs:workflow_id==="auto_scan.yml"?[
          {id:104,status:"in_progress",run_number:104,created_at:start}]:[]}}),
        listJobsForWorkflowRun:async ()=>({data:{jobs:[
          {name:"priority-scan",status:"in_progress",started_at:start,conclusion:null}
        ]}}),
        createWorkflowDispatch:async ()=>{throw Error("must not dispatch while priority run exists")},
        cancelWorkflowRun:async args=>cancellations.push(args)
      }}};
      const summary={addHeading(){return this},addTable(){return this},async write(){return this}};
      await scheduler({pdfQueue:()=>null,github,context:{repo:{owner:"test",repo:"repo"},runId:1},core:{summary,info(){},warning(){}}});
      assert.equal(cancellations.length,expected?1:0,"Priority watchdog timeout at "+age+" minutes");
    }
  } finally {Date.now=originalDateNow;}
}


// Independent recovery is bounded, skips closed hours, cooldown, active runs,
// and future-dated or already-completed work. A missing cron does not need a
// second recurring schedule.
async function testPdfRecovery() {
  const now=Date.parse("2026-12-25T01:00:00Z");
  const queue={items:{a:{status:"pending",retry_after:"2026-12-25T00:00:00Z"}}};
  const old={status:"completed",created_at:"2026-12-24T19:59:00Z",updated_at:"2026-12-24T20:00:00Z"};
  const recently={status:"completed",created_at:"2026-12-25T00:23:00Z",updated_at:"2026-12-25T00:30:00Z"};
  assert.equal(scheduler.pdfRecoveryDecision([old],queue,now),true);
  assert.equal(scheduler.pdfRecoveryDecision([old,recently],queue,now),false);
  for(const status of ["queued","requested","pending","waiting","in_progress"]) {
    assert.equal(scheduler.pdfRecoveryDecision([old,{status}],queue,now),false);
  }
  assert.equal(scheduler.pdfRecoveryDecision([],queue,Date.parse("2026-12-24T23:45:00Z")),false);
  assert.equal(scheduler.pdfRecoveryDecision([],queue,now),true);
  assert.equal(scheduler.pdfRecoveryDecision([old],queue,Date.parse("2026-12-24T22:00:00Z")),false);
  assert.equal(scheduler.pdfRecoveryDecision([old],{items:{a:{status:"ready",delivery_error:"URL_CONFLICT"}}},now),false);
  assert.equal(scheduler.pdfRecoveryDecision([old],{items:{a:{status:"pending",retry_after:"2026-12-25T03:00:00Z"}}},now),false);
  assert.equal(scheduler.pdfRecoveryDecision([{status:"completed",created_at:"bad"}],queue,now),false);
  // Simulate the controller first appearing at 08:00, with the PDF
  // worker overdue since yesterday. Sources resume before PDF catch-up.
  const real=Date.now; Date.now=()=>now;
  try {
    const completed = new Date(now - 10*60_000).toISOString();
    const run={id:10,status:"completed",created_at:completed};
    const sourceJob={name:"priority-scan",status:"completed",completed_at:completed};
    const previousDay={...sourceJob,conclusion:"success",completed_at:"2026-12-24T16:55:00Z"};
    const skipped={...sourceJob,conclusion:"success",steps:[
      {name:"Check Vietnam scan window before setup",conclusion:"skipped"},
      {name:"Run priority-source scanner",conclusion:"skipped"}
    ]};
    for(const [label,job,expected] of [
      ["No morning source attempt",null,"auto_scan.yml"],
      ["Yesterday's source attempt",previousDay,"auto_scan.yml"],
      ["Skipped morning source gate",skipped,"auto_scan.yml"],
      ["Completed morning source attempt",{...sourceJob,conclusion:"success"},"pdf_worker.yml"],
      ["Failed morning setup",{...sourceJob,conclusion:"failure"},"pdf_worker.yml"]
    ]){
      const sent=[];let pdfReads=0;
      const github={request:idleLease,rest:{actions:{
        listWorkflowRuns:async ({workflow_id})=>{
          if(workflow_id==="pdf_worker.yml"){pdfReads++;return {data:{workflow_runs:[old]}};}
          return {data:{workflow_runs:workflow_id==="auto_scan.yml"&&job?[run]:[]}};
        },
        listJobsForWorkflowRun:async()=>({data:{jobs:job?[job]:[]}}),
        createWorkflowDispatch:async args=>sent.push(args)
      }}};
      const summary={addHeading(){return this},addTable(){return this},async write(){return this}};
      await scheduler({github,context:{repo:{owner:"test",repo:"repo"},runId:1},
        core:{summary,info(){},warning(){}},pdfQueue:()=>queue});
      assert.equal(sent.length,1,label);
      assert.equal(sent[0].workflow_id,expected,label);
      assert.equal(pdfReads,expected==="pdf_worker.yml"?1:0,label);
      if(expected==="auto_scan.yml")assert.equal(sent[0].inputs.profile,"full",label);
    }
  } finally {Date.now=real;}
}


async function testSharedWriterLeaseGuard() {
  const oldNow=Date.now;
  const opening=Date.parse("2026-12-27T23:18:00Z");
  Date.now=()=>opening;
  try {
    for(const [label,request,action,expected] of [
      ["PDF or delivery pending",async()=>({data:{total_count:1,concurrency_groups:[{group_name:"TRAM-TIN-TUC-SCAN"}]}}),"WAIT_SHARED_WRITER",0],
      ["unrelated controller only",async()=>({data:{total_count:1,concurrency_groups:[{group_name:"tram-tin-tuc-scheduler-controller"}]}}),"DISPATCH_FULL",1],
      ["empty queue",idleLease,"DISPATCH_FULL",1],
      ["partial listing",async()=>({data:{total_count:2,concurrency_groups:[{group_name:"other"}]}}),"WAIT_SHARED_UNKNOWN",0],
      ["malformed listing",async()=>({data:{total_count:1,concurrency_groups:[{}]}}),"WAIT_SHARED_UNKNOWN",0],
      ["API failure",async()=>{throw Error("unavailable")},"WAIT_SHARED_UNKNOWN",0]
    ]){
      const sent=[];let calls=0,rows=[];
      const github={request:async(route,options)=>{
        calls++;
        assert.equal(route,"GET /repos/{owner}/{repo}/actions/concurrency_groups");
        assert.equal(options.per_page,100);
        assert.equal(options.headers["X-GitHub-Api-Version"],"2026-03-10");
        return request();
      },rest:{actions:{
        listWorkflowRuns:async()=>({data:{workflow_runs:[]}}),
        listJobsForWorkflowRun:async()=>({data:{jobs:[]}}),
        createWorkflowDispatch:async args=>sent.push(args),
        cancelWorkflowRun:async()=>{throw Error("No job cancellation")}
      }}};
      const summary={addHeading(){return this},addTable(r){rows=r;return this},async write(){return this}};
      await scheduler({github,context:{repo:{owner:"test",repo:"repo"},runId:1},
        core:{summary,info(){},warning(){}},pdfQueue:()=>null});
      assert.equal(calls,1,label);
      assert.equal(rows[1][1],action,label);
      assert.equal(sent.length,expected,label);
    }
    // A due independent PDF recovery must honor the same shared writer gate.
    const due={items:{a:{status:"pending"}}};
    let sent=0,rows=[];
    const github={request:async()=>({data:{total_count:1,concurrency_groups:[{group_name:"tram-tin-tuc-scan"}]}}),
      rest:{actions:{listWorkflowRuns:async()=>({data:{workflow_runs:[]}}),
        listJobsForWorkflowRun:async()=>({data:{jobs:[]}}),createWorkflowDispatch:async()=>sent++}}};
    const summary={addHeading(){return this},addTable(r){rows=r;return this},async write(){return this}};
    await scheduler({github,context:{repo:{owner:"test",repo:"repo"},runId:1},
      core:{summary,info(){},warning(){}},pdfQueue:()=>due});
    assert.equal(sent,0);
    assert.equal(rows[1][1],"WAIT_SHARED_WRITER");
    // Quiet window is not a reason to spend another Actions API request.
    Date.now=()=>opening-30*60000;
    let quietCalls=0;
    github.request=async()=>{quietCalls++;throw Error("outside window must not request lease")};
    await scheduler({github,context:{repo:{owner:"test",repo:"repo"},runId:1},
      core:{summary,info(){},warning(){}},pdfQueue:()=>due});
    assert.equal(rows[1][1],"OUTSIDE_SCAN_WINDOW");
    assert.equal(quietCalls,0);
    assert.equal(sent,0);
  } finally {Date.now=oldNow;}
}

async function testQuietHistoryBudgetAndOpeningBoundary() {
  const originalNow=Date.now;
  const quiet=Date.parse("2026-12-28T20:58:00Z"); // 03:58 Vietnam
  const opening=Date.parse("2026-12-28T23:00:00Z");
  try {
    for(const mode of ["quiet","stale","opening"]){
      let clock=mode==="opening"?opening-1000:quiet;
      Date.now=()=>clock;
      const calls=[],sent=[],cancelled=[],messages=[];
      let rows=[];
      const completed=Array.from({length:14},(_,i)=>({
        id:i+1,status:"completed",created_at:new Date(clock-(i+10)*60000).toISOString()
      }));
      const active={id:99,status:"in_progress",run_number:99,
        created_at:new Date(clock-40*60000).toISOString()};
      // Opening uses an unknown-status run to simulate GitHub's list/jobs race.
      if(mode==="opening")active.status="unknown";
      const github={request:idleLease,rest:{actions:{
        listWorkflowRuns:async({workflow_id})=>({data:{workflow_runs:
          workflow_id==="auto_scan.yml"?[...completed,...(mode==="quiet"?[]:[active])]:[]}}),
        listJobsForWorkflowRun:async({run_id})=>{
          calls.push(run_id);
          if(mode==="opening"&&run_id===99)clock=opening;
          const jobs=mode==="stale"&&run_id===99?
            [{name:"priority-scan",status:"in_progress",started_at:active.created_at}]:
            run_id===1&&mode==="opening"?
            [{name:"priority-scan",status:"completed",conclusion:"success",
              completed_at:new Date(opening-2*60000).toISOString()}]:[];
          return {data:{jobs}};
        },
        cancelWorkflowRun:async args=>cancelled.push(args),
        createWorkflowDispatch:async args=>sent.push(args)
      }}};
      const summary={addHeading(){return this},addTable(r){rows=r;return this},async write(){return this}};
      await scheduler({github,context:{repo:{owner:"test",repo:"repo"},runId:100},
        core:{summary,info(m){messages.push(m)},warning(){}},pdfQueue:()=>null});
      if(mode==="quiet"){
        assert.equal(calls.length,0,"No completed-job detail reads outside window");
        assert.equal(rows[1][1],"OUTSIDE_SCAN_WINDOW");
        assert.ok(messages.some(m=>m.includes("skipped_completed_job_reads=14")));
      }else if(mode==="stale"){
        assert.deepEqual(calls,[99]);
        assert.equal(cancelled.length,1,"Retain actual stale-job recovery outside window");
        assert.equal(rows[1][1],"CANCEL_STALE");
      }else{
        assert.deepEqual(calls.slice(1).sort((a,b)=>a-b),completed.map(r=>r.id));
        assert.equal(rows[1][1],"POST_COMPLETION_COOLDOWN",
          "Restore full history on crossing opening, before considering dispatch");
        assert.equal(cancelled.length,0);
      }
      assert.equal(sent.length,0);
    }
  } finally {Date.now=originalNow;}
  console.log("Watchdog quiet-window terminal-history budget, stale recovery and opening-boundary recheck passed.");
}

async function runSchedulerTests() {
  await testQuietHistoryBudgetAndOpeningBoundary();
  await testSharedWriterLeaseGuard();
  await testPdfRecovery();
  await testPrioritySetupGraceAndStaleCancellation();
  await testQueuedDownstreamJobIsNotCancelled();
  await testActiveRunBetweenJobsBlocksDispatch();
  await testExternalScanWorkflowsBlockDuplicateDispatch();
  await testSkippedJobsDoNotResetGlobalCooldown();
  await testQueuedWorkflowWithoutJobsBlocksDispatch();
  console.log("GitHub scheduler time-window, cadence, cross-workflow lock and skipped-job cooldown tests passed.");
}

runSchedulerTests().catch(error => {
  console.error(error);
  process.exitCode = 1;
});

require("./test_sheet_health_monitor");

{
  const deferred = {profile: "priority", job: {
    completed_at: "2026-12-01T17:46:00Z", conclusion: "success", steps: [
      {name: "Check Vietnam scan window before setup", conclusion: "success"},
      {name: "Run priority-source scanner", conclusion: "skipped"}
    ]
  }};
  const prior = {profile: "priority", job: {completed_at: "2026-12-01T16:49:00Z", conclusion: "success"}};
  assert.equal(scheduler.isScanAttempt(deferred.job), false);
  assert.equal(latestCompletedJob([deferred, prior], "priority"), prior);
  assert.equal(scheduler.isScanAttempt({...deferred.job, conclusion:"failure"}), true);
  assert.equal(scheduler.isScanAttempt({...deferred.job, steps: [
    {name:"Check Vietnam scan window before setup", conclusion:"success"},
    {name:"Run priority-source scanner", conclusion:"success"}
  ]}), true);
}

function testHistoricalCoverageWarning() {
  const now=Date.parse("2026-12-25T01:10:00Z");
  const row={finished_at:"2026-12-25T01:02:00Z",sources:36,failed_sources:0,new_to_sheets:0,pending_sheets_exports:0};
  const coverage={not_accounted_for:7,unaccounted_after_historical_audit:0,
    audited_historical_gaps:Array.from({length:7},(_,i)=>({number:String(i)+"/2026/NĐ-CP"}))};
  const resolved=scheduler.summarizeDataHealth([{...row,observed_reference_coverage:coverage}],now);
  assert.equal(resolved.warnings.length,0);
  assert.equal(resolved.rows.find(r=>r[0].includes("(thô)"))[1],"7");
  assert.equal(resolved.rows.find(r=>r[0].includes("sau kiểm toán"))[1],"0");
  for(const bad of [{...coverage,audited_historical_gaps:[]},{...coverage,unaccounted_after_historical_audit:-1},
    {...coverage,audited_historical_gaps:Array(7).fill({number:"same"})}]) {
    assert.ok(scheduler.summarizeDataHealth([{...row,observed_reference_coverage:bad}],now).warnings.some(w=>w.includes("7 số hiệu")));
  }
  const partial={...coverage,unaccounted_after_historical_audit:2,audited_historical_gaps:coverage.audited_historical_gaps.slice(0,5)};
  assert.ok(scheduler.summarizeDataHealth([{...row,observed_reference_coverage:partial}],now).warnings.some(w=>w.includes("2 số hiệu")));
}
testHistoricalCoverageWarning();

// Actual remaining-lane coverage counts from ordinary 27/12 00:01 ICT,
// with sample receipt arithmetic from that run reused in a simulated priority
// report to exercise independent lane reporting. No network or dispatch.
function testLaneSourceAndReceiptHealth() {
  const now=Date.parse("2026-12-27T04:00:00Z");
  const remaining={scan_profile:"remaining",finished_at:"2026-12-27T02:30:00Z",sources:290,
    failed_sources:20,new_to_sheets:0,pending_sheets_exports:0,
    source_outcome_audit:{counts:{coverage_warnings:102,attachments_pending:1045}}};
  const priority={scan_profile:"priority",finished_at:"2026-12-27T03:55:00Z",sources:35,
    failed_sources:0,new_to_sheets:0,pending_sheets_exports:0,
    source_outcome_audit:{counts:{coverage_warnings:0,attachments_pending:0}},
    observed_reference_coverage:{
      receipt_evidence:{sample_size:250,recorded_exact_receipt:71,memory_without_exact_receipt:76,pending_without_memory:93,unaccounted:10},
      dated_multi_publisher_receipt_evidence:{sample_size:10,recorded_exact_receipt:7,memory_without_exact_receipt:3,pending_without_memory:0,unaccounted:0}
    }};
  const health=scheduler.summarizeDataHealth([remaining,priority],now);
  const rows=new Map(health.rows);
  assert.ok(health.warnings.some(w=>w.includes("Nguồn còn lại")&&w.includes("60 phút")));
  assert.ok(health.warnings.some(w=>w.includes("102 nguồn")));
  assert.equal(rows.get("Mục tệp chưa xác minh: Nguồn còn lại"),"1045");
  assert.equal(rows.get("Mẫu số hiệu quan sát (có biên nhận chính xác)"),"71/250 (28.4%)");
  assert.equal(rows.get("Mẫu đa nguồn có ngày (có biên nhận chính xác)"),"7/10 (70.0%)");
  assert.equal(rows.get("Mẫu số hiệu quan sát (bộ nhớ / chờ / chưa đối chiếu)"),"76 / 93 / 10");
  assert.ok(rows.get("Ý nghĩa mẫu biên nhận").includes("Không phải tỷ lệ đồng bộ"));
  const bad={...priority,observed_reference_coverage:{receipt_evidence:{...priority.observed_reference_coverage.receipt_evidence,recorded_exact_receipt:249}}};
  assert.equal(new Map(scheduler.summarizeDataHealth([bad],now).rows).get("Mẫu số hiệu quan sát"),"Chưa có số liệu biên nhận hợp lệ");
  const empty={...priority,observed_reference_coverage:{receipt_evidence:{sample_size:0,recorded_exact_receipt:0,memory_without_exact_receipt:0,pending_without_memory:0,unaccounted:0}}};
  assert.equal(new Map(scheduler.summarizeDataHealth([empty],now).rows).get("Mẫu số hiệu quan sát"),"Không có mẫu; chưa đo được");
  assert.ok(scheduler.summarizeDataHealth([priority],now).warnings.some(w=>w.includes("Chưa có báo cáo dữ liệu riêng")));
  const full={...remaining,scan_profile:"full",finished_at:"2026-12-26T16:58:00Z",source_outcome_audit:{counts:{coverage_warnings:0,attachments_pending:0}}};
  const overnight=scheduler.summarizeDataHealth([full],Date.parse("2026-12-26T18:00:00Z"));
  assert.equal(overnight.warnings.length,1); // source errors only; no false overnight staleness
  assert.equal(overnight.rows.filter(r=>r[0].startsWith("Nguồn cần đối chiếu:")).length,1);
  assert.equal(new Map(overnight.rows).get("Báo cáo riêng: Ưu tiên"),"2026-12-26T16:58:00Z (2 phút quét)");
}
testLaneSourceAndReceiptHealth();

// Opening monitor must not confuse late cron job placeholders with scanner work.
{
  const opening=Date.parse("2026-12-26T23:00:00Z");
  const skipped={profile:"priority",run:{created_at:"2026-12-26T20:18:35Z"},job:{conclusion:"success",steps:[
    {name:"Check Vietnam scan window before setup",status:"completed",conclusion:"success"},
    {name:"Run priority-source scanner",status:"completed",conclusion:"skipped",started_at:"2026-12-26T20:20:00Z"}
  ]}};
  const queued={profile:"priority",run:{created_at:"2026-12-26T23:12:00Z"},job:{status:"queued",steps:[]}};
  const now=opening+34*60000;
  const missing=scheduler.openingScanHealth([skipped,queued],now);
  assert.ok(missing.warnings.some(w=>w.includes("34 phút")&&w.includes("chưa thấy")));
  assert.equal(new Map(missing.rows).get("Phút từ 06:00 đến bước quét quan sát"),"Chưa đo được");
  assert.equal(scheduler.openingScanHealth([skipped],opening-60000).warnings.length,0);
  assert.equal(scheduler.openingScanHealth([skipped],opening+10*60000).warnings.length,0);
  const actual={profile:"priority",run:{created_at:"2026-12-26T23:12:00Z"},job:{steps:[
    {name:"Run priority-source scanner",status:"in_progress",started_at:"2026-12-26T23:30:00Z"}
  ]}};
  const health=scheduler.openingScanHealth([skipped,queued,actual],now);
  assert.equal(new Map(health.rows).get("Phút từ 06:00 đến bước quét quan sát"),"30");
  assert.ok(health.warnings[0].includes("sau 30 phút"));
  const early={...actual,job:{steps:[{...actual.job.steps[0],started_at:"2026-12-26T23:10:00Z"}]},run:{created_at:"2026-12-26T23:05:00Z"}};
  assert.equal(scheduler.openingScanHealth([early,actual],now).warnings.length,0);
  assert.equal(scheduler.openingScanHealth([actual],opening+90*60000).warnings.length,0);
  const previousReport=Date.parse("2026-12-26T17:04:11Z"); // 00:04 Vietnam
  const late=opening+70*60000;
  const lateReport=scheduler.summarizeDataHealth([{finished_at:new Date(previousReport).toISOString()}],late);
  assert.equal(lateReport.latestReportAt,previousReport);
  const lateMissing=scheduler.openingScanHealth([skipped,queued],late,lateReport.latestReportAt);
  assert.ok(lateMissing.warnings.some(w=>w.includes("70 phút")&&w.includes("báo cáo gần nhất vẫn trước 06:00")));
  assert.equal(scheduler.openingScanHealth([skipped],late).warnings.length,0);
  assert.equal(scheduler.openingScanHealth([skipped],late,opening+20*60000).warnings.length,0);
  assert.equal(scheduler.openingScanHealth([skipped],now,opening+20*60000).warnings.length,0);
  assert.equal(scheduler.openingScanHealth([actual],late,previousReport).warnings.length,0);
  assert.equal(scheduler.openingScanHealth([skipped],late,late+60000).warnings.length,0);
  assert.equal(scheduler.openingScanHealth([skipped],opening-60000,previousReport).warnings.length,0);
}
