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
const thLower="https://dbndthanhhoa.gov.vn/portal/home/van-ban/details.aspx?v=2292";
const thUpper="https://dbndthanhhoa.gov.vn/portal/Home/van-ban/details.aspx?v=2292";
if(context.normalizeUrl_(thLower)!==thUpper||context.normalizeUrl_(thUpper)!==thUpper)
  throw new Error("Thanh Hoa exact detail alias must match");
if(context.normalizeUrl_(thLower.replace("2292","2293"))===thUpper||
   context.normalizeUrl_(thLower+"&year=2026")===thUpper||
   context.normalizeUrl_(thLower.replace("dbndthanhhoa.gov.vn","other.gov.vn"))===thUpper)
  throw new Error("Avoid merging different Thanh Hoa IDs, query filters or other hosts");

const realSaveResults = context.saveResults_;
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

// Government detail aliases, missing suffix repair, and conflict safety.
const aliasDoc={...pdfDoc,agency:"Chính phủ",previous_link:"https://vanban.chinhphu.vn/?pageid=27160&docid=432&orggroupid=4"};
const officialRow=[...newsRow];officialRow[5]="https://chinhphu.vn/?pageid=27160&docid=432";
const portalRow=[...officialRow];portalRow[2]="Hệ thống Văn bản Chính phủ";portalRow[5]="https://chinhphu.vn/?docid=432&pageid=27160&classid=1";
if(context.planPdfCompletion_([officialRow,portalRow],aliasDoc).row!==2)throw Error("Unique issuer must select the same Government document ID");
if(context.governmentDocumentKey_("https://evil.example/?pageid=27160&docid=432"))throw Error("Unrelated domain must not get a Government alias");
if(context.governmentDocumentKey_("https://chinhphu.vn/?pageid=27160&docid=432&docid=433"))throw Error("Ambiguous IDs must not be canonicalized");
let conflict=false;try{context.planPdfCompletion_([officialRow,portalRow],{...aliasDoc,agency:"Unknown"});}catch(e){conflict=true;}
if(!conflict)throw Error("Ambiguous legacy rows must remain untouched");
const education={...pdfDoc,doc_number:"101/2026/TT-BGDĐT",doc_type:"Thông tư",previous_link:"https://moet.gov.vn/doc/101"};
const truncated=["","Thông tư","Bộ Giáo dục và Đào tạo","Thông tư số 101/2026/TT-BGDĐT sửa đổi chương trình","101/2026/TT-BGD",education.previous_link,"",""];
if(context.planPdfCompletion_([truncated],education).status!=="pdf_updated")throw Error("Matching own-title evidence must repair truncated number");
const truncatedAlreadyPDF=[...truncated];truncatedAlreadyPDF[5]=education.link;
if(context.planPdfCompletion_([truncatedAlreadyPDF],education).status!=="pdf_updated")throw Error("Existing PDF with truncated reference still requires number repair");
const genericRow=[...portalRow];genericRow[1]="Quy định";genericRow[4]="432/2026/NĐ-CP 01/12/2026";
if(context.planPdfCompletion_([genericRow],aliasDoc).status!=="pdf_updated")throw Error("Verified Government alias with exact number may repair generic legacy type");
const unrelatedGeneric=[...genericRow];unrelatedGeneric[4]="431/2026/NĐ-CP";
let genericConflict=false;try{context.planPdfCompletion_([unrelatedGeneric],aliasDoc);}catch(e){genericConflict=true;}
if(!genericConflict)throw Error("Legacy generic type cannot override mismatched number");
const mismatched=[...officialRow];mismatched[4]="431/2026/NĐ-CP";
conflict=false;try{context.planPdfCompletion_([mismatched],aliasDoc);}catch(e){conflict=true;}
if(!conflict)throw Error("Government ID already assigned to a different number must be rejected");
let snapshotReads=0;
context.readPdfSnapshot_=()=>{snapshotReads++;return {rows:[],saved:[]};};
context.completePdf_=(_ss,d,snap)=>{if(!snap)throw Error("Missing snapshot");if(d.doc_number==="431/2026/NĐ-CP")throw Error("Nhiều dòng cùng số hiệu");return {status:"pdf_updated",doc_number:d.doc_number,link:d.link};};
const batch=context.completePdfBatch_({},[pdfDoc,{...pdfDoc,doc_number:"431/2026/NĐ-CP"},{...pdfDoc,doc_number:"433/2026/NĐ-CP"}]);
if(batch.results.length!==3||batch.results[0].status!=="pdf_updated"||batch.results[1].error_code!=="DUPLICATE_ROWS"||batch.results[2].status!=="pdf_updated"||snapshotReads!==2)throw Error("Batch must isolate errors and refresh snapshot after failure");
console.log("[APPS SCRIPT TEST] Government aliases, truncated reference, partial PDF batch receipts and snapshot isolation passed.");

lockAvailable=true;
context.earlyReview_=(ss,data)=>({status:"early_review_saved",added:1,received:1,links:data.review_docs.map(d=>d.link)});
const early=JSON.parse(context.doPost({postData:{contents:JSON.stringify({token:"test-token",action:"early_review",review_docs:[{title:"Test",link:"https://chinhphu.vn/?docid=1"}]})}}).text);
if(early.status!=="early_review_saved"||early.links.length!==1)throw Error("Fast review action failed");
const noAuth=JSON.parse(context.doPost({postData:{contents:JSON.stringify({action:"early_review"})}}).text);
if(noAuth.status!=="error")throw Error("Early review must require receiver token");

