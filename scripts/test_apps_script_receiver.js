"use strict";

const fs = require("fs");
const vm = require("vm");

const source = fs.readFileSync("apps_script/Code.gs", "utf8");
const calls = [];
let lockAvailable = true;
const context = {
  console, URL, Set, Map, Date, JSON, String, Number, Math, Object, Array, RegExp,
  LockService: {
    getScriptLock: () => ({
      tryLock: ms => { calls.push(["lock", ms]); return lockAvailable; },
      releaseLock: () => calls.push(["release"])
    })
  },
  PropertiesService: {
    getScriptProperties: () => ({
      getProperty: key => key === "SHEETS_API_TOKEN" ? "test-token" : null,
      setProperty: () => {},
      deleteProperty: () => {}
    })
  },
  SpreadsheetApp: {
    openById: id => { calls.push(["openById", id]); return { target: true }; },
    getActiveSpreadsheet: () => { throw new Error("Active spreadsheet must not be used"); }
  },
  ContentService: {
    createTextOutput: value => ({ text: value, setMimeType() { return this; } }),
    MimeType: { JSON: "application/json" }
  },
  ScriptApp: { getProjectTriggers: () => [], deleteTrigger: () => {} },
  Logger: { log: () => {} },
  Utilities: { formatDate: () => "" }
};

vm.createContext(context);
vm.runInContext(source, context);

// Isolate the receiver contract from Sheets service side effects.
context.xoaTriggerDieuPhoiCu_ = () => {};
context.saveResults_ = (spreadsheet, data) => {
  if (!spreadsheet || spreadsheet.target !== true) throw new Error("Wrong spreadsheet passed to saveResults_");
  if (data.action !== "save_results") throw new Error("Unexpected action");
  return { status: "saved", added: 0 };
};

const response = context.doPost({
  postData: { contents: JSON.stringify({ token: "test-token", action: "save_results" }) }
});
const payload = JSON.parse(response.text);
if (payload.status !== "saved") throw new Error("Receiver did not acknowledge save_results: " + response.text);

const openCall = calls.find(call => call[0] === "openById");
lockAvailable = false;
const busyResponse = context.doPost({
  postData: { contents: JSON.stringify({ token: "test-token", action: "save_results" }) }
});
const busyPayload = JSON.parse(busyResponse.text);
if (busyPayload.status !== "error" || busyPayload.retryable !== true ||
    busyPayload.retry_after_seconds !== 5) {
  throw new Error("Lock contention must be reported as a retryable response");
}

const expectedId = "1hP8ODp5Y3QbRvN8Gt5M4OuvbWH7nkP3pOPk8TdJtfMI";
if (!openCall || openCall[1] !== expectedId) {
  throw new Error("Receiver did not open the configured Google spreadsheet by ID");
}
if (calls.some(call => call[0] === "release") !== true) {
  throw new Error("Script lock was not released");
}

const centralA = context.legacyDocumentIdentity_(
  "12/2026/TT-BCA", "Thông tư của Bộ Công an", "Bộ Công an", "https://mps.gov.vn/a"
);
const centralB = context.legacyDocumentIdentity_(
  "12/2026/TT-BCA", "Thông tư của Bộ Công an", "Bộ Công an", "https://vanban.chinhphu.vn/b"
);
if (centralA !== centralB) {
  throw new Error("Central TT-BCA identity must not be split by source host as if it were local");
}
const localA = context.legacyDocumentIdentity_(
  "12/2026/QĐ-UBND", "Quyết định về học phí tỉnh Đồng Nai", "UBND tỉnh Đồng Nai", "https://dongnai.gov.vn/a"
);
const localB = context.legacyDocumentIdentity_(
  "12/2026/QĐ-UBND", "Quyết định về học phí tỉnh Bình Dương", "UBND tỉnh Bình Dương", "https://binhduong.gov.vn/a"
);
if (localA === localB) {
  throw new Error("Same-number local decisions from different provinces must remain distinct");
}

const memoryWrites = [];
const fakeMemory = {
  getLastRow: () => 1,
  getRange: () => ({ setValues: rows => memoryWrites.push(rows) })
};
const duplicateRows = [
  ["01/12/2026", "Nghị định", "Chính phủ", "Nghị định 413/2026/NĐ-CP", "413/2026/NĐ-CP",
   "https://source-a.gov.vn/413", "fp", "Văn bản quy phạm pháp luật"],
  ["01/12/2026", "Nghị định", "Chính phủ", "Nghị định 413/2026/NĐ-CP", "413/2026/NĐ-CP",
   "https://source-b.gov.vn/413", "fp", "Văn bản quy phạm pháp luật"]
];
const fakeResultSheet = {
  getLastRow: () => 3,
  getRange: () => ({ getDisplayValues: () => duplicateRows })
};
const fakeSpreadsheet = {
  getSheetByName: name => name === "Văn Bản Mới" ? fakeResultSheet : null
};
const migrated = context.backfillLegacyMemory_(fakeSpreadsheet, fakeMemory);
if (migrated !== 1 || memoryWrites.length !== 1 || memoryWrites[0].length !== 1) {
  throw new Error("Legacy memory backfill must not add duplicate issuer-aware identities");
}