/* Real audited identity repair manifest, exact legacy rows, and safety gates. */
const crypto=require("crypto");
context.Utilities.DigestAlgorithm={SHA_256:"sha256"};
context.Utilities.computeDigest=(_alg,value)=>Array.from(crypto.createHash("sha256").update(value).digest());
context.SpreadsheetApp.flush=()=>{};
const repairManifest=JSON.parse(fs.readFileSync("pdf_identity_repair_manifest.json","utf8")).repairs;
const resultRows=repairManifest.map(e=>["",e.ref.endsWith("/NĐ-CP")?"Nghị định":"Thông tư","Hệ thống Văn bản Chính phủ",e.title,e.old_number,e.url,e.fingerprint,"Văn bản quy phạm pháp luật"]);
const memoryRows=repairManifest.map(e=>[e.url,e.old_number,e.title.toLowerCase(),e.fingerprint,e.ref.endsWith("/NĐ-CP")?"Nghị định":"Thông tư","2026-12-03",e.memory_identity,""]);
const planRepair=context.planPdfIdentityRepair_(resultRows,memoryRows,repairManifest);
if(planRepair.length!==7)throw Error("Seven audited legacy rows must have exact plans");
function shouldReject(rs,ms,rr) {
  let rejected=false;
  try{context.planPdfIdentityRepair_(rs,ms,rr);}catch(e){rejected=true;}
  if(!rejected)throw Error("Unsafe identity repair was accepted");
}
const clone=v=>JSON.parse(JSON.stringify(v));
let changed=clone(resultRows);changed[0][6]="wrong-fingerprint";shouldReject(changed,memoryRows,repairManifest);
changed=clone(memoryRows);changed[0][6]="wrong-identity";shouldReject(resultRows,changed,repairManifest);
changed=clone(memoryRows);changed[0][7]="archived:"+"a".repeat(40);shouldReject(resultRows,changed,repairManifest);
shouldReject([...resultRows,resultRows[0]],memoryRows,repairManifest);
let bad=clone(repairManifest);bad[0].catalog_url="https://chinhphu.vn/?pageid=27160&docid=999";shouldReject(resultRows,memoryRows,bad);
bad=clone(repairManifest);bad[5].pdf_url="https://datafiles.chinhphu.vn/other.pdf";shouldReject(resultRows,memoryRows,bad);
bad=clone(repairManifest);bad[0].pdf_sha256="not-evidence";shouldReject(resultRows,memoryRows,bad);
bad=clone(repairManifest);bad[6].verified_title="Sửa đổi một thông tư khác";shouldReject(resultRows,memoryRows,bad);
// Exercise full preview/apply using a memory sheet mock; no deletion or
// unrelated writes. A rejected stale digest must leave tables unchanged.
function mockSheet(data) {
  const v=clone(data);
  return {v,getLastRow:()=>v.length,getRange:(r,c,n=1,w=1)=>({
    getDisplayValues:()=>Array.from({length:n},(_,i)=>Array.from({length:w},(_,j)=>String(v[r+i-1]?.[c+j-1]??""))),
    setValues:values=>{values.forEach((line,i)=>{v[r+i-1]??=[];line.forEach((value,j)=>v[r+i-1][c+j-1]=value);});},
    setValue:value=>{v[r-1][c-1]=value;},setNumberFormat:()=>{}
  })};
}
const resultMock=mockSheet([Array(8).fill("header"),...resultRows]);
const memoryMock=mockSheet([Array(8).fill("header"),...memoryRows]);
const tables={"Văn Bản Mới":resultMock,"_Bộ Nhớ Văn Bản":memoryMock};
const repairSS={getSheetByName:k=>tables[k]||null,insertSheet:k=>tables[k]=mockSheet([])};
const preview=context.pdfIdentityRepair_(repairSS,{repairs:repairManifest},false);
if(preview.count!==7||tables["_Nhật ký sửa định danh PDF"])throw Error("Preview must not write");
let stale=false;
try{context.pdfIdentityRepair_(repairSS,{repairs:repairManifest,confirm:"REPAIR_PDF_IDENTITY",digest:"bad"},true);}catch(e){stale=true;}
if(!stale||tables["_Nhật ký sửa định danh PDF"]||resultMock.v[1][4]!==repairManifest[0].old_number)throw Error("Stale repair must not write");
const applied=context.pdfIdentityRepair_(repairSS,{repairs:repairManifest,confirm:"REPAIR_PDF_IDENTITY",digest:preview.digest},true);
if(applied.count!==7||tables["_Nhật ký sửa định danh PDF"].getLastRow()!==8)throw Error("Audited rows must be backed up and corrected");
for(let i=0;i<repairManifest.length;i++){
  if(resultMock.v[i+1][4]!==repairManifest[i].ref||memoryMock.v[i+1][1]!==repairManifest[i].ref||resultMock.v[i+1][5]!==repairManifest[i].url)throw Error("Repair changed wrong data");
}
if(context.pdfIdentityRepair_(repairSS,{repairs:repairManifest,confirm:"REPAIR_PDF_IDENTITY",digest:preview.digest},true).count!==0)throw Error("Repair retry must be idempotent");
console.log("[APPS SCRIPT TEST] Seven scoped number repairs, exact preview, backup, readback, idempotence and stale rejection passed.");

const backupFailResult=mockSheet([Array(8).fill("header"),...resultRows]);
const backupFailMemory=mockSheet([Array(8).fill("header"),...memoryRows]);
const backupFailTables={"Văn Bản Mới":backupFailResult,"_Bộ Nhớ Văn Bản":backupFailMemory};
const badJournalSS={getSheetByName:k=>backupFailTables[k]||null,insertSheet:k=>{
  const sh=mockSheet([]),get=sh.getRange;
  sh.getRange=(r,c,n,w)=>{const range=get(r,c,n,w);if(r>1)range.setValues=()=>{};return range;};
  return backupFailTables[k]=sh;
}};
let backupRejected=false;
try{context.pdfIdentityRepair_(badJournalSS,{repairs:repairManifest,confirm:"REPAIR_PDF_IDENTITY",digest:preview.digest},true);}
catch(e){backupRejected=true;}
if(!backupRejected||backupFailResult.v[1][4]!==repairManifest[0].old_number||backupFailMemory.v[1][1]!==repairManifest[0].old_number)
  throw Error("Failed backup must not modify either production table");


/* Exact central issuer repair: metadata only, no old key or row removal. */
const issuerManifest=JSON.parse(fs.readFileSync("central_issuer_repair_manifest.json","utf8")).repairs;
const issuerRows=issuerManifest.map(e=>["",e.doc_type,e.old_agency,e.title,e.ref,e.url,e.fingerprint,"Văn bản quy phạm pháp luật"]);
const issuerMemory=issuerManifest.map(e=>[e.url,e.ref,e.memory_title,e.fingerprint,e.doc_type,"2026-12-28",e.memory_identity,""]);
const pdf66=issuerManifest.find(e=>e.ref==="66/2026/TT-BYT");
issuerMemory.push([pdf66.catalog_url,pdf66.ref,pdf66.memory_title,pdf66.fingerprint,pdf66.doc_type,"2026-12-28",pdf66.memory_identity,""]);
if(JSON.parse(context.doGet().text).central_issuer_repair!==1)throw Error("Missing issuer repair capability");
if(context.planCentralIssuerRepair_(issuerRows,issuerMemory,issuerManifest).filter(p=>p.needs_change).length!==12)throw Error("Twelve exact audited issuer rows must be planned");
function rejectIssuer(rs,ms,rr) {
  let rejected=false;try{context.planCentralIssuerRepair_(rs,ms,rr);}catch(e){rejected=true;}
  if(!rejected)throw Error("Unsafe issuer correction accepted");
}
let isBad=clone(issuerRows);isBad[0][6]="changed";rejectIssuer(isBad,issuerMemory,issuerManifest);
isBad=clone(issuerRows);isBad[0][2]="Cơ quan ban hành khác";rejectIssuer(isBad,issuerMemory,issuerManifest);
isBad=clone(issuerMemory);isBad[0][7]="archived:"+"a".repeat(40);rejectIssuer(issuerRows,isBad,issuerManifest);
isBad=clone(issuerMemory);isBad[0][6]="wrong identity";rejectIssuer(issuerRows,isBad,issuerManifest);
rejectIssuer([...issuerRows,issuerRows[0]],issuerMemory,issuerManifest);
isBad=clone(issuerManifest);isBad[0].agency="Bộ Tài chính";rejectIssuer(issuerRows,issuerMemory,isBad);
isBad=clone(issuerManifest);isBad[0].catalog_url="https://chinhphu.vn/?pageid=27160&docid=999";rejectIssuer(issuerRows,issuerMemory,isBad);
isBad=clone(issuerManifest);isBad.find(e=>e.ref==="66/2026/TT-BYT").pdf_sha256="a".repeat(64);rejectIssuer(issuerRows,issuerMemory,isBad);
const issuerResultMock=mockSheet([Array(8).fill("header"),...issuerRows]);
const issuerMemoryMock=mockSheet([Array(8).fill("header"),...issuerMemory]);
const issuerTables={"Văn Bản Mới":issuerResultMock,"_Bộ Nhớ Văn Bản":issuerMemoryMock};
const issuerSS={getSheetByName:k=>issuerTables[k]||null,insertSheet:k=>issuerTables[k]=mockSheet([])};
const issuerPreview=context.centralIssuerRepair_(issuerSS,{repairs:issuerManifest},false);
if(issuerPreview.count!==12||issuerTables["_Nhật ký sửa cơ quan văn bản"])throw Error("Issuer preview changed data");
let issuerStale=false;
try{context.centralIssuerRepair_(issuerSS,{repairs:issuerManifest,confirm:"REPAIR_CENTRAL_ISSUER",digest:"stale"},true);}catch(e){issuerStale=true;}
if(!issuerStale||issuerTables["_Nhật ký sửa cơ quan văn bản"])throw Error("Stale preview accepted");
const expectedIssuerRows=issuerRows.map((row,i)=>{const copy=row.slice();copy[2]=issuerManifest[i].agency;return copy;});
const issuerApplied=context.centralIssuerRepair_(issuerSS,{repairs:issuerManifest,confirm:"REPAIR_CENTRAL_ISSUER",digest:issuerPreview.digest},true);
if(issuerApplied.count!==12||issuerApplied.verified.length!==12||issuerTables["_Nhật ký sửa cơ quan văn bản"].getLastRow()!==13||
   JSON.stringify(issuerResultMock.v.slice(1))!==JSON.stringify(expectedIssuerRows)||
   JSON.stringify(issuerMemoryMock.v.slice(1))!==JSON.stringify(issuerMemory))throw Error("Issuer repair changed non-issuer fields or missed backup");