const reviewWrites = [];
const reviewUrl = "https://example.gov.vn/doc/1";
const fakeReviewSheet = {
  getLastRow: () => 2,
  getRange: (row, column) => {
    if (row === 2 && column === 5) return { getDisplayValues: () => [[reviewUrl]] };
    if (row === 2 && column === 7) return { setValue: value => reviewWrites.push(value) };
    throw new Error("Unexpected review-sheet range " + row + "," + column);
  }
};
const fakeReviewSpreadsheet = {
  getSheetByName: name => name === "Cần xác minh ngày" ? fakeReviewSheet : null
};
const updatedReviewRows = context.updateReviewDocs_(fakeReviewSpreadsheet, [{
  link: reviewUrl, status: "verified_included", verified_date: "16/11/2026",
  date_basis: "issue_date", attempts: 1
}]);
if (updatedReviewRows !== 1 || !reviewWrites[0].includes("ngày ban hành: 16/11/2026") ||
    !reviewWrites[0].includes("Văn Bản Mới")) {
  throw new Error("Resolved date-review records must be marked in the existing review-sheet reason column");
}
console.log("[APPS SCRIPT TEST] Receiver, deduplication, legacy-memory backfill and review-sheet status updates passed.");


// Archive safety: no deletion without a committed snapshot and exact readback.
let archiveDeletes=0;
const archiveRows=[["01/10/2026 08:00:00","Thông tư","Bộ Y tế","Thông tư 12","12/2026/TT-BYT","https://example.gov.vn/12","fp12","Văn bản quy phạm pháp luật"]];
const archiveGroup={start:2,count:1,rows:archiveRows};
context.previewResultArchive_=()=>({status:"archive_preview",groups:[archiveGroup]});
const unsafeArchiveSheet={getSheetByName:()=>({deleteRows:()=>archiveDeletes++})};
for(const payload of [
  {groups:[archiveGroup],commit_sha:"invalid"},
  {groups:[{...archiveGroup,start:3}],commit_sha:"a".repeat(40),confirm:"ARCHIVE_COMMITTED"}
]){
  let rejected=false;
  try { context.applyResultArchive_(unsafeArchiveSheet,payload); } catch(error) { rejected=true; }
  if(!rejected || archiveDeletes) throw new Error("Archive must fail closed before changing data");
}
console.log("[APPS SCRIPT TEST] Archive rejects uncommitted or changed previews.");

const radarRows = context.buildMissingRadarRows_([
  ["https://example.gov.vn/91","91/2026/TT-BGDDT","Thông tư 91","","Thông tư"],
  ["https://example.gov.vn/99","99/2026/TT-BGDĐT","Thông tư 99","","Thông tư"],
  ["https://example.gov.vn/draft","110/2026/TT-BGDĐT","Dự thảo thông tư","","Dự thảo"],
  ["https://example.gov.vn/old","100/2025/TT-BGDĐT","Thông tư 100","","Thông tư"]
], "2026");
if (radarRows.length !== 1 || radarRows[0][1] !== 99 || radarRows[0][2] !== "91/2026/TT-BGDĐT, 99/2026/TT-BGDĐT" || !radarRows[0][3].split(", ").includes("80/2026/TT-BGDĐT") || radarRows[0][3].split(", ").includes("91/2026/TT-BGDĐT")) {
  throw new Error("Radar must merge known aliases and report only current-year sequence gaps in the 20-number window");
}
const detectedRadar = context.buildMissingRadarRows_([
  ["https://example.gov.vn/99","99/2026/TT-BGDĐT","Thông tư 99","","Thông tư"]
], "2026", [["","Bộ Giáo dục và Đào tạo","Thông tư 101","101/2026/TT-BGDĐT"]]);
if (detectedRadar[0][1] !== 101 || detectedRadar[0][6] !== 99 || detectedRadar[0][5] !== "101/2026/TT-BGDĐT" || !detectedRadar[0][3].includes("100/2026/TT-BGDĐT")) throw new Error("Radar must distinguish discovered frontier from delivered frontier");
console.log("[APPS SCRIPT TEST] Radar alias and sequence window passed.");

const pdfDoc={doc_number:"432/2026/NĐ-CP",doc_type:"Nghị định",link:"https://datafiles.chinhphu.vn/432.pdf",attachment_url:"https://datafiles.chinhphu.vn/432.pdf",attachment_kind:"pdf",date_source:"document_first_page",document_date:"2026-12-01",previous_link:"https://baochinhphu.vn/432.htm"};
const newsRow=["","Nghị định","Chính phủ","Bài tin","432/2026/NĐ-CP",pdfDoc.previous_link,"",""];
const fileRow=[...newsRow];fileRow[5]=pdfDoc.link;
if(context.planPdfCompletion_([newsRow],pdfDoc).status!=="pdf_updated")throw new Error("Existing news row must be upgraded");
if(context.planPdfCompletion_([fileRow],pdfDoc).status!=="pdf_already_present")throw new Error("Retry must be idempotent");
if(context.planPdfCompletion_([],pdfDoc).status!=="pdf_added")throw new Error("Missing row must add verified PDF");
let pdfRejected=false;
try{context.planPdfCompletion_([newsRow],{...pdfDoc,attachment_kind:"html"});}catch(e){pdfRejected=true;}
if(!pdfRejected)throw new Error("Unverified attachment must not upgrade result");
console.log("[APPS SCRIPT TEST] PDF completion plan and retry safety passed.");