const freshIssuer=context.centralIssuerRepair_(issuerSS,{repairs:issuerManifest},false);
if(freshIssuer.count!==0||context.centralIssuerRepair_(issuerSS,{repairs:issuerManifest,confirm:"REPAIR_CENTRAL_ISSUER",digest:freshIssuer.digest},true).verified.length!==12)
  throw Error("Idempotent repair must still verify actual agency cells");
const badIssuerResult=mockSheet([Array(8).fill("header"),...issuerRows]);
const badIssuerMemory=mockSheet([Array(8).fill("header"),...issuerMemory]);
const badIssuerTables={"Văn Bản Mới":badIssuerResult,"_Bộ Nhớ Văn Bản":badIssuerMemory};
const badIssuerSS={getSheetByName:k=>badIssuerTables[k]||null,insertSheet:k=>{
  const sh=mockSheet([]),get=sh.getRange;
  sh.getRange=(r,c,n,w)=>{const range=get(r,c,n,w);if(r>1)range.setValues=()=>{};return range;};
  return badIssuerTables[k]=sh;
}};
let badBackupRejected=false;try{context.centralIssuerRepair_(badIssuerSS,{repairs:issuerManifest,confirm:"REPAIR_CENTRAL_ISSUER",digest:issuerPreview.digest},true);}
catch(e){badBackupRejected=true;}
if(!badBackupRejected||JSON.stringify(badIssuerResult.v.slice(1))!==JSON.stringify(issuerRows))throw Error("Failed issuer backup modified production rows");
console.log("[APPS SCRIPT TEST] Twelve exact issuer repairs; backup, full readback, unchanged memory, stale and idempotent guards passed.");

// Additional audited records remain three small, explicit batches, never
// one broad mutating call. Each has its own preview/backup/readback.
const extraBatches=JSON.parse(fs.readFileSync("central_issuer_repair_additional_manifest.json","utf8")).batches;
if(JSON.parse(context.doGet().text).central_issuer_repair_batches!==1)throw Error("Missing batch capability");
if(extraBatches["additional-ministry"].length!==4||extraBatches["additional-vpqh"].length!==10)
  throw Error("Unexpected audited scopes");
for(const batch of Object.values(extraBatches)){
  const rs=batch.map(e=>["",e.doc_type,e.old_agency,e.title,e.ref,e.url,e.fingerprint,"Văn bản quy phạm pháp luật"]);
  const ms=batch.map(e=>[e.url,e.ref,e.memory_title,e.fingerprint,e.doc_type,"2026-12-28",e.memory_identity,""]);
  const rMock=mockSheet([Array(8).fill("header"),...rs]),mMock=mockSheet([Array(8).fill("header"),...ms]);
  const tables={"Văn Bản Mới":rMock,"_Bộ Nhớ Văn Bản":mMock};
  const ss={getSheetByName:k=>tables[k]||null,insertSheet:k=>tables[k]=mockSheet([])};
  const before=context.centralIssuerRepair_(ss,{repairs:batch},false);
  if(before.count!==batch.length||tables["_Nhật ký sửa cơ quan văn bản"])throw Error("Batch preview changed data");
  let bad=clone(batch);bad[0].fingerprint="f".repeat(64);rejectIssuer(rs,ms,bad);
  bad=clone(batch);bad[0].catalog_url="https://chinhphu.vn/?pageid=27160&docid=999&classid=0";rejectIssuer(rs,ms,bad);
  let stale=false;try{context.centralIssuerRepair_(ss,{repairs:batch,confirm:"REPAIR_CENTRAL_ISSUER",digest:"stale"},true);}catch(e){stale=true;}
  if(!stale||tables["_Nhật ký sửa cơ quan văn bản"])throw Error("Batch stale preview accepted");
  const applied=context.centralIssuerRepair_(ss,{repairs:batch,confirm:"REPAIR_CENTRAL_ISSUER",digest:before.digest},true);
  const expected=rs.map((row,i)=>{const r=row.slice();r[2]=batch[i].agency;return r;});
  if(applied.count!==batch.length||applied.verified.length!==batch.length||
      tables["_Nhật ký sửa cơ quan văn bản"].getLastRow()!==batch.length+1||
      JSON.stringify(rMock.v.slice(1))!==JSON.stringify(expected)||
      JSON.stringify(mMock.v.slice(1))!==JSON.stringify(ms))throw Error("Batch mutated outside agency or failed readback");
  const repeat=context.centralIssuerRepair_(ss,{repairs:batch},false);
  if(repeat.count!==0||context.centralIssuerRepair_(ss,{repairs:batch,confirm:"REPAIR_CENTRAL_ISSUER",digest:repeat.digest},true).verified.length!==batch.length)
      throw Error("Batch idempotent actual readback failed");
}
rejectIssuer([],[],[...issuerManifest,...extraBatches["additional-ministry"]]);
console.log("[APPS SCRIPT TEST] Additional 4 + 10 exact issuer batch repairs; separate preview, backup/readback, stale/oversize guards passed.");

// Exact local 74 correction: no second visible row, retain old URL alias.
const localRepair=JSON.parse(fs.readFileSync("local_identity_repair_manifest.json","utf8")).repair;
const le=localRepair;
if(JSON.parse(context.doGet().text).local_identity_repair!==1)throw Error("Missing local repair capability");
const oldLocal=["",le.doc_type,le.old_agency,le.old_title,le.old_number,le.old_url,le.old_fingerprint,le.category];
const oldLocalMemory=[le.old_url,le.old_number,le.old_memory_title,le.old_fingerprint,le.doc_type,"28/12/2026 19:08:47",le.old_identity,""];
const unrelated=["","Nghị quyết","HĐND tỉnh Lâm Đồng","Nước sạch nông thôn",le.ref,"https://example.gov.vn/other","otherfingerprint","Văn bản quy phạm pháp luật"];
const unrelatedMemory=[unrelated[5],le.ref,unrelated[3].toLowerCase(),unrelated[6],unrelated[1],"25/12/2026","number:"+le.ref+"|issuer:NQ-HĐND|locality:lâm đồng|authority:hđnd",""];
const localRs=[oldLocal,unrelated],localMs=[oldLocalMemory,unrelatedMemory];
function rejectLocal(rs,ms,e=le){
  let reject=false;try{context.planLocalIdentityRepair_(rs,ms,e);}catch(err){reject=true;}
  if(!reject)throw Error("Unsafe local repair accepted");
}
rejectLocal(localRs,localMs,{...le,ref:"75/2026/NQ-HĐND"});
rejectLocal([...localRs,[...unrelated.slice(0,2),"HĐND tỉnh An Giang",le.title,le.ref,"https://example.gov.vn/dup",le.fingerprint,le.category]],localMs);
rejectLocal(localRs,[...localMs,[le.pdf_url,le.ref,le.memory_title,le.fingerprint,le.doc_type,oldLocalMemory[5],le.identity,""]]);
const rLocal=mockSheet([Array(8).fill("header"),...localRs]),mLocal=mockSheet([Array(8).fill("header"),...localMs]);
const localTables={"Văn Bản Mới":rLocal,"_Bộ Nhớ Văn Bản":mLocal};
const localSS={getSheetByName:k=>localTables[k]||null,insertSheet:k=>localTables[k]=mockSheet([])};
const lp=context.localIdentityRepair_(localSS,{repair:le},false);
if(lp.count!==1||localTables["_Nhật ký sửa định danh địa phương"])throw Error("Local preview mutated data");
let localStale=false;try{context.localIdentityRepair_(localSS,{repair:le,confirm:"REPAIR_LOCAL_IDENTITY",digest:"stale"},true);}catch(err){localStale=true;}
if(!localStale||localTables["_Nhật ký sửa định danh địa phương"])throw Error("Stale local preview accepted");
const lout=context.localIdentityRepair_(localSS,{repair:le,confirm:"REPAIR_LOCAL_IDENTITY",digest:lp.digest},true);
const newLocal=["",le.doc_type,le.agency,le.title,le.ref,le.pdf_url,le.fingerprint,le.category];
const aliasOld=[le.old_url,le.ref,le.memory_title,le.fingerprint,le.doc_type,oldLocalMemory[5],le.identity,""];
const aliasPdf=[le.pdf_url,...aliasOld.slice(1)];
if(lout.count!==1||lout.verified.identity!==le.identity||
    JSON.stringify(rLocal.v.slice(1))!==JSON.stringify([newLocal,unrelated])||
    JSON.stringify(mLocal.v.slice(1))!==JSON.stringify([aliasOld,unrelatedMemory,aliasPdf])||
    localTables["_Nhật ký sửa định danh địa phương"].getLastRow()!==2)throw Error("Local correction lost row, alias or backup");
const freshLocal=context.localIdentityRepair_(localSS,{repair:le},false);
if(freshLocal.count!==0||context.localIdentityRepair_(localSS,{repair:le,confirm:"REPAIR_LOCAL_IDENTITY",digest:freshLocal.digest},true).verified.pdf_url!==le.pdf_url)
  throw Error("Local idempotent readback failed");
rejectLocal(localRs,[aliasOld,unrelatedMemory,aliasPdf]);
console.log("[APPS SCRIPT TEST] One exact An Giang identity repair; existing row, old and PDF aliases, unrelated provinces, stale/partial guards passed.");


// KCB 4031 real OCR metadata error: exact same URL, no second row.
const ke=JSON.parse(fs.readFileSync("kcb_metadata_repair_manifest.json","utf8")).repair;
if(JSON.parse(context.doGet().text).kcb_metadata_repair!==1)throw Error("Missing KCB repair capability");
const kr=["",ke.doc_type,ke.old_agency,ke.old_title,ke.old_number,ke.url,ke.old_fingerprint,ke.category];
const km=[ke.url,ke.old_number,ke.old_memory_title,ke.old_fingerprint,ke.doc_type,"25/12/2026 16:42:50",ke.old_identity,""];
const kn=["",ke.doc_type,ke.agency,ke.title,ke.ref,ke.url,ke.fingerprint,ke.category];
const kmm=[ke.url,ke.ref,ke.memory_title,ke.fingerprint,ke.doc_type,km[5],ke.identity,""];
function rejectKcb(rs,ms,e=ke){
  let refused=false;try{context.planKcbMetadataRepair_(rs,ms,e);}catch(err){refused=true;}
  if(!refused)throw Error("Unsafe KCB correction accepted");
}
rejectKcb([kr],[km],{...ke,ref:"4032/QĐ-BYT"});
rejectKcb([kr],[kmm]);rejectKcb([kn],[km]);
rejectKcb([kr,kr],[km]);rejectKcb([kr],[km,km]);
rejectKcb([kr,[...kn.slice(0,5),"https://example.gov.vn/other",...kn.slice(6)]],[km]);
rejectKcb([kr],[km,[ "https://example.gov.vn/other",...kmm.slice(1)]]);
rejectKcb([kr],[ [...km.slice(0,7),"archived:abc"] ]);
const krs=mockSheet([Array(8).fill("header"),kr,unrelated]), kms=mockSheet([Array(8).fill("header"),km,unrelatedMemory]);
const kt={"Văn Bản Mới":krs,"_Bộ Nhớ Văn Bản":kms},kss={getSheetByName:k=>kt[k]||null,insertSheet:k=>kt[k]=mockSheet([])};
const kp=context.kcbMetadataRepair_(kss,{repair:ke},false);
if(kp.count!==1||kt["_Nhật ký sửa metadata KCB"])throw Error("KCB preview changed data");
let kstale=false;try{context.kcbMetadataRepair_(kss,{repair:ke,confirm:"REPAIR_KCB_METADATA",digest:"stale"},true);}catch(err){kstale=true;}
if(!kstale||kt["_Nhật ký sửa metadata KCB"])throw Error("Stale KCB preview accepted");
const kout=context.kcbMetadataRepair_(kss,{repair:ke,confirm:"REPAIR_KCB_METADATA",digest:kp.digest},true);
if(kout.count!==1||kout.verified.identity!==ke.identity||
    JSON.stringify(krs.v.slice(1))!==JSON.stringify([kn,unrelated])||
    JSON.stringify(kms.v.slice(1))!==JSON.stringify([kmm,unrelatedMemory])||
    kt["_Nhật ký sửa metadata KCB"].getLastRow()!==2)throw Error("KCB repair changed unrelated row or lacked backup");
const knp=context.kcbMetadataRepair_(kss,{repair:ke},false);
if(knp.count!==0||context.kcbMetadataRepair_(kss,{repair:ke,confirm:"REPAIR_KCB_METADATA",digest:knp.digest},true).verified.ref!==ke.ref)
  throw Error("KCB recovery readback failed");
console.log("[APPS SCRIPT TEST] Exact KCB OCR metadata repair; same URL, unique rows, backup, stale/mixed and readback guards passed.");

// Party portal navigation is comparison-only at the shared receiver. The
// exact raw links, historical fingerprints, archive keys and echo contract stay intact.
const party="https://dangcongsan.vn/van-ban-cua-dang/huong-dan-so-27-hd-btgtw-ngay-24-12-2026.html";
const menu="menuId=6825579653d58aefae04bfb5", category="categoryId=1902447";
const nav=party+"?"+menu;
if(context.resultComparisonLink_(nav)!==party ||
   context.resultComparisonLink_(party+"?"+menu+"&"+category)!==party+"?"+category ||
   context.resultComparisonLink_(party+"?"+category+"&"+menu)!==party+"?"+category ||
   context.normalizeUrl_(nav)!==nav)throw Error("Known Party navigation alias must be comparison only");
for(const link of [
  party+"?menuId=other", party+"?"+menu+"&id=123", party+"?"+menu+"&"+menu,
  party+"?"+menu+"&categoryId=99", nav.replace("https:","http:"),
  nav.replace("dangcongsan.vn","example.gov.vn"),nav.replace("/van-ban-cua-dang/","/tin-hoat-dong/")
]){
  if(context.resultComparisonLink_(link)!==context.normalizeUrl_(link))
    throw Error("Unexpected Party URL must not be collapsed");
}
const partyRow=["","Hướng dẫn","Ban Tuyên giáo Trung ương","Hướng dẫn thử nghiệm","",party,"fp-old","Văn bản khác"];
const partyMemory=[party,"","hướng dẫn thử nghiệm","fp-old","Hướng dẫn","","url:"+party,""];
const incomingParty={link:nav,identity:"url:"+nav,title:"Hướng dẫn thử nghiệm",doc_type:"Hướng dẫn",agency:"Ban Tuyên giáo Trung ương",fingerprint:"fp-other"};
function partyTables(results,memories) {
  const rs=mockSheet([Array(8).fill("header"),...results]);
  const ms=mockSheet([Array(8).fill("header"),...memories]);
  for(const sh of [rs,ms]){
    sh.insertRowsAfter=(row,n)=>sh.v.splice(row,0,...Array.from({length:n},()=>Array(8).fill("")));
    const gr=sh.getRange;
    sh.getRange=(...args)=>({...gr(...args),getDisplayValue:()=>gr(...args).getDisplayValues()[0][0],getBackground:()=>"#cfe2f3"});
  }
  return {rs,ms,ss:{getSheetByName:name=>name==="Văn Bản Mới"?rs:name==="_Bộ Nhớ Văn Bản"?ms:null}};
}
context.saveReviewDocs_=()=>0;context.updateReviewDocs_=()=>0;context.formatBatchRows_=()=>{};
let pt=partyTables([partyRow],[partyMemory]);
const beforeParty=JSON.stringify([pt.rs.v,pt.ms.v]);
const duplicateParty=realSaveResults(pt.ss,{new_docs:[incomingParty]});
if(duplicateParty.added!==0||duplicateParty.repaired_memory_only!==0||
   JSON.stringify([pt.rs.v,pt.ms.v])!==beforeParty)throw Error("Alternate Party link must not add a row or rewrite old data");
const lookupParty=context.deliveryAudit_(pt.ss,{documents:[
  incomingParty,{...incomingParty,link:party,identity:"url:"+party},
  {...incomingParty,link:party+"?menuId=unknown",identity:"url:"+party+"?menuId=unknown"},
  {...incomingParty,link:party+"?"+category+"&"+menu,identity:"url:"+party+"?"+category+"&"+menu}]});
if(lookupParty.results.map(r=>r.status).join(",")!=="alias_visible,visible,missing,missing"||
   lookupParty.results[0].link!==nav)throw Error("Party readback must match visible alias, but echo requested raw URL");
pt=partyTables([],[]);
const freshParty=realSaveResults(pt.ss,{new_docs:[incomingParty,{...incomingParty,link:party,identity:"url:"+party}]});
if(freshParty.added!==1||pt.rs.v.length!==2||pt.ms.v.length!==2||pt.rs.v[1][5]!==nav||pt.ms.v[1][0]!==nav)
  throw Error("Two workers presenting the same Party detail must add exactly one row and preserve raw links");
pt=partyTables([],[partyMemory.map((value,index)=>index===7?"archived:"+"a".repeat(40):value)]);
if(realSaveResults(pt.ss,{new_docs:[incomingParty]}).added!==0||
   context.deliveryAudit_(pt.ss,{documents:[incomingParty]}).results[0].status!=="archived"||pt.rs.v.length!==1)
  throw Error("Party alternate route must not restore an archived document");
console.log("[APPS SCRIPT TEST] Party alias receiver duplicate, exact echo, same-batch and archive non-resurrection passed.");

// All 10 legacy pairs are exact, independently audited public legal records.
// Check mirror drift and exercise the actual save_results/delivery_audit code
// against the pre-duplicate state, without rewriting either historic table.
const agAudit=JSON.parse(fs.readFileSync("angiang_legacy_identity_audits.json","utf8"));
const agRows=Object.values(agAudit.legacy_rows);
const agEmbedded=vm.runInContext("ANGIANG_LEGACY_COMPARISONS_",context);
const agExpected=agRows.map(a=>[a.link,a.doc_number,a.agency,a.title,a.fingerprint,
  a.legacy_key,a.canonical_identity,agAudit.proofs[a.doc_number].issue_date]);
if(JSON.stringify(agEmbedded)!==JSON.stringify(agExpected)||
   JSON.parse(context.doGet().text).angiang_legacy_comparison!==1)
  throw Error("Receiver and audited manifest must match exactly");
function agFixture(a){
  const proof=agAudit.proofs[a.doc_number], type=a.doc_number.includes("/NQ-")?"Nghị quyết":"Quyết định";
  return {v:["",type,a.agency,a.title,a.doc_number,a.link,a.fingerprint,"Văn bản địa phương"],
    m:[a.link,a.doc_number,a.title.toLowerCase(),a.fingerprint,type,"",a.legacy_key,""],
    incoming:{link:context.resultComparisonLink_(proof.detail_url)===context.resultComparisonLink_(a.link)?proof.original_pdf_url:proof.detail_url,identity:a.canonical_identity,doc_number:a.doc_number,
      title:type+" "+a.doc_number,agency:proof.agency,doc_type:type,document_date:proof.issue_date,
      fingerprint:"incoming-fingerprint"}};
}
for(const a of agRows){
  const x=agFixture(a);
  const tab=partyTables([x.v],[x.m]);
  const before=JSON.stringify([tab.rs.v,tab.ms.v]);
  const out=realSaveResults(tab.ss,{new_docs:[x.incoming]});
  const audit=context.deliveryAudit_(tab.ss,{documents:[x.incoming]}).results[0];
  if(out.added!==0||out.repaired_memory_only!==0||audit.status!=="alias_visible"||
      audit.link!==x.incoming.link||audit.identity!==x.incoming.identity||
      JSON.stringify([tab.rs.v,tab.ms.v])!==before)
    throw Error("Exact An Giang pair must prevent both writes, preserving all legacy data: "+a.link);
  const negatives=[
    [x.v.map((v,i)=>i===6?"changed":v),x.m],
    [x.v.map((v,i)=>i===2?"UBND tỉnh khác":v),x.m],
    [x.v.map((v,i)=>i===3?"Changed subject":v),x.m],
    [x.v.map((v,i)=>i===4?"999/2026/QĐ-UBND":v),x.m],
    [x.v,x.m.map((v,i)=>i===3?"changed":v)],
    [x.v,x.m.map((v,i)=>i===2?"changed":v)],
    [x.v,x.m.map((v,i)=>i===6?"changed":v)],
    [x.v,x.m.map((v,i)=>i===7?"archived:"+"a".repeat(40):v)]
  ];
  for(const [v,m] of negatives){
    if(context.angiangLegacyComparisons_([v],[m]).size!==0)
      throw Error("Changed visible/hidden evidence must fail closed");
    const missing=partyTables([v],[m]);
    if(context.deliveryAudit_(missing.ss,{documents:[x.incoming]}).results[0].status!=="missing")
      throw Error("Changed audit evidence must not manufacture an alias receipt");
  }
  for(const [vs,ms] of [[[x.v],[]],[[],[x.m]],[[x.v,x.v],[x.m]],[[x.v],[x.m,x.m]]]){
    if(context.angiangLegacyComparisons_(vs,ms).size!==0)
      throw Error("A single-sided or ambiguous old row is not proof");
  }
  if(context.deliveryAudit_(tab.ss,{documents:[{...x.incoming,doc_number:"999/2026/QĐ-UBND"}]}).results[0].status!=="missing"||
     context.deliveryAudit_(tab.ss,{documents:[{...x.incoming,document_date:"2026-10-01"}]}).results[0].status!=="missing")
    throw Error("Wrong ref or contradictory date must not earn audited alias receipt");
}
const allAg=agRows.map(agFixture);
const agPre=partyTables(allAg.map(x=>x.v),allAg.map(x=>x.m));
const agDocs=[...new Map(allAg.map(x=>[x.incoming.identity,x.incoming])).values()];
const agBefore=JSON.stringify([agPre.rs.v,agPre.ms.v]);
const agResult=realSaveResults(agPre.ss,{new_docs:agDocs});
if(agDocs.length!==8||agResult.added||agResult.repaired_memory_only||
   context.deliveryAudit_(agPre.ss,{documents:agDocs}).results.some(x=>x.status!=="alias_visible")||
   JSON.stringify([agPre.rs.v,agPre.ms.v])!==agBefore)
  throw Error("All eight independently verified canonical IDs should match the ten existing pairs");
const sameNumberOtherProvince={...agDocs[0],identity:agDocs[0].identity.replace("an giang","dong nai"),
  agency:"HĐND tỉnh Đồng Nai",link:"https://dongnai.gov.vn/other-document"};
if(realSaveResults(agPre.ss,{new_docs:[sameNumberOtherProvince]}).added!==1)
  throw Error("Same number in other province must not be held by An Giang audit");
for(const item of ["471","484"]){
  const base="https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?";
  const query="loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt&itemID="+item;
  const plain=base+query, nav=base+"lname=QuanLyVanBan&"+query;
  if(context.resultComparisonLink_(plain)!==context.resultComparisonLink_(nav)||
     context.normalizeUrl_(nav)===context.resultComparisonLink_(nav))
    throw Error("Audited HĐND navigation must remain comparison only");
  for(const bad of [nav+"&itemID="+item,nav+"&year=2026",nav.replace("QuanLyVanBan","Unknown"),
      nav.replace("itemID="+item,"itemID=999"),nav.replace("vpddbqh-hdnd.angiang.gov.vn","example.gov.vn"),
      nav+"#different",nav.replace("https:","http:"),nav.replace("Quy+ph", "Chi+ph")]){
    if(context.angiangNavigationKey_(bad))throw Error("Unaudited HĐND route must be distinct");
  }
}
console.log("[APPS SCRIPT TEST] 10 exact An Giang legacy pairs, 8 canonical IDs, shared receiver no-write, changed evidence, wrong date, cross-province and 471/484 navigation passed.");
for(const item of ["471","484"]){
  const x=agFixture(agRows.find(a=>a.link.includes("itemID="+item)&&!a.link.includes("lname=")));
  const nav=x.v[5].replace("?","?lname=QuanLyVanBan&");
  const incoming={...x.incoming,link:nav,identity:"url:"+nav};
  const tab=partyTables([x.v],[x.m]);
  const snapshot=JSON.stringify([tab.rs.v,tab.ms.v]);
  const out=realSaveResults(tab.ss,{new_docs:[incoming]});
  if(out.added||out.repaired_memory_only||JSON.stringify([tab.rs.v,tab.ms.v])!==snapshot||
     context.deliveryAudit_(tab.ss,{documents:[incoming]}).results[0].status!=="alias_visible")
    throw Error("HĐND navigation alias must hold cross-worker replay and verify paired evidence");
  const bad=partyTables([x.v],[x.m.map((v,i)=>i===3?"wrong":v)]);
  if(context.deliveryAudit_(bad.ss,{documents:[incoming]}).results[0].status!=="missing"||
     context.deliveryAudit_(partyTables([x.v],[]).ss,{documents:[incoming]}).results[0].status!=="missing")
    throw Error("Navigation receipt requires a matching visible and hidden partner");
}
console.log("[APPS SCRIPT TEST] HĐND navigation audit rejects missing/mismatched hidden pairs.");
// Production delivery_audit transmits an issue_date only when date_basis is
// an issued-date claim; test the actual receiver field and all alias fallbacks.
const a91=agRows.find(a=>a.doc_number==="91/2026/NQ-HĐND");
const fixture91=agFixture(a91);
const pair91=partyTables([fixture91.v],[fixture91.m]);
const actual91={...fixture91.incoming,document_date:undefined,issue_date:"2026-12-08"};
const wrong91={...actual91,issue_date:"2026-10-30"};
if(context.deliveryAudit_(pair91.ss,{documents:[actual91,wrong91]}).results.map(r=>r.status).join(",")!=="alias_visible,missing")
  throw Error("Transported issue date must reach scoped audit comparison");
const canonical91=[...fixture91.m];canonical91[6]=actual91.identity;
const canonicalPair91=partyTables([fixture91.v],[canonical91]);
if(context.deliveryAudit_(canonicalPair91.ss,{documents:[actual91,wrong91]}).results.map(r=>r.status).join(",")!=="alias_visible,missing")
  throw Error("Canonical memory fallback must not acknowledge contrary issued date");
const nav91={...actual91,link:fixture91.v[5].replace("?","?lname=QuanLyVanBan&"),identity:"url:alternate-nav"};
if(context.deliveryAudit_(pair91.ss,{documents:[nav91,{...nav91,issue_date:"2026-10-30"}]}).results.map(r=>r.status).join(",")!=="alias_visible,missing")
  throw Error("Navigation alias must reject contrary issue date");
const exact91={...wrong91,link:fixture91.v[5]};
if(context.deliveryAudit_(pair91.ss,{documents:[exact91]}).results[0].status!=="visible")
  throw Error("An exact visible link is a presence receipt, not date verification");
console.log("[APPS SCRIPT TEST] Scoped An Giang alias guard consumes transported issue_date and rejects conflicting canonical/navigation fallbacks.");
