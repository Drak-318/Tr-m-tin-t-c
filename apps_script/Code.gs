/**
 * TRẠM VĂN BẢN PHÁP LUẬT - CỔNG NHẬN KẾT QUẢ V15.18
 * Vai trò: API nhận dữ liệu duy nhất từ GitHub Actions.
 * Không chạy bộ quét nguồn độc lập tại Apps Script để tránh hai bộ quét ghi trùng.
 *
 * Bảng "Văn Bản Mới": A thời điểm nhận | B loại | C nguồn/cơ quan | D tiêu đề
 * E số hiệu | F liên kết | G fingerprint | H nhóm văn bản
 *
 * Bảng "_Bộ Nhớ Văn Bản": A URL | B số hiệu | C tiêu đề | D fingerprint
 * E loại | F thời điểm lưu | G định danh chống trùng
 */

const CONFIG = {
  SHEET_RESULTS: "Văn Bản Mới",
  SHEET_MEMORY: "_Bộ Nhớ Văn Bản",
  SHEET_SOURCES: "Nguồn Quét Văn Bản",
  SHEET_RADAR: "Cảnh Báo VB Thiếu",
  TIMEZONE: "Asia/Ho_Chi_Minh",
  // Explicit target spreadsheet; web apps must not depend on an active UI.
  SPREADSHEET_ID: "1hP8ODp5Y3QbRvN8Gt5M4OuvbWH7nkP3pOPk8TdJtfMI",
  MEMORY_HEADERS: ["URL", "Số hiệu", "Tiêu đề", "Fingerprint", "Loại văn bản", "Thời điểm lưu", "Định danh"],
  RESULT_HEADERS: ["Thời điểm nhận", "Loại văn bản", "Nguồn/Cơ quan", "Tiêu đề", "Số hiệu", "Liên kết", "Fingerprint", "Nhóm văn bản"]
};

function jsonOutput_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}

function doGet() {
  return jsonOutput_({status: "ok", service: "Tram Tin Tuc API", version: "15.18", browser_notifications: 1, delivery_audit: 1, pdf_backlog_snapshot: 1, pdf_identity_repair: 1, party_menu_alias: 1, central_issuer_repair: 1, central_issuer_repair_batches: 1, local_identity_repair: 1, kcb_metadata_repair: 1, angiang_legacy_comparison: 1});
}

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    if (!e || !e.postData || !e.postData.contents) {
      return jsonOutput_({status: "error", message: "Thiếu nội dung yêu cầu."});
    }

    const data = JSON.parse(e.postData.contents);
    if (data.action === "browser_b_exchange") {
      const scoped = PropertiesService.getScriptProperties().getProperty("BROWSER_B_TOKEN");
      if (!scoped || scoped.length < 32 || String(data.token || "") !== scoped) return jsonOutput_({status:"error",message:"Worker B chưa được cấp quyền."});
      if (!lock.tryLock(10000)) return jsonOutput_({status:"error",retryable:true,message:"Kho đang bận."});
      return jsonOutput_(browserBExchange_(SpreadsheetApp.openById(CONFIG.SPREADSHEET_ID),data));
    }
    const expectedToken = PropertiesService.getScriptProperties().getProperty("SHEETS_API_TOKEN");
    if (!expectedToken) {
      return jsonOutput_({status: "error", message: "Chưa cấu hình SHEETS_API_TOKEN trong Script Properties."});
    }
    if (String(data.token || "") !== expectedToken) {
      return jsonOutput_({status: "error", message: "API token không hợp lệ."});
    }

    // GitHub Actions owns scheduling, collection, classification and memory.
    // This API only accepts scan results and source-health updates from GitHub.
    xoaTriggerDieuPhoiCu_();

    if (!lock.tryLock(25000)) {
      return jsonOutput_({status: "error", retryable: true, retry_after_seconds: 5,
        message: "Hệ thống đang xử lý lượt đồng bộ khác. Có thể thử lại sau."});
    }

    const ss = SpreadsheetApp.openById(CONFIG.SPREADSHEET_ID);
    if (!ss) throw new Error("Không mở được Google Sheets đích đã cấu hình.");
    if (data.action === "pdf_backlog_snapshot") return jsonOutput_(pdfBacklogSnapshot_(ss,data));
    if (data.action === "operations_summary") return jsonOutput_(operationsSummary_(ss,data));
    if (data.action === "delivery_audit") return jsonOutput_(deliveryAudit_(ss,data));
    if (data.action === "early_review") return jsonOutput_(earlyReview_(ss,data));
    if (data.action === "worker_coverage") return jsonOutput_(workerCoverage_(ss));
    if (data.action === "worker_exchange") return jsonOutput_(workerExchange_(ss,data));
    if (data.action === "save_results") {
      return jsonOutput_(saveResults_(ss, data));
    }
    if (data.action === "complete_pdf") {
      return jsonOutput_(completePdf_(ss, data.document || {}));
    }
    if (data.action === "central_issuer_repair_preview") return jsonOutput_(centralIssuerRepair_(ss,data,false));
    if (data.action === "central_issuer_repair_apply") return jsonOutput_(centralIssuerRepair_(ss,data,true));
    if (data.action === "local_identity_repair_preview") return jsonOutput_(localIdentityRepair_(ss,data,false));
    if (data.action === "local_identity_repair_apply") return jsonOutput_(localIdentityRepair_(ss,data,true));
    if (data.action === "kcb_metadata_repair_preview") return jsonOutput_(kcbMetadataRepair_(ss,data,false));
    if (data.action === "kcb_metadata_repair_apply") return jsonOutput_(kcbMetadataRepair_(ss,data,true));
    if (data.action === "pdf_identity_repair_preview") return jsonOutput_(pdfIdentityRepair_(ss,data,false));
    if (data.action === "pdf_identity_repair_apply") return jsonOutput_(pdfIdentityRepair_(ss,data,true));
    if (data.action === "complete_pdf_batch") return jsonOutput_(completePdfBatch_(ss,data.documents));
    if (data.action === "archive_preview") {
      return jsonOutput_(previewResultArchive_(ss, data));
    }
    if (data.action === "archive_apply") {
      return jsonOutput_(applyResultArchive_(ss, data));
    }
    return jsonOutput_({status: "error", message: "Action không được hỗ trợ."});
  } catch (err) {
    return jsonOutput_({status: "error", message: String(err && err.stack ? err.stack : err)});
  } finally {
    try { lock.releaseLock(); } catch (ignored) {}
  }
}

/**
 * Create or reuse the Sheets-side idempotency mirror. GitHub remains the
 * authoritative deduplication store; this sheet only protects receiver retries.
 */
function ensureMemorySheet_(ss) {
  let sheet = ss.getSheetByName(CONFIG.SHEET_MEMORY);
  if (!sheet) sheet = ss.insertSheet(CONFIG.SHEET_MEMORY);
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, CONFIG.MEMORY_HEADERS.length)
      .setValues([CONFIG.MEMORY_HEADERS])
      .setFontWeight("bold")
      .setBackground("#d9ead3")
      .setWrap(true);
    sheet.setFrozenRows(1);
  }
  return sheet;
}

/**
 * Add legacy result rows to the receiver-side memory without deleting or
 * changing any historical rows. URL and issuer-aware identity are retained.
 */
function backfillLegacyMemory_(ss, memory) {
  const resultSheet = ss.getSheetByName(CONFIG.SHEET_RESULTS);
  if (!resultSheet || resultSheet.getLastRow() < 2) return 0;

  const knownLinks = new Set();
  const knownIdentities = new Set();
  if (memory.getLastRow() >= 2) {
    memory.getRange(2, 1, memory.getLastRow() - 1, 7).getDisplayValues().forEach(row => {
      const link = normalizeUrl_(row[0]);
      const identity = String(row[6] || "").trim();
      if (link) knownLinks.add(link);
      if (identity) knownIdentities.add(identity);
    });
  }

  const rows = resultSheet.getRange(2, 1, resultSheet.getLastRow() - 1, 8).getDisplayValues();
  const now = Utilities.formatDate(new Date(), CONFIG.TIMEZONE, "dd/MM/yyyy HH:mm:ss");
  const additions = [];
  rows.forEach(row => {
    const docType = String(row[1] || "").trim();
    const agency = cleanAgency_(row[2]);
    const title = String(row[3] || "").trim();
    const number = String(row[4] || "").trim();
    const link = normalizeUrl_(row[5]);
    const fingerprint = String(row[6] || "").trim();
    if (!link || knownLinks.has(link)) return;
    const identity = legacyDocumentIdentity_(number, title, agency, link);
    if (knownIdentities.has(identity)) {
      knownLinks.add(link);
      return;
    }
    additions.push([link, number, title.toLowerCase(), fingerprint, docType, now, identity]);
    knownLinks.add(link);
    knownIdentities.add(identity);
  });

  if (additions.length) {
    memory.getRange(memory.getLastRow() + 1, 1, additions.length, 7).setValues(additions);
  }
  return additions.length;
}

/** Keep legacy identity aligned with Python's issuer/locality-aware key. */
function legacyDocumentIdentity_(number, title, agency, link) {
  const n = String(number || "").trim().toUpperCase();
  if (n && n !== "ĐANG CẬP NHẬT" && /\/[A-ZĐƯƠĂÂÊÔ]{1,}/.test(n)) {
    const parts = n.split("/");
    let issuer = parts[parts.length - 1] || "";
    issuer = issuer.replace(/\d{4}/g, "").replace(/^-+|-+$/g, "");
    const agencyClean = String(agency || "").replace(/\s+/g, " ").trim().toLowerCase();
    const issuerTokens = issuer.split(/[-/]/).filter(Boolean);
    const localAuthority = issuerTokens.some(token =>
      ["UBND", "HĐND", "HDND", "SNV", "STC", "SXD", "SGD", "SGDĐT",
       "SYT", "CAT", "CA", "SNNMT", "STP", "VPUBND"].indexOf(token) !== -1
    ) || /^(ubnd|ủy ban nhân dân|hđnd|hội đồng nhân dân|sở\s|công an )/.test(agencyClean);
    let locality = "";
    if (localAuthority) {
      const context = String(title || "") + " " + String(agency || "");
      const match = context.match(/(?:tỉnh|thành phố|TP[.]?|quận|huyện|thị xã)[ ]+([^,;()]+)/i);
      if (match) locality = match[1].replace(/\s+/g, " ").trim().toLowerCase();
      if (!locality) {
        let host = "";
        try { host = new URL(link).hostname; } catch (ignored) {}
        locality = "unresolved-source:" + (host || agencyClean || "unknown").toLowerCase();
      }
    }
    if (!issuer) issuer = agencyClean || String(title || "").trim().toLowerCase().slice(0, 90);
    return "number:" + n + "|issuer:" + issuer + "|locality:" + locality;
  }
  return "url:" + link;
}

function formatBatchRows_(sheet, startRow, numRows, batchIndex) {
  if (!sheet || numRows <= 0) return;
  const range = sheet.getRange(startRow, 1, numRows, 8);
  range.setFontFamily("Times New Roman").setFontSize(11).setFontWeight("normal")
    .setFontColor("#000000").setBackground("#ffffff").setVerticalAlignment("middle")
    .setWrap(true).setBorder(true, true, true, true, true, true, "#d9d9d9", SpreadsheetApp.BorderStyle.SOLID);

  const isEven = batchIndex % 2 === 0;
  const timeBg = isEven ? "#d9ead3" : "#cfe2f3";
  const agencyBg = isEven ? "#fce8e6" : "#ede7f6";
  const colA = sheet.getRange(startRow, 1, numRows, 1);
  colA.setBackground(timeBg).setHorizontalAlignment("center");
  if (numRows > 1) {
    colA.breakApart();
    colA.mergeVertically();
  }
  sheet.getRange(startRow, 2, numRows, 1).setHorizontalAlignment("left");
  sheet.getRange(startRow, 3, numRows, 1).setBackground(agencyBg).setFontColor("#1155cc").setHorizontalAlignment("center");
  sheet.getRange(startRow, 4, numRows, 1).setHorizontalAlignment("left");
  sheet.getRange(startRow, 5, numRows, 1).setHorizontalAlignment("center");
  sheet.getRange(startRow, 6, numRows, 1).setFontColor("#1155cc").setHorizontalAlignment("left").setWrapStrategy(SpreadsheetApp.WrapStrategy.CLIP);
  sheet.getRange(startRow, 7, numRows, 1).setHorizontalAlignment("left").setFontSize(9);
  sheet.getRange(startRow, 8, numRows, 1).setHorizontalAlignment("center").setFontSize(10);
}

// Separate PDF upgrade transaction. Never interpret a duplicate acknowledgement
// from save_results as proof that the original PDF has reached the visible sheet.
function pdfReference_(value) {
  const m = String(value || "").trim().toUpperCase().match(/^(\d+\/20\d{2}\/(?:N[ĐD]-CP|TT-[A-ZĐƯƠĂÂÊÔ0-9-]+))(?=$|\s)/);
  return m ? m[1].replace(/\/ND-CP$/, "/NĐ-CP").replace(/\/TT-BGDDT$/, "/TT-BGDĐT") : "";
}

// Only the public Government detail endpoint has a documented cross-host ID.
// Never canonicalize arbitrary listing URLs, other domains, or ambiguous queries.
function governmentDocumentKey_(value) {
  const m=String(value||"").trim().match(/^https?:\/\/(?:chinhphu\.vn|www\.chinhphu\.vn|vanban\.chinhphu\.vn)\/?\?([^#]+)(?:#.*)?$/i);
  if(!m)return "";
  const params={};
  try {
    for(const entry of m[1].split("&")){
      const i=entry.indexOf("=");
      if(i<0)continue;
      const k=decodeURIComponent(entry.slice(0,i)).toLowerCase();
      if(k!=="pageid"&&k!=="docid")continue;
      if(Object.prototype.hasOwnProperty.call(params,k))return "";
      params[k]=decodeURIComponent(entry.slice(i+1));
    }
  }catch(ignored){return "";}
  return params.pageid==="27160"&&/^\d+$/.test(params.docid||"")?"gov-doc:"+params.docid:"";
}
function pdfRowReference_(row) {
  const ref=pdfReference_(row[4]);
  const title=String(row[3]||"").trim();
  const own=title.match(/^Thông tư\s+(?:số\s*)?(\d+\/20\d{2}\/TT-BGDĐT)(?=$|[\s,;:.(])/i);
  if(/^\d+\/20\d{2}\/TT-BGD$/.test(ref)&&own&&own[1].toUpperCase()===ref+"ĐT")return ref+"ĐT";
  return ref;
}
function choosePdfRow_(matches,d) {
  if(matches.length===1)return matches[0];
  const issuer=String(d.agency||"").trim().toLowerCase();
  const official=matches.filter(x=>issuer&&x.agency===issuer);
  return official.length===1?official[0]:null;
}
function planPdfCompletion_(rows, d) {
  const ref=pdfReference_(d.doc_number);
  const link=normalizeUrl_(d.link);
  const previous=normalizeUrl_(d.previous_link);
  if (!ref || !link || !/^https:\/\//i.test(link) ||
      d.attachment_kind !== "pdf" || d.date_source !== "document_first_page" ||
      normalizeUrl_(d.attachment_url) !== link ||
      !/^20\d{2}-\d{2}-\d{2}$/.test(String(d.document_date || "")) ||
      String(d.doc_type) !== (ref.endsWith("/NĐ-CP") ? "Nghị định" : "Thông tư")) {
    throw new Error("Thiếu bằng chứng PDF khớp số hiệu.");
  }
  const matches=[],present=[];
  const previousKey=governmentDocumentKey_(previous);
  for (let i=0;i<rows.length;i++) {
    const row=rows[i];
    const oldLink=normalizeUrl_(row[5]);
    const sameRef=pdfRowReference_(row)===ref;
    // Legacy Government rows sometimes store the first subject word as type.
    // Repair only a verified matching Government detail ID and exact reference.
    const genericType=/^(Quy định|Hướng dẫn|Văn bản khác)$/i.test(String(row[1]||"").trim());
    const alias=Boolean(previousKey&&governmentDocumentKey_(oldLink)===previousKey);
    const sameNumber=sameRef&&(String(row[1])===String(d.doc_type)||(genericType&&alias));
    const item={row:i+2,link:oldLink,agency:String(row[2]||"").trim().toLowerCase()};
    if (sameNumber && oldLink===link) present.push(item);
    if (sameNumber) matches.push(item);
    else if(oldLink===link || (previous&&oldLink===previous) ||
            (previousKey&&governmentDocumentKey_(oldLink)===previousKey))
      throw new Error("Link PDF đang gắn với văn bản khác.");
  }
  if(present.length){
    const chosen=present.find(x=>pdfReference_(rows[x.row-2][4])===ref)||present[0];
    return {status:pdfReference_(rows[chosen.row-2][4])===ref&&String(rows[chosen.row-2][1])===String(d.doc_type)?"pdf_already_present":"pdf_updated",row:chosen.row};
  }
  if (!matches.length) return {status:"pdf_added"};
  // A different apparent PDF is never overwritten without manual evidence.
  if (matches.some(x=>/\.pdf(?:[?#]|$)/i.test(x.link))) throw new Error("Đã có PDF khác; cần đối chiếu.");
  const exact=matches.filter(x=>previous&&x.link===previous);
  let chosen=choosePdfRow_(exact,d);
  if(chosen)return {status:"pdf_updated",row:chosen.row};
  if(previousKey){
    const aliases=matches.filter(x=>governmentDocumentKey_(x.link)===previousKey);
    chosen=choosePdfRow_(aliases,d);
    if(chosen)return {status:"pdf_updated",row:chosen.row};
  }
  if(matches.length===1)return {status:"pdf_updated",row:matches[0].row};
  throw new Error("Nhiều dòng cùng số hiệu; cần hậu kiểm trước khi cập nhật.");
}


/** Explicit, audited legacy PDF number repair. Runs under doPost's script lock.
 * No row or identifier is silently discarded; only the specified cells change.
 * The preview binds the exact live result and memory rows; a changed snapshot
 * is rejected before any data write. This is not a PDF delivery receipt.
 */
function planPdfIdentityRepair_(rows,saved,repairs) {
  if (!Array.isArray(repairs)||!repairs.length||repairs.length>10) throw new Error("Lô đối soát không hợp lệ.");
  const seen=new Set(),plan=[];
  for(const e of repairs){
    const ref=String(e.ref||""),old=String(e.old_number||""),url=String(e.url||"");
    const catalogKey=governmentDocumentKey_(e.catalog_url);
    const pdf=String(e.pdf_url||"");
    const issuerSuffix=ref.split("/").pop();
    const kind=issuerSuffix==="NĐ-CP"?"Nghị định":"Thông tư";
    if(!/^\d+\/20\d{2}\/(?:NĐ-CP|TT-BQP)$/.test(ref)||!old||old===ref||
       !catalogKey||!/^https:\/\/datafiles\.chinhphu\.vn\/[^?#]+\.pdf$/i.test(pdf)||
       !/^20\d{2}-\d{2}-\d{2}$/.test(String(e.issue_date||""))||
       !/^[a-f0-9]{64}$/.test(String(e.pdf_sha256||""))||
       !/^[a-f0-9]{64}$/.test(String(e.fingerprint||""))||!e.title||!e.verified_title||!e.memory_identity)
      throw new Error("Thiếu bằng chứng đối soát số hiệu.");
    const direct=url===pdf;
    if(direct){
      // The only direct PDF repair allowed here is an exact truncated suffix.
      if(kind!=="Nghị định"||old!==ref.slice(0,-1)||e.title!==e.verified_title)throw new Error("PDF không khớp lỗi số hiệu đã xác minh.");
    }else{
      const parts=e.issue_date.split("-");
      const label=ref+" "+parts[2]+"/"+parts[1]+"/"+parts[0];
      if(governmentDocumentKey_(url)!==catalogKey||e.title!==label)
        throw new Error("Trang danh mục không khớp số hiệu và ngày đã xác minh.");
      if(kind==="Thông tư"&&(!/^\d+\/20\d{2}\/TT-BQP$/.test(old)||!String(e.verified_title).includes("Thông tư số "+old+" ")))
        throw new Error("Thông tư lịch sử không khớp số hiệu bị dẫn chiếu.");
    }
    if(seen.has(url))throw new Error("Trùng liên kết trong lô đối soát.");
    seen.add(url);
    // Exact raw URLs, fingerprints, numbers and titles; do not use alias-only
    // or positional matching to identify a historical row.
    const resultMatches=rows.map((r,i)=>({r,i})).filter(x=>String(x.r[5])===url);
    const memoryMatches=saved.map((r,i)=>({r,i})).filter(x=>String(x.r[0])===url);
    if(resultMatches.length!==1||memoryMatches.length!==1)throw new Error("Không tìm thấy đúng một dòng kết quả và bộ nhớ.");
    const a=resultMatches[0],b=memoryMatches[0];
    const identity="number:"+ref+"|issuer:"+issuerSuffix+"|locality:|authority:";
    if(a.r[1]!==kind||a.r[3]!==e.title||a.r[6]!==e.fingerprint||
       b.r[3]!==e.fingerprint||b.r[4]!==kind||b.r[2]!==e.title.toLowerCase()||b.r[7])
      throw new Error("Dữ liệu lịch sử đã thay đổi; lập đối soát mới.");
    if(a.r[4]===ref&&b.r[1]===ref&&b.r[6]===identity)continue;
    if(a.r[4]!==old||b.r[1]!==old||b.r[6]!==e.memory_identity)
      throw new Error("Số hiệu hoặc định danh không còn khớp bản kiểm toán; dừng sửa.");
    plan.push({ref,url,fingerprint:e.fingerprint,proof:e.pdf_sha256,pdf,issue_date:e.issue_date,
      result_row:a.i+2,memory_row:b.i+2,result_before:a.r.slice(),memory_before:b.r.slice(),identity});
  }
  return plan;
}
function pdfIdentityRepair_(ss,data,apply) {
  const result=ss.getSheetByName(CONFIG.SHEET_RESULTS),memory=ss.getSheetByName(CONFIG.SHEET_MEMORY);
  if(!result||!memory)throw new Error("Thiếu bảng kết quả hoặc bộ nhớ.");
  const rows=result.getLastRow()>1?result.getRange(2,1,result.getLastRow()-1,8).getDisplayValues():[];
  const saved=memory.getLastRow()>1?memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues():[];
  const plan=planPdfIdentityRepair_(rows,saved,data.repairs);
  const digest=Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,JSON.stringify(plan))
      .map(byte=>(byte&255).toString(16).padStart(2,"0")).join("");
  if(!apply)return {status:"pdf_identity_repair_preview",count:plan.length,digest,plan};
  if(!plan.length)return {status:"pdf_identity_repair_applied",count:0,already_corrected:true};
  if(data.confirm!=="REPAIR_PDF_IDENTITY"||data.digest!==digest)
    throw new Error("Bản đối soát đã thay đổi; cần xem trước lại.");
  const journalName="_Nhật ký sửa định danh PDF";
  let journal=ss.getSheetByName(journalName);
  if(!journal)journal=ss.insertSheet(journalName);
  const headers=["Thời điểm","Mã đối soát","Số hiệu đúng","Liên kết","Kết quả trước sửa (JSON)","Bộ nhớ trước sửa (JSON)","SHA-256 PDF","PDF gốc","Ngày ban hành"];
  if(journal.getLastRow()===0)journal.getRange(1,1,1,headers.length).setValues([headers]);
  if(JSON.stringify(journal.getRange(1,1,1,headers.length).getDisplayValues()[0])!==JSON.stringify(headers))
    throw new Error("Bảng lưu bản gốc không đúng cấu trúc.");
  const stamp=Utilities.formatDate(new Date(),CONFIG.TIMEZONE,"dd/MM/yyyy HH:mm:ss");
  const backups=plan.map(p=>[stamp,digest,p.ref,p.url,JSON.stringify(p.result_before),JSON.stringify(p.memory_before),p.proof,p.pdf,p.issue_date]);
  const start=journal.getLastRow()+1,range=journal.getRange(start,1,backups.length,headers.length);
  range.setNumberFormat("@");range.setValues(backups);SpreadsheetApp.flush();
  // The complete preimage must exist before touching either production table.
  if(JSON.stringify(range.getDisplayValues())!==JSON.stringify(backups))
    throw new Error("Chưa xác nhận bản sao lưu; không sửa số hiệu.");
  for(const p of plan){
    // Revalidate row contents immediately before each pair; script lock
    // serializes all receiver writes. External manual edits fail closed.
    if(JSON.stringify(result.getRange(p.result_row,1,1,8).getDisplayValues()[0])!==JSON.stringify(p.result_before)||
       JSON.stringify(memory.getRange(p.memory_row,1,1,8).getDisplayValues()[0])!==JSON.stringify(p.memory_before))
      throw new Error("Dòng đã thay đổi; giữ nguyên bản lưu để phục hồi.");
    result.getRange(p.result_row,5).setValue(p.ref);
    memory.getRange(p.memory_row,2).setValue(p.ref);
    memory.getRange(p.memory_row,7).setValue(p.identity);
  }
  SpreadsheetApp.flush();
  for(const p of plan){
    const a=result.getRange(p.result_row,1,1,8).getDisplayValues()[0];
    const b=memory.getRange(p.memory_row,1,1,8).getDisplayValues()[0];
    const expectedA=p.result_before.slice(),expectedB=p.memory_before.slice();
    expectedA[4]=p.ref;expectedB[1]=p.ref;expectedB[6]=p.identity;
    if(JSON.stringify(a)!==JSON.stringify(expectedA)||JSON.stringify(b)!==JSON.stringify(expectedB))
      throw new Error("Chưa xác nhận sửa định danh; bản gốc đã lưu, cần đối soát phục hồi.");
  }
  return {status:"pdf_identity_repair_applied",count:plan.length,digest};
}

const KCB_METADATA_AUDIT_={
  "url": "https://kcb.vn/upload/2005611/20261225/QD__Ban_hanh_Huong_dan_CD__va_DT_DTD_tip2_2026.12.22_final.signed_8290c.pdf",
  "old_identity": "number:4031/QĐ-BYT11|issuer:QĐ-BYT11|locality:|authority:",
  "old_number": "4031/QĐ-BYT11",
  "old_agency": "BỘ Y TẾ",
  "old_title": "Về việc ban hành tài liệu chuyên môn “Hƣớng dẫn chẩn đoán và điều trị đái tháo đƣờng típ 2” Ngoc_25/12/2026 Van Le BỘ TRƢỞNG BỘ Y TẾ",
  "old_memory_title": "về việc ban hành tài liệu chuyên môn “hƣớng dẫn chẩn đoán và điều trị đái tháo đƣờng típ 2” ngoc_25/12/2026 van le bộ trƣởng bộ y tế",
  "old_fingerprint": "bb970a802c31761080f29ebcea2fa5042843ea45630cfebfbb0560a3963e7923",
  "doc_type": "Quyết định",
  "category": "Văn bản khác",
  "ref": "4031/QĐ-BYT",
  "agency": "Bộ Y tế",
  "title": "Về việc ban hành tài liệu chuyên môn Hướng dẫn chẩn đoán và điều trị đái tháo đường típ 2",
  "memory_title": "về việc ban hành tài liệu chuyên môn hướng dẫn chẩn đoán và điều trị đái tháo đường típ 2",
  "fingerprint": "6e8c2261f341b0b5ef453494da95b16354ebfe46424397fb4e9134c13447e9c2",
  "identity": "number:4031/QĐ-BYT|issuer:QĐ-BYT|locality:|authority:",
  "pdf_sha256": "68aa2bf19fd28f5cf0c4ef5c5e47ca15745edb155a5a7d99845690c752788f58",
  "pdf_pages": 94,
  "issue_date": "2026-12-25"
};

// Exact audited KCB PDF row, with OCR-polluted serial and title. Same URL;
// no insertion or deletion. Keep original snapshots in the repair journal.
function planKcbMetadataRepair_(rows,saved,e) {
  const a=KCB_METADATA_AUDIT_;
  const eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  if(!e||Object.keys(e).length!==Object.keys(a).length||Object.keys(a).some(k=>e[k]!==a[k]))
    throw Error("Hồ sơ PDF ngoài phạm vi kiểm toán KCB.");
  const rr=rows.map((r,i)=>({r,i})).filter(x=>x.r[5]===a.url);
  const mm=saved.map((r,i)=>({r,i})).filter(x=>x.r[0]===a.url);
  if(rr.length!==1||mm.length!==1)throw Error("Không tìm thấy duy nhất dòng KCB và bộ nhớ.");
  const r=rr[0],m=mm[0];
  const oldResult=[r.r[0],a.doc_type,a.old_agency,a.old_title,a.old_number,a.url,a.old_fingerprint,a.category];
  const newResult=[r.r[0],a.doc_type,a.agency,a.title,a.ref,a.url,a.fingerprint,a.category];
  const oldMemory=[a.url,a.old_number,a.old_memory_title,a.old_fingerprint,a.doc_type,m.r[5],a.old_identity,""];
  const newMemory=[a.url,a.ref,a.memory_title,a.fingerprint,a.doc_type,m.r[5],a.identity,""];
  const pending=eq(r.r,oldResult)&&eq(m.r,oldMemory);
  if(!m.r[5]||(!pending&&!(eq(r.r,newResult)&&eq(m.r,newMemory))))
    throw Error("Kết quả/bộ nhớ KCB đã thay đổi hoặc sửa dở; kiểm tra nhật ký.");
  // Central reference is unique across agencies. No alternate visible result
  // or hidden-memory key may already claim this audited reference.
  if(rows.some((x,i)=>i!==r.i&&([a.ref,a.old_number].includes(String(x[4]))||
      x[6]===a.fingerprint||x[6]===a.old_fingerprint))||
     saved.some((x,i)=>i!==m.i&&([a.ref,a.old_number].includes(String(x[1]))||
      [a.identity,a.old_identity].includes(x[6])||x[3]===a.fingerprint||x[3]===a.old_fingerprint)))
    throw Error("Đã có định danh KCB khác; không tự hợp nhất.");
  return {pending,result_row:r.i+2,memory_row:m.i+2,result_before:r.r.slice(),memory_before:m.r.slice(),
    result_after:newResult,memory_after:newMemory,verified:{ref:a.ref,url:a.url,agency:a.agency,identity:a.identity,fingerprint:a.fingerprint}};
}

function kcbMetadataRepair_(ss,data,apply) {
  const result=ss.getSheetByName(CONFIG.SHEET_RESULTS),memory=ss.getSheetByName(CONFIG.SHEET_MEMORY);
  if(!result||!memory)throw Error("Thiếu bảng kết quả hoặc bộ nhớ.");
  const read=sheet=>sheet.getLastRow()>1?sheet.getRange(2,1,sheet.getLastRow()-1,8).getDisplayValues():[];
  const plan=planKcbMetadataRepair_(read(result),read(memory),data.repair);
  const digest=Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,JSON.stringify(plan))
      .map(b=>(b&255).toString(16).padStart(2,"0")).join("");
  const count=plan.pending?1:0,eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  if(!apply)return {status:"kcb_metadata_repair_preview",count,digest,plan};
  if(data.confirm!=="REPAIR_KCB_METADATA"||data.digest!==digest)throw Error("Bản đối soát KCB đã thay đổi.");
  if(plan.pending){
    const a=KCB_METADATA_AUDIT_,journalName="_Nhật ký sửa metadata KCB";
    let journal=ss.getSheetByName(journalName);
    if(!journal)journal=ss.insertSheet(journalName);
    const headers=["Thời điểm","Mã đối soát","Số hiệu đúng","PDF gốc","Kết quả trước (JSON)","Bộ nhớ trước (JSON)","Kết quả sau (JSON)","Bộ nhớ sau (JSON)","SHA-256 PDF","Ngày ban hành"];
    if(journal.getLastRow()===0)journal.getRange(1,1,1,headers.length).setValues([headers]);
    if(!eq(journal.getRange(1,1,1,headers.length).getDisplayValues()[0],headers))
      throw Error("Bảng sao lưu KCB không đúng cấu trúc.");
    const backup=[[Utilities.formatDate(new Date(),CONFIG.TIMEZONE,"dd/MM/yyyy HH:mm:ss"),digest,a.ref,a.url,
      JSON.stringify(plan.result_before),JSON.stringify(plan.memory_before),JSON.stringify(plan.result_after),
      JSON.stringify(plan.memory_after),a.pdf_sha256,a.issue_date]];
    const range=journal.getRange(journal.getLastRow()+1,1,1,headers.length);
    range.setNumberFormat("@");range.setValues(backup);SpreadsheetApp.flush();
    if(!eq(range.getDisplayValues(),backup))throw Error("Chưa xác nhận bản sao lưu KCB, không sửa.");
    if(!eq(planKcbMetadataRepair_(read(result),read(memory),data.repair),plan))
      throw Error("Dòng KCB thay đổi sau sao lưu, không sửa.");
    // Preserve original timestamps, URL, type, category and archive marker.
    memory.getRange(plan.memory_row,2,1,3).setValues([plan.memory_after.slice(1,4)]);
    memory.getRange(plan.memory_row,7).setValue(a.identity);
    result.getRange(plan.result_row,3,1,3).setValues([plan.result_after.slice(2,5)]);
    result.getRange(plan.result_row,7).setValue(a.fingerprint);
    SpreadsheetApp.flush();
  }
  const after=planKcbMetadataRepair_(read(result),read(memory),data.repair);
  if(after.pending||!eq(after.result_before,plan.result_after)||!eq(after.memory_before,plan.memory_after)||
     !eq(after.verified,plan.verified))
    throw Error("Chưa xác nhận sửa KCB; kiểm tra bản sao lưu trước khi chạy lại.");
  return {status:"kcb_metadata_repair_applied",count,digest,verified:after.verified};
}

// Single exact previously acknowledged An Giang row. This allowlist is
// audited against two actual official first-page PDF copies, not a citation.
const LOCAL_IDENTITY_AUDIT_={
  "old_url": "https://snnmt.angiang.gov.vn/node/6059",
  "old_identity": "url:https://snnmt.angiang.gov.vn/node/6059",
  "old_number": "16/2025/NQ-HĐND",
  "old_agency": "Sở Tư pháp An Giang - Sở Nông nghiệp và Môi trường - Văn bản quy phạm pháp luật",
  "old_title": "Sửa đổi, bổ sung Bảng giá đất lần đầu tỉnh An Giang áp dụng từ ngày 01 tháng 01 năm 2026 ban hành kèm theo Nghị quyết số 16/2025/NQ-HĐND ngày 30 tháng 12 năm 2025 được sửa đổi, bổ sung tại Nghị quyết số 01/2026/NQ-HĐND ngày 14 tháng 3 năm 2026 của Hội đồn",
  "old_fingerprint": "216de14faabcab3b0e27fbb9b86bafa0d4f40370838671b708742e2ac37f6ae5",
  "old_memory_title": "sửa đổi, bổ sung bảng giá đất lần đầu tỉnh an giang áp dụng từ ngày 01 tháng 01 năm 2026 ban hành kèm theo nghị quyết số 16/2025/nq-hđnd ngày 30 tháng 12 năm 2025 được sửa đổi, bổ sung tại nghị quyết số 01/2026/nq-hđnd ngày 14 tháng 3 năm 2026 của hội đồn",
  "old_date_basis": "source_posted_date",
  "doc_type": "Nghị quyết",
  "category": "Văn bản quy phạm pháp luật",
  "ref": "74/2026/NQ-HĐND",
  "agency": "HĐND tỉnh An Giang",
  "title": "Nghị quyết 74/2026/NQ-HĐND Sửa đổi, bổ sung Bảng giá đất lần đầu tỉnh An Giang áp dụng từ ngày 01 tháng 01 năm 2026 ban hành kèm theo Nghị quyết số 16/2025/NQ-HĐND ngày 30 tháng 12 năm 2025 được sửa đổi, bổ sung tại Nghị quyết số 01/2026/NQ-HĐND ngày 14 tháng 3 năm 2026 của Hội đồng nhân dân tỉnh",
  "memory_title": "nghị quyết 74/2026/nq-hđnd sửa đổi, bổ sung bảng giá đất lần đầu tỉnh an giang áp dụng từ ngày 01 tháng 01 năm 2026 ban hành kèm theo nghị quyết số 16/2025/nq-hđnd ngày 30 tháng 12 năm 2025 được sửa đổi, bổ sung tại nghị quyết số 01/2026/nq-hđnd ngày 14 tháng 3 năm 2026 của hội đồng nhân dân tỉnh",
  "fingerprint": "d4c4dc46eeeb02e53f16015f3ce7e38a74d644f70c610f6da2f3a799a7485d82",
  "identity": "number:74/2026/NQ-HĐND|issuer:NQ-HĐND|locality:an giang|authority:hđnd",
  "pdf_url": "https://angiang.gov.vn/sites/default/files/2026/11/tap-tin-dinh-kem/nq-bang-gia-dat-1003signedsignedsignedsigned.pdf",
  "pdf_sha256": "f67cb808a4260a7903fd06636bd59e66f30b52bcdb7bce65311dd4c963498f7a",
  "pdf_bytes": 934317,
  "pdf_pages": 3,
  "issue_date": "2026-10-30",
  "catalog_url": "https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?itemID=450&lname=QuanLyVanBan&loaivb=V%C4%83n+b%E1%BA%A3n+Ch%E1%BB%89+%C4%91%E1%BA%A1o+%C4%91i%E1%BB%81u+h%C3%A0nh",
  "alternate_pdf_url": "https://vpddbqh-hdnd.angiang.gov.vn/Lists/QuanLyVanBan/Attachments/450/NQ%20BANG%20GIA%20DAT%20%281003%29.signed.signed.signed.signed.pdf",
  "alternate_pdf_sha256": "a899d870048acba08726f815c8f90d539e2172d04fe4c52e24d12cfe8253b04c"
};

function planLocalIdentityRepair_(rows,saved,e) {
  const a=LOCAL_IDENTITY_AUDIT_;
  if(!e||Object.keys(e).length!==Object.keys(a).length||Object.keys(a).some(k=>e[k]!==a[k]))
    throw Error("Hồ sơ địa phương ngoài phạm vi kiểm toán.");
  const oldResult=rows.map((r,i)=>({r,i})).filter(x=>x.r[5]===a.old_url);
  const newResult=rows.map((r,i)=>({r,i})).filter(x=>x.r[5]===a.pdf_url);
  const oldMemory=saved.map((r,i)=>({r,i})).filter(x=>x.r[0]===a.old_url);
  const newMemory=saved.map((r,i)=>({r,i})).filter(x=>x.r[0]===a.pdf_url);
  if(oldMemory.length!==1||oldResult.length+newResult.length!==1||oldResult.length>1||newResult.length>1||newMemory.length>1)
    throw Error("Liên kết hoặc bộ nhớ không còn duy nhất.");
  const pending=oldResult.length===1;
  const r=pending?oldResult[0]:newResult[0],m=oldMemory[0],n=newMemory[0];
  const oldExpected=[a.doc_type,a.old_agency,a.old_title,a.old_number,a.old_url,a.old_fingerprint,a.category];
  const newExpected=[a.doc_type,a.agency,a.title,a.ref,a.pdf_url,a.fingerprint,a.category];
  const oldMemoryExpected=[a.old_url,a.old_number,a.old_memory_title,a.old_fingerprint,a.doc_type,m.r[5],a.old_identity,""];
  const updatedMemory=[a.old_url,a.ref,a.memory_title,a.fingerprint,a.doc_type,m.r[5],a.identity,""];
  const pdfMemory=[a.pdf_url,a.ref,a.memory_title,a.fingerprint,a.doc_type,m.r[5],a.identity,""];
  const eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  if(!m.r[5]||(pending?(!eq(r.r.slice(1,8),oldExpected)||!eq(m.r,oldMemoryExpected)||n):
                    (!eq(r.r.slice(1,8),newExpected)||!eq(m.r,updatedMemory)||!n||!eq(n.r,pdfMemory))))
    throw Error("Dòng hoặc bộ nhớ đã thay đổi; cần đối soát lại.");
  // Number 74 exists in other provinces: do not block unrelated identities
  // solely by number. Reject any other AG row/known exact original/subject.
  const belongs=(row)=>String(row[4])===a.ref&&(
      /^(?:hđnd|hội đồng nhân dân)\s+(?:tỉnh\s+)?an giang$/i.test(String(row[2]).trim())||
      /bảng giá đất lần đầu tỉnh an giang/i.test(String(row[3])));
  const samePdf=(url)=>{
    try{return decodeURIComponent(String(url))===decodeURIComponent(a.alternate_pdf_url);}
    catch(err){return false;}
  };
  if(rows.some((x,i)=>i!==r.i&&(belongs(x)||samePdf(x[5]))))
    throw Error("Đã có một văn bản An Giang khác cần đối soát, không tạo trùng.");
  if(saved.some((x,i)=>i!==m.i&&(!n||i!==n.i)&&(x[6]===a.identity||samePdf(x[0])||
      (x[1]===a.ref&&/bảng giá đất lần đầu tỉnh an giang/i.test(String(x[2]))))))
    throw Error("Đã có định danh hoặc liên kết PDF địa phương khác.");
  return {pending,result_row:r.i+2,memory_row:m.i+2,alias_row:n?n.i+2:saved.length+2,
    result_before:r.r.slice(),memory_before:m.r.slice(),alias_before:n?n.r.slice():null,
    result_after:[r.r[0],...newExpected],memory_after:updatedMemory,alias_after:pdfMemory,
    verified:{ref:a.ref,agency:a.agency,identity:a.identity,fingerprint:a.fingerprint,old_url:a.old_url,pdf_url:a.pdf_url}};
}

function localIdentityRepair_(ss,data,apply){
  const result=ss.getSheetByName(CONFIG.SHEET_RESULTS),memory=ss.getSheetByName(CONFIG.SHEET_MEMORY);
  if(!result||!memory)throw Error("Thiếu bảng kết quả hoặc bộ nhớ.");
  const rows=result.getLastRow()>1?result.getRange(2,1,result.getLastRow()-1,8).getDisplayValues():[];
  const saved=memory.getLastRow()>1?memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues():[];
  const plan=planLocalIdentityRepair_(rows,saved,data.repair);
  const digest=Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,JSON.stringify(plan))
      .map(b=>(b&255).toString(16).padStart(2,"0")).join("");
  const count=plan.pending?1:0,eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  if(!apply)return {status:"local_identity_repair_preview",count,digest,plan};
  if(data.confirm!=="REPAIR_LOCAL_IDENTITY"||data.digest!==digest)throw Error("Bản đối soát địa phương đã thay đổi.");
  if(plan.pending){
    const a=LOCAL_IDENTITY_AUDIT_,journalName="_Nhật ký sửa định danh địa phương";
    let journal=ss.getSheetByName(journalName);
    if(!journal)journal=ss.insertSheet(journalName);
    const headers=["Thời điểm","Mã đối soát","Số hiệu đúng","Liên kết cũ","Kết quả trước sửa (JSON)","Bộ nhớ trước sửa (JSON)","Kết quả sau (JSON)","Bộ nhớ bí danh sau (JSON)","SHA-256 PDF","PDF gốc","Ngày ban hành"];
    if(journal.getLastRow()===0)journal.getRange(1,1,1,headers.length).setValues([headers]);
    if(!eq(journal.getRange(1,1,1,headers.length).getDisplayValues()[0],headers))
      throw Error("Bảng sao lưu địa phương không đúng cấu trúc.");
    const stamp=Utilities.formatDate(new Date(),CONFIG.TIMEZONE,"dd/MM/yyyy HH:mm:ss");
    const backup=[[stamp,digest,a.ref,a.old_url,JSON.stringify(plan.result_before),JSON.stringify(plan.memory_before),
      JSON.stringify(plan.result_after),JSON.stringify(plan.alias_after),a.pdf_sha256,a.pdf_url,a.issue_date]];
    const range=journal.getRange(journal.getLastRow()+1,1,1,headers.length);
    range.setNumberFormat("@");range.setValues(backup);SpreadsheetApp.flush();
    if(!eq(range.getDisplayValues(),backup))throw Error("Chưa xác nhận bản sao lưu, không sửa.");
    // Recheck uniqueness across both complete fresh tables, then the exact
    // row and alias slot immediately before mutation under the receiver lock.
    const freshRows=result.getRange(2,1,result.getLastRow()-1,8).getDisplayValues();
    const freshMemory=memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues();
    if(!eq(planLocalIdentityRepair_(freshRows,freshMemory,data.repair),plan)||
       !eq(result.getRange(plan.result_row,1,1,8).getDisplayValues()[0],plan.result_before)||
       !eq(memory.getRange(plan.memory_row,1,1,8).getDisplayValues()[0],plan.memory_before)||
       memory.getLastRow()+1!==plan.alias_row)
      throw Error("Dòng hoặc vị trí bí danh đổi sau sao lưu.");
    if(memory.getMaxRows&&memory.getMaxRows()<plan.alias_row)memory.insertRowsAfter(memory.getMaxRows(),plan.alias_row-memory.getMaxRows());
    // Keep the old URL in the hidden memory as an alias with corrected identity.
    // Preserve original date/type, and never insert a second visible result.
    memory.getRange(plan.memory_row,2,1,3).setValues([plan.memory_after.slice(1,4)]);
    memory.getRange(plan.memory_row,7).setValue(a.identity);
    const alias=memory.getRange(plan.alias_row,1,1,8);
    alias.setNumberFormat("@");alias.setValues([plan.alias_after]);
    result.getRange(plan.result_row,3,1,5).setValues([plan.result_after.slice(2,7)]);
    SpreadsheetApp.flush();
  }
  if(!eq(result.getRange(plan.result_row,1,1,8).getDisplayValues()[0],plan.result_after)||
     !eq(memory.getRange(plan.memory_row,1,1,8).getDisplayValues()[0],plan.memory_after)||
     !eq(memory.getRange(plan.alias_row,1,1,8).getDisplayValues()[0],plan.alias_after))
    throw Error("Chưa xác nhận đầy đủ dòng và bí danh; kiểm tra bản lưu trước khi chạy lại.");
  const readback=planLocalIdentityRepair_(result.getRange(2,1,result.getLastRow()-1,8).getDisplayValues(),
      memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues(),data.repair);
  if(readback.pending||!eq(readback.verified,plan.verified))throw Error("Xác nhận sau sửa chưa hoàn chỉnh.");
  return {status:"local_identity_repair_applied",count,digest,verified:plan.verified};
}

// Exact central issuer manifest independently reviewed against public catalogue
// fields and, for TT 66, its actual first-page PDF. Never accept arbitrary
// publisher replacement or a local/annual identity repair through this action.
const CENTRAL_ISSUER_AUDIT_={
  "229/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220903",
    "https://chinhphu.vn/?pageid=27160&docid=220903",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "adcf66c0ba20b78b39ed024d61e3ca140841af58ee31579044dd86fcfd337f96",
    "official_catalogue",
    ""
  ],
  "227/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220902",
    "https://chinhphu.vn/?pageid=27160&docid=220902",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "96eba674dc63852c780caa709bd75dcb67737fec13dcccf19b717ca77a329c85",
    "official_catalogue",
    ""
  ],
  "225/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220901",
    "https://chinhphu.vn/?pageid=27160&docid=220901",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "3f3ab5fee18b30da07ed4874a4f82c24e4d679a5162bb8311464bf3505371dc6",
    "official_catalogue",
    ""
  ],
  "224/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220900",
    "https://chinhphu.vn/?pageid=27160&docid=220900",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "2a84680adb6a647edc695068aad85a9a11646f497b2a564bbc756d440e8b1445",
    "official_catalogue",
    ""
  ],
  "223/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220899",
    "https://chinhphu.vn/?pageid=27160&docid=220899",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "63764b7c5504223ea7985741567b94573b2187aefc29f9ca3f6df9ca48271e28",
    "official_catalogue",
    ""
  ],
  "36/2026/VBHN-TT-BKHCN": [
    "https://chinhphu.vn/?pageid=27160&docid=220888",
    "https://chinhphu.vn/?pageid=27160&docid=220888",
    "2026-12-24",
    "Bộ Khoa học và Công nghệ",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "1f1e2aa0c2ce3305b5e4c7285702c0562e7e13f21d80146655b7b2cac19d9380",
    "official_catalogue",
    ""
  ],
  "82/2026/VBHN-TT-BQP": [
    "https://vanban.chinhphu.vn/?pageid=27160&docid=220897",
    "https://vanban.chinhphu.vn/?pageid=27160&docid=220897",
    "2026-12-24",
    "Bộ Quốc phòng",
    "Hệ thống văn bản Chính phủ - Trang chủ",
    "Văn bản hợp nhất",
    "aeeed2fcc2c564fa14a06f7456f8c41734c82e1ba75a0370e0e6912d7f147605",
    "official_catalogue",
    ""
  ],
  "40/2026/VBHN-TT-BKHCN": [
    "https://chinhphu.vn/?pageid=27160&docid=220892",
    "https://chinhphu.vn/?pageid=27160&docid=220892",
    "2026-12-24",
    "Bộ Khoa học và Công nghệ",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "c76f18fc55474c73c00190260d279865445995072fa578c683580cdac16f4c78",
    "official_catalogue",
    ""
  ],
  "39/2026/VBHN-TT-BKHCN": [
    "https://chinhphu.vn/?pageid=27160&docid=220891",
    "https://chinhphu.vn/?pageid=27160&docid=220891",
    "2026-12-24",
    "Bộ Khoa học và Công nghệ",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "84c739954c795e83bdecad8d1f73b33063639b193840a8b4fb707240dd0aac91",
    "official_catalogue",
    ""
  ],
  "38/2026/VBHN-TT-BKHCN": [
    "https://chinhphu.vn/?pageid=27160&docid=220890",
    "https://chinhphu.vn/?pageid=27160&docid=220890",
    "2026-12-24",
    "Bộ Khoa học và Công nghệ",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "034086cbe648cbe58bd1fae25ef75d82b5cfdc111e661d790d2649cf8f3d4534",
    "official_catalogue",
    ""
  ],
  "37/2026/VBHN-TT-BKHCN": [
    "https://chinhphu.vn/?pageid=27160&docid=220889",
    "https://chinhphu.vn/?pageid=27160&docid=220889",
    "2026-12-24",
    "Bộ Khoa học và Công nghệ",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "d01de42fde31179af403515a3e86745de5c37dcfdfbb6cd1474ea67a3d359805",
    "official_catalogue",
    ""
  ],
  "66/2026/TT-BYT": [
    "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/66-byt.signed.pdf",
    "https://chinhphu.vn/?pageid=27160&docid=220886",
    "2026-12-25",
    "Bộ Y tế",
    "Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Tất cả văn bản",
    "Thông tư",
    "ad4f45dbe21af0a4443fdd7b971baf94a65b5a17c0b11b8adab2c52896f55368",
    "verified_pdf_header",
    "8c6ccc1f73ad1253e8df4f6209b4b2357d2f3283b739515cfd09b3429a6d65b2"
  ],
  "142/2026/VBHN-NĐ-BXD": [
    "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/142-vbhn-bxd.signed.pdf",
    "https://chinhphu.vn/?pageid=27160&docid=220859&classid=0",
    "2026-12-24",
    "Bộ Xây dựng",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "e516c2a86fd9b2d33d941a1745135846b2114cab26419d77de5b51f5728f15ee",
    "official_catalogue_pdf_link",
    "caa5467afc72625578d0dd477ff4428489ea8ce303707e0d0f53c89c569efc0d"
  ],
  "126/2026/VBHN-TT-BNNMT": [
    "https://chinhphu.vn/?pageid=27160&docid=220873",
    "https://chinhphu.vn/?pageid=27160&docid=220873&classid=0",
    "2026-12-24",
    "Bộ Nông nghiệp và Môi trường",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "5221ec03dd9b56171e26ecb25d293750fac2ec2ae03ea733a966c106f96351f7",
    "official_catalogue",
    ""
  ],
  "117/2026/TT-BGDĐT": [
    "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/117-bgddt.signed.pdf",
    "https://chinhphu.vn/?pageid=27160&docid=220850&classid=0",
    "2026-12-24",
    "Bộ Giáo dục và Đào tạo",
    "Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Tất cả văn bản",
    "Thông tư",
    "b3b2d9504a27d8b6b32dcc83e3f7cd4103a0312c9e48e3e6d84b7a5d8ecff45d",
    "verified_pdf_header",
    "9abed20b1c145f31df61cd152fe3f7a5eec2c7c85ff205f10925314f2574f28a"
  ],
  "63/2026/TT-BYT": [
    "https://datafiles.chinhphu.vn/cpp/files/vbpq/2026/12/63-byt.signed.pdf",
    "https://chinhphu.vn/?pageid=27160&docid=220845&classid=0",
    "2026-12-24",
    "Bộ Y tế",
    "Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Tất cả văn bản",
    "Thông tư",
    "f31cf9ca7a62b44a1628a0ece76bdfb705b30046505f0ebef6f04dcbf9bfc38a",
    "verified_pdf_header",
    "f2979341b9f5c0a242a38f935b79f7c881ad1de065bc62b02ce988fbc5fa8b27"
  ],
  "222/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220875",
    "https://chinhphu.vn/?pageid=27160&docid=220875&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "1000c48197a4c4c3aa54ce8116e7b3ffc52b4bf7a149b066513db4baca22a9e6",
    "official_catalogue",
    ""
  ],
  "221/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220874",
    "https://chinhphu.vn/?pageid=27160&docid=220874&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "923335dd12460070bd0a3b0a4c170db584b56b1f7a1b5f5b1087ff5ee2d2f288",
    "official_catalogue",
    ""
  ],
  "220/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220863",
    "https://chinhphu.vn/?pageid=27160&docid=220863&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Tất cả văn bản",
    "Văn bản hợp nhất",
    "aedb1d4f22a9b8a1a56345e3468c3a4346bf26cbb6f88402a130f28c7758f8b7",
    "official_catalogue",
    ""
  ],
  "219/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220862",
    "https://chinhphu.vn/?pageid=27160&docid=220862&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Tất cả văn bản",
    "Văn bản hợp nhất",
    "241e3c773f561fdcd4e26ad788da5e9bbbafb0e7ee330720991444a56b3fb964",
    "official_catalogue",
    ""
  ],
  "218/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220861&classid=2629",
    "https://chinhphu.vn/?pageid=27160&docid=220861&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ - Luật - Pháp lệnh - Văn bản hợp nhất",
    "Văn bản hợp nhất",
    "8da5572e913895a7f76c8ca41714e212dd38a68739b3bfb3c7812e955ecb01b7",
    "official_catalogue",
    ""
  ],
  "217/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220860",
    "https://chinhphu.vn/?pageid=27160&docid=220860&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "d6b81fbf212b5eec48ee02b7985ba847107b5c145a0fd2590442f5b48591a88d",
    "official_catalogue",
    ""
  ],
  "216/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220831",
    "https://chinhphu.vn/?pageid=27160&docid=220831&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "76c926e447c57c953251e3266da3da6fe41e891bf8ee9b03fced8464d4a09a87",
    "official_catalogue",
    ""
  ],
  "215/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220830",
    "https://chinhphu.vn/?pageid=27160&docid=220830&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "6422aab894ab60b984a889a860e0b84550940f989e8484a2ac23f4896e74d0ee",
    "official_catalogue",
    ""
  ],
  "214/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220829",
    "https://chinhphu.vn/?pageid=27160&docid=220829&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "4bd20645914bd9baeb34b228d24d6986e8a61710934bad22f960613b8960979f",
    "official_catalogue",
    ""
  ],
  "213/2026/VBHN-LQ-VPQH": [
    "https://chinhphu.vn/?pageid=27160&docid=220828",
    "https://chinhphu.vn/?pageid=27160&docid=220828&classid=0",
    "2026-12-23",
    "Văn phòng Quốc hội",
    "Hệ thống Văn bản Chính phủ",
    "Văn bản hợp nhất",
    "6fde97ba611cffc02c7abe30694b25fb643e9ec0e9a87064fe53db6f0dd32752",
    "official_catalogue",
    ""
  ]
};

function planCentralIssuerRepair_(rows,saved,repairs) {
  if(!Array.isArray(repairs)||!repairs.length||repairs.length>12)throw Error("Lô sửa cơ quan không hợp lệ.");
  const seen=new Set(),plan=[];
  for(const e of repairs){
    const fields=[e.url,e.catalog_url,e.issue_date,e.agency,e.old_agency,e.doc_type,e.fingerprint,e.proof_kind,e.pdf_sha256];
    const approved=CENTRAL_ISSUER_AUDIT_[e.ref];
    const issuerSuffix=String(e.ref||"").split("/").pop();
    const identity="number:"+e.ref+"|issuer:"+issuerSuffix+"|locality:|authority:";
    if(!approved||JSON.stringify(fields)!==JSON.stringify(approved)||seen.has(e.ref)||
       !e.title||e.memory_title!==String(e.title).toLowerCase()||e.memory_identity!==identity)
      throw Error("Hồ sơ cơ quan ngoài phạm vi kiểm toán.");
    seen.add(e.ref);
    const results=rows.map((r,i)=>({r,i})).filter(x=>String(x.r[5])===e.url);
    const memory=saved.map((r,i)=>({r,i})).filter(x=>String(x.r[0])===e.url);
    if(results.length!==1||memory.length!==1)throw Error("Không tìm thấy đúng một dòng kết quả và bộ nhớ.");
    const a=results[0],b=memory[0];
    if(a.r[1]!==e.doc_type||a.r[3]!==e.title||a.r[4]!==e.ref||a.r[6]!==e.fingerprint||
       ![e.old_agency,e.agency].includes(a.r[2])||
       b.r[1]!==e.ref||b.r[2]!==e.memory_title||b.r[3]!==e.fingerprint||
       b.r[4]!==e.doc_type||b.r[6]!==e.memory_identity||b.r[7])
      throw Error("Dòng kết quả hoặc bộ nhớ đã thay đổi; lập đối soát mới.");
    plan.push({ref:e.ref,url:e.url,agency:e.agency,old_agency:e.old_agency,doc_type:e.doc_type,
      proof_kind:e.proof_kind,catalog_url:e.catalog_url,proof:e.pdf_sha256,issue_date:e.issue_date,
      fingerprint:e.fingerprint,identity:e.memory_identity,needs_change:a.r[2]!==e.agency,
      result_row:a.i+2,memory_row:b.i+2,result_before:a.r.slice(),memory_before:b.r.slice()});
  }
  return plan;
}
function centralIssuerRepair_(ss,data,apply){
  const result=ss.getSheetByName(CONFIG.SHEET_RESULTS),memory=ss.getSheetByName(CONFIG.SHEET_MEMORY);
  if(!result||!memory)throw Error("Thiếu bảng kết quả hoặc bộ nhớ.");
  const rows=result.getLastRow()>1?result.getRange(2,1,result.getLastRow()-1,8).getDisplayValues():[];
  const saved=memory.getLastRow()>1?memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues():[];
  const plan=planCentralIssuerRepair_(rows,saved,data.repairs);
  const pending=plan.filter(p=>p.needs_change);
  const digest=Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,JSON.stringify(plan))
      .map(b=>(b&255).toString(16).padStart(2,"0")).join("");
  if(!apply)return {status:"central_issuer_repair_preview",count:pending.length,digest,plan};
  // Even an idempotent retry uses a fresh digest and actual readback.
  if(data.confirm!=="REPAIR_CENTRAL_ISSUER"||data.digest!==digest)throw Error("Bản đối soát đã thay đổi.");
  if(pending.length){
    const journalName="_Nhật ký sửa cơ quan văn bản";
    let journal=ss.getSheetByName(journalName);
    if(!journal)journal=ss.insertSheet(journalName);
    const headers=["Thời điểm","Mã đối soát","Số hiệu","Liên kết","Kết quả trước sửa (JSON)","Bộ nhớ trước sửa (JSON)","Cơ quan đúng","Nguồn đối soát","Loại bằng chứng","SHA-256 PDF","Ngày ban hành"];
    if(journal.getLastRow()===0)journal.getRange(1,1,1,headers.length).setValues([headers]);
    if(JSON.stringify(journal.getRange(1,1,1,headers.length).getDisplayValues()[0])!==JSON.stringify(headers))throw Error("Bảng sao lưu không đúng cấu trúc.");
    const stamp=Utilities.formatDate(new Date(),CONFIG.TIMEZONE,"dd/MM/yyyy HH:mm:ss");
    const backups=pending.map(p=>[stamp,digest,p.ref,p.url,JSON.stringify(p.result_before),JSON.stringify(p.memory_before),p.agency,p.catalog_url,p.proof_kind,p.proof,p.issue_date]);
    const range=journal.getRange(journal.getLastRow()+1,1,backups.length,headers.length);
    range.setNumberFormat("@");range.setValues(backups);SpreadsheetApp.flush();
    if(JSON.stringify(range.getDisplayValues())!==JSON.stringify(backups))throw Error("Chưa xác nhận bản sao lưu.");
    for(const p of pending){
      if(JSON.stringify(result.getRange(p.result_row,1,1,8).getDisplayValues()[0])!==JSON.stringify(p.result_before)||
         JSON.stringify(memory.getRange(p.memory_row,1,1,8).getDisplayValues()[0])!==JSON.stringify(p.memory_before))
        throw Error("Dòng đã thay đổi; giữ nguyên bản sao lưu.");
      // The only permitted mutation is the result's issuer cell. Its central
      // identity, link, fingerprint, title and hidden memory row are unchanged.
      result.getRange(p.result_row,3).setValue(p.agency);
    }
    SpreadsheetApp.flush();
  }
  const verified=[];
  for(const p of plan){
    const a=result.getRange(p.result_row,1,1,8).getDisplayValues()[0],b=memory.getRange(p.memory_row,1,1,8).getDisplayValues()[0];
    const expected=p.result_before.slice();expected[2]=p.agency;
    if(JSON.stringify(a)!==JSON.stringify(expected)||JSON.stringify(b)!==JSON.stringify(p.memory_before))
      throw Error("Chưa xác nhận đúng cơ quan hoặc bộ nhớ; không cấp xác nhận.");
    verified.push({ref:p.ref,url:p.url,agency:p.agency,identity:p.identity,fingerprint:p.fingerprint});
  }
  return {status:"central_issuer_repair_applied",count:pending.length,digest,verified};
}

function readPdfSnapshot_(ss) {
  const result=ss.getSheetByName(CONFIG.SHEET_RESULTS);
  if(!result) throw new Error("Thiếu bảng kết quả.");
  const memory=ensureMemorySheet_(ss);
  const rows=result.getLastRow()>=2?result.getRange(2,1,result.getLastRow()-1,8).getDisplayValues():[];
  const saved=memory.getLastRow()>=2?memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues():[];
  return {result,memory,rows,saved};
}
function completePdf_(ss,d,snapshot) {
  const {result,memory,rows,saved}=snapshot||readPdfSnapshot_(ss);
  const plan=planPdfCompletion_(rows,d);
  const ref=pdfReference_(d.doc_number);
  const link=normalizeUrl_(d.link);
  if(saved.some(r=>pdfReference_(r[1])===ref && /^archived:/i.test(String(r[7]||"")))) throw new Error("Bản ghi đã lưu trữ; cần khôi phục riêng.");
  const now=Utilities.formatDate(new Date(),CONFIG.TIMEZONE,"dd/MM/yyyy HH:mm:ss");
  if(plan.status==="pdf_updated") {
    const old=result.getRange(plan.row,6);
    const previous=String(old.getDisplayValue()||"");
    // Preserve earlier evidence in a cell note; leave timestamp, title and other columns intact.
    const note=String(old.getNote()||"");
    old.setNote((note?note+"\n":"")+"Nguồn trước khi tìm được PDF: "+previous);
    const existingType=String(rows[plan.row-2][1]||"");
    if(existingType!==String(d.doc_type)) {
      result.getRange(plan.row,2).setNote("Loại văn bản trước khi xác minh PDF: "+existingType);
      result.getRange(plan.row,2,1,2).setValues([[d.doc_type,cleanAgency_(d.agency)]]);
    }
    result.getRange(plan.row,5).setValue(ref);
    old.setValue(link);
  } else if(plan.status==="pdf_added") {
    result.insertRowsAfter(1,1);
    result.getRange(2,1,1,8).setValues([[now,d.doc_type,cleanAgency_(d.agency),String(d.title||ref),ref,link,String(d.fingerprint||""),String(d.category||"Văn bản quy phạm pháp luật")]]);
    formatBatchRows_(result,2,1,0);
  }
  // The old URL remains in memory; append the verified PDF alias exactly once.
  let newMemoryRow=null;
  if(!saved.some(r=>normalizeUrl_(r[0])===link && pdfReference_(r[1])===ref)) {
    newMemoryRow=[link,ref,String(d.title||ref).toLowerCase(),String(d.fingerprint||""),d.doc_type,now,String(d.identity||"")];
    memory.getRange(memory.getLastRow()+1,1,1,7).setValues([newMemoryRow]);
  }
  SpreadsheetApp.flush();
  // Read back the actual cell, including on idempotent retry.
  const target=plan.status==="pdf_added"?2:plan.row;
  if(normalizeUrl_(result.getRange(target,6).getDisplayValue())!==link || pdfReference_(result.getRange(target,5).getDisplayValue())!==ref) throw new Error("Không xác nhận được PDF trên bảng kết quả.");
  // Update the shared snapshot only after readback; failed operations trigger
  // a fresh read before the next item in the batch.
  if(plan.status==="pdf_added")rows.unshift([now,d.doc_type,cleanAgency_(d.agency),String(d.title||ref),ref,link,String(d.fingerprint||""),String(d.category||"Văn bản quy phạm pháp luật")]);
  else if(plan.status==="pdf_updated"){if(String(rows[target-2][1])!==String(d.doc_type)){rows[target-2][1]=d.doc_type;rows[target-2][2]=cleanAgency_(d.agency);}rows[target-2][4]=ref;rows[target-2][5]=link;}
  if(newMemoryRow)saved.push(newMemoryRow);
  return {status:plan.status,doc_number:ref,link:String(d.link)};
}
function pdfErrorCode_(error) {
  const message=String(error&&error.message||error||"").toLowerCase();
  for(const [phrase,code] of [
    ["đã có pdf khác","PDF_CONFLICT"],["nhiều dòng cùng số hiệu","DUPLICATE_ROWS"],
    ["bản ghi đã lưu trữ","ARCHIVED_RECORD"],["link pdf đang gắn","URL_CONFLICT"],
    ["thiếu bằng chứng pdf","PROOF_REJECTED"],["không xác nhận được pdf","READBACK_FAILED"]
  ])if(message.includes(phrase))return code;
  return "DELIVERY_UNCLASSIFIED";
}
function completePdfBatch_(ss,documents) {
  if(!Array.isArray(documents)||documents.length<1||documents.length>4)
    throw new Error("Lô PDF phải có từ 1 đến 4 hồ sơ.");
  const keys=new Set();
  for(const d of documents){
    if(!d||!pdfReference_(d.doc_number)||typeof d.link!=="string"||!d.link||keys.has(pdfReference_(d.doc_number)))
      throw new Error("Lô PDF có định danh thiếu hoặc trùng.");
    keys.add(pdfReference_(d.doc_number));
  }
  let snapshot=null;const results=[];
  for(const d of documents){
    try{
      if(!snapshot)snapshot=readPdfSnapshot_(ss);
      results.push(completePdf_(ss,d,snapshot));
    }catch(error){
      snapshot=null;
      results.push({status:"error",doc_number:String(d.doc_number),link:String(d.link),error_code:pdfErrorCode_(error)});
    }
  }
  return {status:"pdf_batch",results};
}

function saveResults_(ss, data) {
  const resultSheet = ss.getSheetByName(CONFIG.SHEET_RESULTS);
  if (!resultSheet) throw new Error('Không tìm thấy sheet "' + CONFIG.SHEET_RESULTS + '".');
  if (!String(resultSheet.getRange(1, 8).getDisplayValue() || "").trim()) resultSheet.getRange(1, 8).setValue("Nhóm văn bản");
  const memory = ensureMemorySheet_(ss);
  const incoming = Array.isArray(data.new_docs) ? data.new_docs : [];
  const auditedKeys=new Set(ANGIANG_LEGACY_COMPARISONS_.map(a=>a[6]));
  let auditedLegacy=new Map();
  // Extra read only when this batch carries one of the eight audited IDs.
  if(incoming.some(d=>auditedKeys.has(String(d.identity||"").trim()))){
    const initialVisible=resultSheet.getLastRow()>1?resultSheet.getRange(2,1,resultSheet.getLastRow()-1,8).getDisplayValues():[];
    const initialMemory=memory.getLastRow()>1?memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues():[];
    auditedLegacy=angiangLegacyComparisons_(initialVisible,initialMemory);
  }
  const migrated = backfillLegacyMemory_(ss, memory);
  if (migrated) Logger.log("Đã khôi phục " + migrated + " bản ghi cũ trước khi chống trùng.");
  const now = Utilities.formatDate(new Date(), CONFIG.TIMEZONE, "dd/MM/yyyy HH:mm:ss");
  const existing = new Set();
  const existingLinks = new Set();
  const archivedLinks = new Set();

  if (memory.getLastRow() >= 2) {
    const saved = memory.getRange(2, 1, memory.getLastRow() - 1, 8).getDisplayValues();
    saved.forEach(row => {
      if (row[0]) existingLinks.add(resultComparisonLink_(row[0]));
      if (row[6]) existing.add(String(row[6]).trim());
      if (row[0] && /^archived:[a-f0-9]{40}$/i.test(String(row[7] || ""))) archivedLinks.add(resultComparisonLink_(row[0]));
    });
  }

  const resultLinks = new Set(), visibleIdentities = new Set(), archivedIdentities = new Set();
  if (resultSheet.getLastRow() >= 2) {
    resultSheet.getRange(2, 1, resultSheet.getLastRow() - 1, 8).getDisplayValues().forEach(row => {
      const link = normalizeUrl_(row[5]);
      if (link){resultLinks.add(resultComparisonLink_(link));visibleIdentities.add(legacyDocumentIdentity_(row[4],row[3],row[2],link));}
    });
  }
  if(memory.getLastRow()>=2){
    memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues().forEach(row=>{
      const key=String(row[6]||"").trim();
      if(key&&resultLinks.has(resultComparisonLink_(row[0])))visibleIdentities.add(key);
      if(key&&/^archived:[a-f0-9]{40}$/i.test(String(row[7]||"")))archivedIdentities.add(key);
    });
  }

  // Repair-safe two-table write: if a previous request wrote memory but failed
  // before writing the visible result (or vice versa), a retry repairs only the
  // missing side instead of losing the document or creating a duplicate row.
  const fresh = [];
  incoming.forEach(doc => {
    const link = normalizeUrl_(doc.link || "");
    const comparisonLink = resultComparisonLink_(link);
    const identity = String(doc.identity || "").trim() || ("url:" + link);
    if (!link || archivedLinks.has(comparisonLink) || archivedIdentities.has(identity)) return;
    // A proven historical pair represents this exact canonical identity.
    // Do not create even a new hidden row: the old key must remain immutable.
    if (angiangLegacyMatch_(auditedLegacy,doc)) return;
    const memoryHasLink = existingLinks.has(comparisonLink);
    const identityExistsElsewhere = visibleIdentities.has(identity) && !resultLinks.has(comparisonLink);
    const addMemory = !memoryHasLink && !existing.has(identity);
    const addResult = !resultLinks.has(comparisonLink) && !identityExistsElsewhere;
    if (!addMemory && !addResult) return;
    fresh.push({doc: doc, link: link, identity: identity, addMemory: addMemory, addResult: addResult});
    if (addMemory) {
      existingLinks.add(comparisonLink);
      existing.add(identity);
    }
    if (addResult) {resultLinks.add(comparisonLink);visibleIdentities.add(identity);}
  });

  if (fresh.length) {
    const resultItems = fresh.filter(item => item.addResult);
    const memoryItems = fresh.filter(item => item.addMemory);
    if (memoryItems.length) {
      const memoryRows = memoryItems.map(item => {
        const d = item.doc;
        return [item.link, String(d.doc_number || ""), String(d.title || "").toLowerCase(),
          String(d.fingerprint || ""), String(d.doc_type || ""), now, item.identity];
      });
      const memStart = memory.getLastRow() + 1;
      memory.getRange(memStart, 1, memoryRows.length, 7).setValues(memoryRows);
    }
    if (resultItems.length) {
      const resultRows = resultItems.map(item => {
        const d = item.doc;
        return [now, String(d.doc_type || ""), cleanAgency_(d.agency), String(d.title || ""),
          String(d.doc_number || ""), String(d.link || ""), String(d.fingerprint || ""),
          String(d.category || "Văn bản khác")];
      });
      const previousBg = resultSheet.getLastRow() >= 2 ? resultSheet.getRange(2, 1).getBackground() : "#cfe2f3";
      const batchIndex = previousBg === "#d9ead3" ? 1 : 0;
      resultSheet.insertRowsAfter(1, resultRows.length);
      resultSheet.getRange(2, 1, resultRows.length, 8).setValues(resultRows);
      formatBatchRows_(resultSheet, 2, resultRows.length, batchIndex);
    }
  }

  const sourceStatus = Array.isArray(data.source_status) ? data.source_status : [];
  const sourceSheet = ss.getSheetByName(CONFIG.SHEET_SOURCES);
  if (sourceSheet && sourceStatus.length && sourceSheet.getLastRow() >= 2) {
    const sourceRows = sourceSheet.getRange(2, 2, sourceSheet.getLastRow() - 1, 1).getDisplayValues();
    const rowByUrl = new Map();
    sourceRows.forEach((row, index) => {
      const key = normalizeUrl_(row[0]);
      if (key && !rowByUrl.has(key)) rowByUrl.set(key, index + 2);
    });
    sourceStatus.forEach(st => {
      const key = normalizeUrl_(st.url || "");
      const row = rowByUrl.get(key);
      if (row) sourceSheet.getRange(row, 5, 1, 3)
        .setValues([[Number(st.count || 0), now, String(st.status || "")]]);
    });
  }

  const reviewDocs = Array.isArray(data.review_docs) ? data.review_docs : [];
  const reviewAdded = saveReviewDocs_(ss, reviewDocs, now);
  const reviewUpdates = Array.isArray(data.review_updates) ? data.review_updates : [];
  const reviewUpdated = updateReviewDocs_(ss, reviewUpdates);
  if (data.refresh_radar === true || reviewUpdated) updateMissingDocumentRadar_(ss);
  SpreadsheetApp.flush();
  return {status: "saved", added: fresh.filter(item => item.addResult).length,
    repaired_memory_only: fresh.filter(item => item.addMemory && !item.addResult).length,
    repaired_result_only: fresh.filter(item => item.addResult && !item.addMemory).length,
    skipped_duplicates: incoming.length - fresh.filter(item => item.addResult).length,
    sent_to_date_review: reviewAdded, review_updated: reviewUpdated};
}


function saveReviewDocs_(ss, docs, now, fast) {
  const name = "Cần xác minh ngày";
  let sheet = ss.getSheetByName(name);
  if (!sheet) sheet = ss.insertSheet(name);
  if (sheet.getLastRow() === 0) {
    sheet.getRange(1, 1, 1, 7).setValues([[
      "Thời điểm phát hiện", "Nguồn", "Tiêu đề", "Số hiệu",
      "Liên kết", "Ngày đăng nguồn", "Lý do cần xác minh"
    ]]);
  }

  const seen = new Set();
  if (sheet.getLastRow() >= 2) {
    sheet.getRange(2, 5, sheet.getLastRow() - 1, 1).getDisplayValues().forEach(r => {
      if (r[0]) seen.add(normalizeUrl_(r[0]));
    });
  }

  const rows = [];
  (Array.isArray(docs) ? docs : []).forEach(d => {
    const link = normalizeUrl_(d.link || "");
    if (!link || seen.has(link)) return;
    seen.add(link);
    rows.push([now, reviewSafeText_(d.agency), reviewSafeText_(d.title),
      reviewSafeText_(d.doc_number), String(d.link || ""),
      reviewSafeText_(d.published_date), reviewSafeText_(d.reason || "Không xác định được ngày.")]);
  });

  if (rows.length) {
    // New records are inserted directly below the header, never appended at the bottom.
    sheet.insertRowsAfter(1, rows.length);
    sheet.getRange(2, 1, rows.length, 7).setValues(rows);
  }

  // New records are already newest-first; preserve manual columns with their rows.
  // Avoid rewriting the entire review sheet during a no-new-review export.
  if (rows.length) formatNewReviewRows_(sheet,rows.length);
  return rows.length;
}

function updateReviewDocs_(ss, updates) {
  if (!Array.isArray(updates) || !updates.length) return 0;
  const sheet = ss.getSheetByName("Cần xác minh ngày");
  if (!sheet || sheet.getLastRow() < 2) return 0;

  const values = sheet.getRange(2, 5, sheet.getLastRow() - 1, 1).getDisplayValues();
  const rowByUrl = new Map();
  values.forEach((row, index) => {
    const key = normalizeUrl_(row[0]);
    if (key && !rowByUrl.has(key)) rowByUrl.set(key, index + 2);
  });

  let updated = 0;
  updates.forEach(item => {
    const link = normalizeUrl_(item.link || "");
    const row = rowByUrl.get(link);
    if (!row) return;

    const status = String(item.status || "pending").trim().toLowerCase();
    const date = String(item.verified_date || "").trim();
    const basis = String(item.date_basis || "").trim();
    const attempts = Math.max(0, Number(item.attempts || 0));
    const reason = String(item.reason || "").trim().slice(0, 240);
    const dateLabel = basis === "issue_date" ? "ngày ban hành" :
      (basis === "source_posted_date" ? "ngày đăng nguồn" : "ngày xác minh");
    let message = "";

    if (status === "verified_included") {
      message = "Đã xác minh " + dateLabel + ": " + date + "; đã chuyển sang Văn Bản Mới.";
    } else if (status === "excluded_old") {
      message = "Đã xác minh " + dateLabel + ": " + date + "; loại do vượt bộ lọc 60 ngày.";
    } else if (status === "excluded_by_filter") {
      message = "Loại theo bộ lọc nội dung: " + (reason || "không thuộc phạm vi theo dõi.");
    } else if (status === "already_seen") {
      message = "Đã xác minh " + dateLabel + ": " + date + "; văn bản đã tồn tại, không ghi trùng.";
    } else if (status === "manual_review" || status === "needs_manual_review") {
      message = "Cần kiểm tra thủ công: " + (reason || "chưa xác định được loại văn bản.");
    } else if (status === "fetch_error") {
      message = "Chưa xác minh được ngày (lần thử " + attempts + "/3). Lỗi: " + reason;
    } else if (status === "not_found") {
      message = "Chưa tìm thấy ngày trên trang chi tiết (lần thử " + attempts + "/3).";
    } else {
      message = "Đang chờ xác minh ngày (lần thử " + attempts + "/3).";
    }

    sheet.getRange(row, 7).setValue(message);
    updated += 1;
  });
  return updated;
}

function parseReviewTimestamp_(value) {
  if (value instanceof Date && !isNaN(value.getTime())) return value.getTime();
  if (typeof value === "number" && isFinite(value) && value > 0) return value;
  const raw = String(value || "").trim();
  if (!raw) return 0;
  const match = raw.match(/^(\d{2})\/(\d{2})\/(\d{4})(?:\s+(\d{2}):(\d{2}):(\d{2}))?$/);
  if (!match) return 0;
  return new Date(Number(match[3]), Number(match[2]) - 1, Number(match[1]),
    Number(match[4] || 0), Number(match[5] || 0), Number(match[6] || 0)).getTime();
}

function formatAndSortReviewSheet_(sheet) {
  const lastRow = sheet.getLastRow();
  sheet.getRange(1, 1, 1, 7).setFontFamily("Times New Roman").setFontSize(11)
    .setFontWeight("bold").setBackground("#d9ead3").setWrap(true)
    .setHorizontalAlignment("center").setVerticalAlignment("middle");
  sheet.setFrozenRows(1);
  if (lastRow < 2) return;

  const body = sheet.getRange(2, 1, lastRow - 1, 7);
  // Preserve timestamps from merged groups before unmerging and sorting.
  const values = body.getValues();
  const firstColumn = sheet.getRange(2, 1, lastRow - 1, 1);
  firstColumn.getMergedRanges().forEach(range => {
    if (range.getColumn() !== 1 || range.getNumColumns() !== 1) return;
    const start = range.getRow() - 2;
    if (start < 0 || start >= values.length) return;
    const timestamp = values[start][0];
    for (let i = start + 1; i < Math.min(values.length, start + range.getNumRows()); i++) {
      if (!values[i][0]) values[i][0] = timestamp;
    }
  });
  body.breakApart();
  // New rows are inserted at the top. Do not reorder A:G independently of manual H:K.
  body.setValues(values);

  body.setFontFamily("Times New Roman").setFontSize(11).setFontWeight("normal")
    .setFontColor("#000000").setBackground("#ffffff").setVerticalAlignment("middle")
    .setWrap(true).setBorder(true, true, true, true, true, true, "#d9d9d9", SpreadsheetApp.BorderStyle.SOLID);

  let groupStartIndex = 0;
  let current = String(values[0][0] || "");
  const groups = [];
  for (let i = 1; i <= values.length; i++) {
    const next = i < values.length ? String(values[i][0] || "") : null;
    if (next !== current) {
      groups.push({start: groupStartIndex + 2, count: i - groupStartIndex});
      groupStartIndex = i;
      current = next;
    }
  }

  groups.forEach((group, index) => {
    const time = sheet.getRange(group.start, 1, group.count, 1);
    time.setBackground(index % 2 === 0 ? "#d9ead3" : "#cfe2f3")
      .setHorizontalAlignment("center").setVerticalAlignment("middle");
    if (group.count > 1) time.mergeVertically();
    sheet.getRange(group.start, 2, group.count, 1)
      .setBackground(index % 2 === 0 ? "#fce8e6" : "#ede7f6")
      .setFontColor("#1155cc").setHorizontalAlignment("center");
    sheet.getRange(group.start, 3, group.count, 1).setHorizontalAlignment("left");
    sheet.getRange(group.start, 4, group.count, 1).setHorizontalAlignment("center");
    sheet.getRange(group.start, 5, group.count, 1).setFontColor("#1155cc")
      .setHorizontalAlignment("left").setWrapStrategy(SpreadsheetApp.WrapStrategy.CLIP);
    sheet.getRange(group.start, 6, group.count, 1).setHorizontalAlignment("center");
    sheet.getRange(group.start, 7, group.count, 1).setHorizontalAlignment("left");
  });

  sheet.setColumnWidth(1, 145);
  sheet.setColumnWidth(2, 190);
  sheet.setColumnWidth(3, 420);
  sheet.setColumnWidth(4, 130);
  sheet.setColumnWidth(5, 260);
  sheet.setColumnWidth(6, 125);
  sheet.setColumnWidth(7, 250);
}
function cleanAgency_(value) {
  return String(value || "").replace(/^Nguồn tự thêm\s*\((.*)\)$/i, "$1").trim();
}

function normalizeUrl_(value) {
  const raw = String(value || "").trim();
  if (!raw) return "";
  // Same official Thanh Hóa document ID is served at Home/home.
  // Keep every existing row and the raw displayed link; compare one key.
  const thanhHoa = raw.match(/^https?:\/\/dbndthanhhoa\.gov\.vn\/portal\/(?:Home|home)\/van-ban\/details\.aspx\?v=(\d+)(?:#.*)?$/);
  if (thanhHoa) return "https://dbndthanhhoa.gov.vn/portal/Home/van-ban/details.aspx?v=" + thanhHoa[1];
  try {
    const parsed = new URL(raw);
    parsed.hash = "";
    Array.from(parsed.searchParams.keys()).forEach(key => {
      const lower = key.toLowerCase();
      if (lower.indexOf("utm_") === 0 || ["fbclid", "gclid", "ref", "source"].indexOf(lower) !== -1) {
        parsed.searchParams.delete(key);
      }
    });
    const path = parsed.pathname.replace(/\/+$/, "") || "/";
    return parsed.protocol.toLowerCase() + "//" + parsed.host.toLowerCase() +
      path + (parsed.searchParams.toString() ? "?" + parsed.searchParams.toString() : "");
  } catch (ignored) {
    return raw.replace(/#.*$/, "").replace(/\/$/, "");
  }
}

// Comparison-only alias matching the independently audited Python Party portal rule.
// Never use this key for historical memory writes, PDF replacement, archive hashes,
// or source registry URLs. Preserve exact stored and receipt-echo links.
// Independently audited public records; mirror of angiang_legacy_identity_audits.json.
// Comparison only: never change historical keys, fingerprints or stored links.
const ANGIANG_LEGACY_COMPARISONS_ = [
  [
    "https://stc.angiang.gov.vn/trang/VanBan/chitietvb.aspx?loaivb=V%C4%83n+b%E1%BA%A3n+Ch%E1%BB%89+%C4%91%E1%BA%A1o+%C4%91i%E1%BB%81u+h%C3%A0nh&itemID=642",
    "68/2026/NQ-HĐND",
    "Hội đồng nhân dân",
    "68/2026/NQ-HĐND : NGHỊ QUYẾT Quy định mức hỗ trợ phát triển thủy lợi nhỏ, thủy lợi nội đồng và tưới tiên tiến, tiết kiệm nước trên địa bàn tỉnh An Giang",
    "9028b01cfac4f8f9e8d01c9fc64040deac063768e30288539e8b109f57c0508c",
    "url:https://stc.angiang.gov.vn/trang/VanBan/chitietvb.aspx?itemID=642&loaivb=V%C4%83n+b%E1%BA%A3n+Ch%E1%BB%89+%C4%91%E1%BA%A1o+%C4%91i%E1%BB%81u+h%C3%A0nh",
    "number:68/2026/NQ-HĐND|issuer:NQ-HĐND|locality:an giang|authority:hđnd",
    "2026-10-30"
  ],
  [
    "https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt&itemID=484",
    "91/2026/NQ-HĐND",
    "Hội đồng nhân dân",
    "91/2026/NQ-HĐND : Nghị quyết quy định mức chi sự nghiệp bảo vệ môi trường trên địa bàn tỉnh An Giang",
    "d77fb183b710cb8b57d43fc58d3414e6401aa78067e2bc41d8c203dbea8f60a1",
    "url:https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?itemID=484&loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt",
    "number:91/2026/NQ-HĐND|issuer:NQ-HĐND|locality:an giang|authority:hđnd",
    "2026-12-08"
  ],
  [
    "https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt&itemID=471",
    "81/2026/NQ-HĐND",
    "HĐND An Giang",
    "81/2026/NQ-HĐND : Nghị quyết Quy định hỗ trợ tiền đóng bảo hiểm xã hội cho người tham gia bảo hiểm xã hội tự nguyện trên địa bàn tỉnh An Giang",
    "025c1f67e643185d5ae4be2b3012368824ddc814e379b564e74b95d1b379e8b2",
    "url:https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?itemID=471&loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt",
    "number:81/2026/NQ-HĐND|issuer:NQ-HĐND|locality:an giang|authority:hđnd",
    "2026-10-30"
  ],
  [
    "https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?lname=QuanLyVanBan&loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt&itemID=471",
    "81/2026/NQ-HĐND",
    "HĐND An Giang",
    "81/2026/NQ-HĐND : Nghị quyết Quy định hỗ trợ tiền đóng bảo hiểm xã hội cho người tham gia bảo hiểm xã hội tự nguyện trên địa bàn tỉnh An Giang",
    "025c1f67e643185d5ae4be2b3012368824ddc814e379b564e74b95d1b379e8b2",
    "url:https://vpddbqh-hdnd.angiang.gov.vn/trang/VanBan/chitietvb.aspx?itemID=471&lname=QuanLyVanBan&loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt",
    "number:81/2026/NQ-HĐND|issuer:NQ-HĐND|locality:an giang|authority:hđnd",
    "2026-10-30"
  ],
  [
    "https://luatvietnam.vn/tai-nguyen/quyet-dinh-158-2026-qd-ubnd-an-giang-bai-bo-quyet-dinh-linh-vuc-nong-nghiep-moi-truong-459207-d2.html",
    "158/2026/QĐ-UBND",
    "LuatVietnam - Văn bản mới",
    "Quyết định 158/2026/QĐ-UBND của Ủy ban nhân dân tỉnh An Giang bãi bỏ các quyết định quy phạm pháp luật thuộc lĩnh vực nông nghiệp và môi trường do Ủy ban nhân dân tỉnh ban hành",
    "b69586ce9d75784dfb0b35178ce134264cf6e44bc8164ae539fb65a7d39ab466",
    "url:https://luatvietnam.vn/tai-nguyen/quyet-dinh-158-2026-qd-ubnd-an-giang-bai-bo-quyet-dinh-linh-vuc-nong-nghiep-moi-truong-459207-d2.html",
    "number:158/2026/QĐ-UBND|issuer:QĐ-UBND|locality:an giang|authority:ubnd",
    "2026-12-04"
  ],
  [
    "https://luatvietnam.vn/chinh-sach/quyet-dinh-153-2026-qd-ubnd-an-giang-ho-tro-phat-trien-nganh-nghe-nong-thon-va-lang-nghe-458569-d2.html",
    "153/2026/QĐ-UBND",
    "LuatVietnam - Văn bản mới - Văn bản UBND",
    "Quyết định 153/2026/QĐ-UBND của Ủy ban nhân dân tỉnh An Giang ban hành Quy định chính sách hỗ trợ phát triển ngành nghề nông thôn và làng nghề trên địa bàn tỉnh An Giang",
    "8904e01705486dec3f0f41d757ebd35ae97e9d1c481cd536079311d213b002fe",
    "number:153/2026/QĐ-UBND|issuer:QĐ-UBND|locality:unresolved-source:luatvietnam.vn|authority:",
    "number:153/2026/QĐ-UBND|issuer:QĐ-UBND|locality:an giang|authority:ubnd",
    "2026-12-01"
  ],
  [
    "https://luatvietnam.vn/tai-nguyen/quyet-dinh-152-2026-qd-ubnd-an-giang-quan-ly-khai-thac-bao-ve-phat-trien-nguon-loi-thuy-san-458568-d2.html",
    "152/2026/QĐ-UBND",
    "LuatVietnam - Văn bản mới - Văn bản luật Việt Nam",
    "Quyết định 152/2026/QĐ-UBND của Ủy ban nhân dân tỉnh An Giang ban hành Quy định về quản lý hoạt động khai thác, bảo vệ và phát triển nguồn lợi thủy sản trên địa bàn tỉnh An Giang",
    "0ef250ab3d0fae51477ae3f3a799c1d1a70cb36e1904aeed0a35490d0fcb61f6",
    "number:152/2026/QĐ-UBND|issuer:QĐ-UBND|locality:unresolved-source:luatvietnam.vn|authority:",
    "number:152/2026/QĐ-UBND|issuer:QĐ-UBND|locality:an giang|authority:ubnd",
    "2026-12-01"
  ],
  [
    "https://luatvietnam.vn/nong-nghiep/quyet-dinh-146-2026-qd-ubnd-an-giang-quy-dinh-trinh-tu-thu-tuc-ho-tro-chinh-sach-chong-khai-thac-iuu-458224-d2.html",
    "146/2026/QĐ-UBND",
    "LuatVietnam - Văn bản mới",
    "Quyết định 146/2026/QĐ-UBND của Ủy ban nhân dân tỉnh An Giang quy định trình tự, thủ tục hỗ trợ thực hiện chính sách chống khai thác hải sản bất hợp pháp, không báo cáo, không theo quy định (IUU) trên địa bàn tỉnh An Giang",
    "40060661622df09a2d616a6caa3d9267614caccf9b64e24b7f68a461ef526ce8",
    "number:146/2026/QĐ-UBND|issuer:QĐ-UBND|locality:an giang quy định trình tự",
    "number:146/2026/QĐ-UBND|issuer:QĐ-UBND|locality:an giang|authority:ubnd",
    "2026-11-27"
  ],
  [
    "https://luatvietnam.vn/thuc-pham/quyet-dinh-143-2026-qd-ubnd-an-giang-phan-cap-quan-ly-an-toan-thuc-pham-nong-lam-thuy-san-457652-d2.html",
    "143/2026/QĐ-UBND",
    "LuatVietnam - Văn bản mới - Tra cứu văn bản - Trang 2",
    "Quyết định 143/2026/QĐ-UBND An Giang phân cấp quản lý an toàn thực phẩm nông lâm thủy sản",
    "be471563f068a09267a28a8b3d30de1be3266a5f5b7e192e3696d474cb860676",
    "number:143/2026/QĐ-UBND|issuer:QĐ-UBND|locality:unresolved-source:luatvietnam.vn",
    "number:143/2026/QĐ-UBND|issuer:QĐ-UBND|locality:an giang|authority:ubnd",
    "2026-11-23"
  ],
  [
    "https://luatvietnam.vn/linh-vuc-khac/quyet-dinh-143-2026-qd-ubnd-uy-ban-nhan-dan-tinh-an-giang-457652-d2.html",
    "143/2026/QĐ-UBND",
    "LuatVietnam - Văn bản mới",
    "Quyết định 143/2026/QĐ-UBND của Ủy ban nhân dân tỉnh An Giang phân cấp quản lý Nhà nước về an toàn thực phẩm nông, lâm, thủy sản thuộc phạm vi quản lý Nhà nước của Sở Nông nghiệp và Môi trường trên địa bàn tỉnh An Giang",
    "4c497e4eb53e670042f21ddf056df271652d62edd7178e7449068f908e11dec3",
    "number:143/2026/QĐ-UBND|issuer:QĐ-UBND|locality:an giang phân cấp quản lý nhà nước về an toàn thực phẩm nông",
    "number:143/2026/QĐ-UBND|issuer:QĐ-UBND|locality:an giang|authority:ubnd",
    "2026-11-23"
  ]
];

// Do not parse new IDs or generic locality names. Match precisely the visible
// row and its unarchived hidden partner, including both fingerprints and key.
function angiangLegacyComparisons_(visible, memory) {
  const known=new Map(ANGIANG_LEGACY_COMPARISONS_.map(a=>[a[0],a]));
  const byVisible=new Map(), byMemory=new Map();
  for(const row of visible){
    const link=String(row[5]||"");
    if(known.has(link)){if(!byVisible.has(link))byVisible.set(link,[]);byVisible.get(link).push(row);}
  }
  for(const row of memory){
    const link=String(row[0]||"");
    if(known.has(link)){if(!byMemory.has(link))byMemory.set(link,[]);byMemory.get(link).push(row);}
  }
  const matches=new Map();
  for(const a of known.values()){
    const [link,ref,agency,title,fp,oldKey,key,date]=a;
    const vs=byVisible.get(link)||[], ms=byMemory.get(link)||[];
    if(vs.length!==1||ms.length!==1)continue;
    const v=vs[0], r=ms[0];
    if(v[4]!==ref||v[2]!==agency||v[3]!==title||v[6]!==fp||
       r[1]!==ref||r[2]!==title.toLowerCase()||r[3]!==fp||r[6]!==oldKey||
       r[4]!==v[1]||String(r[7]||"")!=="")continue;
    matches.set(key,{ref,date});
  }
  return matches;
}

function angiangLegacyMatch_(matches, doc) {
  const match=matches.get(String(doc.identity||"").trim());
  return match && String(doc.doc_number||"").trim()===match.ref ? match : null;
}

// Exactly two independently observed HĐND navigation routes. Do not rely on
// the browser URL object (not guaranteed inside Apps Script V8).
function angiangNavigationKey_(value) {
  const m=String(value||"").match(/^(https:\/\/vpddbqh-hdnd\.angiang\.gov\.vn\/trang\/VanBan\/chitietvb\.aspx)\?([^#]+)$/);
  if(!m)return "";
  const q=new Map();
  try{
    for(const part of m[2].split("&")){
      const i=part.indexOf("=");if(i<1)return "";
      const k=decodeURIComponent(part.slice(0,i).replace(/\+/g," "));
      const v=decodeURIComponent(part.slice(i+1).replace(/\+/g," "));
      if(q.has(k))return "";q.set(k,v);
    }
  }catch(e){return "";}
  if(!["471","484"].includes(q.get("itemID"))||q.get("loaivb")!=="Văn bản Quy phạm pháp luật"||
      !(q.size===2||(q.size===3&&q.get("lname")==="QuanLyVanBan")))return "";
  return m[1]+"?itemID="+q.get("itemID")+"&loaivb=V%C4%83n+b%E1%BA%A3n+Quy+ph%E1%BA%A1m+ph%C3%A1p+lu%E1%BA%ADt";
}

function resultComparisonLink_(value) {
  const ag=angiangNavigationKey_(value);
  if(ag)return ag;
  const link=normalizeUrl_(value);
  const m=link.match(/^(https:\/\/dangcongsan\.vn\/van-ban-cua-dang\/[a-z0-9-]+\.html)\?(.+)$/);
  if(!m)return link;
  const menu="menuId=6825579653d58aefae04bfb5", category="categoryId=1902447";
  if(m[2]===menu)return m[1];
  if(m[2]===menu+"&"+category||m[2]===category+"&"+menu)return m[1]+"?"+category;
  return link;
}

function buildMissingRadarRows_(values, yearNow, discoveries = []) {
  const groups = {};
  // Reject observed truncated or concatenated education suffixes in both inputs.
  const invalidSeries = code => /^(?:TT-B|TT-BGD|TT-BGDĐT[0-9]+)$/.test(code);

  values.forEach(row => {
    const number = String(row[1] || "").trim().toUpperCase().replace(/\/ND-CP$/, "/NĐ-CP").replace(/\/TT-BGDDT$/, "/TT-BGDĐT");
    const type = String(row[4] || "").trim();
    const title = String(row[2] || "").toUpperCase();
    if (!number || number === "ĐANG CẬP NHẬT") return;
    if (number.indexOf("TT-BCA") !== -1 || number.indexOf("TT-BQP") !== -1) return;

    let match = number.match(/^(\d+)\/(\d{4})\/(NĐ-CP|TT-[A-ZĐƯƠĂÂÊÔ0-9-]+)$/);
    if (!match && (type === "Nghị định" || title.indexOf("NGHỊ ĐỊNH") !== -1)) {
      match = number.match(/^(\d+)\/(\d{4})$/);
      if (match) match[3] = "NĐ-CP";
    }
    if (!match || match[2] !== yearNow || /DỰ THẢO|LẤY Ý KIẾN/.test(title)) return;
    if (type !== (match[3] === "NĐ-CP" ? "Nghị định" : "Thông tư")) return;
    const symbol = match[3];
    if (invalidSeries(symbol)) return;
    const num = Number(match[1]);
    if (!groups[symbol]) groups[symbol] = new Set();
    groups[symbol].add(num);
  });

  const detected = {};
  discoveries.forEach(row => {
    const ref = String(row[3] || "").trim().toUpperCase().replace(/\/ND-CP$/, "/NĐ-CP").replace(/\/TT-BGDDT$/, "/TT-BGDĐT");
    const m = ref.match(/^(\d+)\/(\d{4})\/(NĐ-CP|TT-[A-ZĐƯƠĂÂÊÔ0-9-]+)$/);
    if (!m || m[2] !== yearNow || /DỰ THẢO|LẤY Ý KIẾN/i.test(String(row[2] || "")) || /TT-BCA|TT-BQP/.test(m[3])) return;
    if (invalidSeries(m[3])) return;
    if (!groups[m[3]]) groups[m[3]] = new Set();
    if (!detected[m[3]]) detected[m[3]] = new Set();
    detected[m[3]].add(Number(m[1]));
  });
  const output = [];
  Object.keys(groups).forEach(symbol => {
    const nums = Array.from(groups[symbol]).sort((a, b) => a - b);
    const leads = detected[symbol] || new Set();
    const maxNum = Math.max(0, ...nums, ...leads);
    if (!maxNum) return;
    const start = Math.max(1, maxNum - 19);
    const recent = nums.filter(n => n >= start);
    const actualStart = start;
    const missing = [];
    const pending = [];
    const full = n => n + "/" + yearNow + "/" + symbol;
    for (let n = actualStart; n <= maxNum; n++) {
      if (groups[symbol].has(n)) continue;
      if (leads.has(n)) pending.push(full(n));
      else missing.push(full(n));
    }
    const label = symbol === "NĐ-CP" ? "Nghị định Chính phủ (NĐ-CP)" : "Thông tư " + symbol.replace("TT-", "") + " (" + symbol + ")";
    output.push([label, maxNum, recent.map(full).join(", "), missing.length ? missing.join(", ") : "Không có khoảng trống chưa phát hiện",
      Utilities.formatDate(new Date(), CONFIG.TIMEZONE, "dd/MM/yyyy HH:mm"), pending.join(", "), nums.length ? nums[nums.length-1] : ""]);
  });

  return output;
}

function updateMissingDocumentRadar_(ss) {
  const memory = ss.getSheetByName(CONFIG.SHEET_MEMORY);
  if (!memory || memory.getLastRow() < 2) return;
  const values = memory.getRange(2, 1, memory.getLastRow() - 1, 7).getDisplayValues();
  const yearNow = Utilities.formatDate(new Date(), CONFIG.TIMEZONE, "yyyy");
  const review = ss.getSheetByName("Cần xác minh ngày");
  const discoveries = review && review.getLastRow() >= 2 ? review.getRange(2, 1, review.getLastRow()-1, 7).getDisplayValues() : [];
  const output = buildMissingRadarRows_(values, yearNow, discoveries);

  let warn = ss.getSheetByName(CONFIG.SHEET_RADAR);
  if (!warn) warn = ss.insertSheet(CONFIG.SHEET_RADAR);
  warn.clear();
  warn.getRange(1, 1, 1, 7).setValues([["Cơ quan ban hành", "Số lớn nhất đã phát hiện (" + yearNow + ")", "Đã đồng bộ (20 số gần nhất)", "Chưa phát hiện (20 số gần nhất)", "Cập nhật lúc", "Đã phát hiện – chờ xác minh", "Số lớn nhất đã đồng bộ"]])
    .setFontWeight("bold").setBackground("#405f90").setFontColor("#ffffff")
    .setHorizontalAlignment("center").setVerticalAlignment("middle").setWrap(true);
  warn.getRange(1, 4).setNote("Đây là số hiệu chưa xuất hiện trong bộ nhớ quét hiện tại, không phải kết luận văn bản không tồn tại. Có thể văn bản được ban hành trước khi hệ thống bắt đầu lưu dữ liệu hoặc nguồn chưa thu thập được. Hệ thống cần truy tìm và xác minh riêng.");
  if (output.length) {
    output.sort((a, b) => a[0].localeCompare(b[0]));
    warn.getRange(2, 3, output.length, 2).setNumberFormat("@");
    warn.getRange(2, 1, output.length, 7).setValues(output);
    warn.getRange(2, 1, output.length, 5).setVerticalAlignment("middle")
      .setBorder(true, true, true, true, true, true, "#c4c7d0", SpreadsheetApp.BorderStyle.SOLID);
    warn.getRange(2, 2, output.length, 1).setHorizontalAlignment("center").setFontWeight("bold").setFontColor("#1155cc");
    warn.getRange(2, 4, output.length, 1).setFontWeight("bold").setFontColor("#d93025");
    warn.getRange(2, 5, output.length, 1).setHorizontalAlignment("center");
  }
}

/**
 * Remove legacy Apps Script triggers left by previous deployments.
 * This is a one-time cleanup only; Apps Script never schedules or dispatches scans.
 */
function xoaTriggerDieuPhoiCu_() {
  const props = PropertiesService.getScriptProperties();
  if (props.getProperty("GITHUB_ONLY_TRIGGERS_CLEANED") === "1") return;
  const obsoleteHandlers = [
    "thanhTraTramTinTuc",
    "kiemTraThanhTraThuCong",
    "caiDatThanhTraDocLap",
    "quetNhanhTrungUongTuSheet",
    "caiDatHenGio15Phut"
  ];
  try {
    ScriptApp.getProjectTriggers().forEach(function(trigger) {
      if (obsoleteHandlers.indexOf(trigger.getHandlerFunction()) !== -1) {
        ScriptApp.deleteTrigger(trigger);
      }
    });
    props.setProperty("GITHUB_ONLY_TRIGGERS_CLEANED", "1");
  } catch (error) {
    Logger.log("Khong the tu dong xoa trigger cu; khong anh huong viec nhan ket qua: " + error);
  }
}

/** Legacy trigger: cleanup only; never dispatches or controls scans. */
function thanhTraTramTinTuc() {
  xoaTriggerDieuPhoiCu_();
  Logger.log("Lich quet do GitHub Actions quan ly.");
}

/** Legacy scanner trigger compatibility: cleanup only; never scans a source. */
function quetNhanhTrungUongTuSheet() {
  xoaTriggerDieuPhoiCu_();
  Logger.log("Bo quet Apps Script cu da bi vo hieu hoa; GitHub Actions quan ly viec quet.");
}

/**
 * Compatibility cleanup entry point. Safe to run manually if desired.
 * All scheduling and scan control now live in GitHub Actions.
 */
function tatBoQuetCu() {
  PropertiesService.getScriptProperties().deleteProperty("GITHUB_ONLY_TRIGGERS_CLEANED");
  xoaTriggerDieuPhoiCu_();
  Logger.log("Da xoa trigger cu. GitHub Actions la bo dieu phoi duy nhat.");
}


// Archive only complete old result batches. Review, source and memory tabs
// are never deleted. The authenticated GitHub workflow commits the exact
// snapshot first, verifies the remote commit, then requests application.
function previewResultArchive_(ss, data) {
  const days = Number(data.keep_days || 30);
  if (!Number.isInteger(days) || days < 30 || days > 3650) throw new Error("Thời hạn lưu phải từ 30 đến 3650 ngày.");
  const sheet = ss.getSheetByName(CONFIG.SHEET_RESULTS);
  const memory = ss.getSheetByName(CONFIG.SHEET_MEMORY);
  if (!sheet || !memory) throw new Error("Thiếu bảng văn bản hoặc bộ nhớ.");
  const end = sheet.getLastRow();
  const groups = [];
  if (end < 2) return {status:"archive_preview", keep_days:days, groups:groups};
  const width = Math.max(8, sheet.getLastColumn());
  const range = sheet.getRange(2,1,end-1,width);
  const values = range.getDisplayValues();
  const formulas = range.getFormulas();
  const merged = range.getMergedRanges();
  const groupsByStart = new Map();
  const unsafeRows = new Set();
  merged.forEach(r => {
    if (r.getColumn() === 1 && r.getNumColumns() === 1 && r.getRow() >= 2) {
      groupsByStart.set(r.getRow(),r.getNumRows());
    } else {
      for (let i=r.getRow();i<r.getRow()+r.getNumRows();i++) unsafeRows.add(i);
    }
  });
  const known = new Set();
  if (memory.getLastRow() >= 2) memory.getRange(2,1,memory.getLastRow()-1,1).getDisplayValues().forEach(r=>{if(r[0]) known.add(normalizeUrl_(r[0]));});
  const cutoff = Date.now()-days*86400000;
  let eligibleRows = 0;
  // Scan only full timestamp groups. Unlabelled legacy rows are retained.
  for (let i=0;i<values.length;) {
    const start=i+2;
    const count=groupsByStart.get(start)||1;
    const stamp=values[i][0];
    const date=parseReviewTimestamp_(stamp);
    let ok=Boolean(date && date < cutoff && i+count<=values.length);
    const rows=[];
    for (let j=i;j<Math.min(i+count,values.length);j++) {
      const r=values[j];
      const link=normalizeUrl_(r[5]||"");
      if (unsafeRows.has(j+2) || formulas[j].some(Boolean) || r.slice(8).some(Boolean) ||
          !r[1] || !r[3] || !r[5] || !r[6] || !known.has(link) ||
          !/^https?:\/\//i.test(link) || /[?&](?:token|access_token|key|secret|password|signature|sig|auth)=/i.test(link)) ok=false;
      try {
        // Apps Script does not consistently expose the browser URL API.
        const raw=String(r[5]||"").trim();
        const parts=raw.match(/^https?:\/\/([^/?#]+)([^#]*)/i);
        if (!parts || /[@\s]/.test(parts[1]) ||
            /^(?:localhost|127\.|10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.)/i.test(parts[1])) ok=false;
        const query=raw.split("?").slice(1).join("?").split("#")[0];
        if (query.split("&").some(p=>/token|secret|password|signature|credential|auth|api[_-]?key/i.test(decodeURIComponent(p.split("=")[0])))) ok=false;
      } catch (ignored) { ok=false; }
      rows.push([stamp,...r.slice(1,8)]);
    }
    if (ok && count<=500) {
      groups.push({start:start,count:count,rows:rows});
      eligibleRows+=count;
    }
    i+=count;
  }
  // Bound a maintenance run to 500 rows, starting with oldest complete groups.
  const selected=[];
  let total=0;
  for (const g of groups.reverse()) {
    if (total+g.count>500) continue;
    selected.push(g); total+=g.count;
  }
  return {status:"archive_preview",keep_days:days,groups:selected,eligible_rows:eligibleRows,selected_rows:total};
}

function applyResultArchive_(ss,data) {
  if (data.confirm !== "ARCHIVE_COMMITTED" || !/^[a-f0-9]{40}$/i.test(String(data.commit_sha||"")))
    throw new Error("Thiếu xác nhận lưu trữ GitHub.");
  const groups=Array.isArray(data.groups)?data.groups:[];
  if (!groups.length) return {status:"archive_applied",deleted:0};
  const fresh=previewResultArchive_(ss,data);
  if (JSON.stringify(fresh.groups)!==JSON.stringify(groups))
    throw new Error("Dữ liệu bảng đã thay đổi; dừng xóa và lập bản lưu mới.");
  const sheet=ss.getSheetByName(CONFIG.SHEET_RESULTS);
  const memory=ss.getSheetByName(CONFIG.SHEET_MEMORY);
  const archiveLinks=new Set(groups.flatMap(g=>g.rows.map(r=>normalizeUrl_(r[5]))));
  const memRows=memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues();
  const archiveHeader=String(memory.getRange(1,8).getDisplayValue()||"");
  if (archiveHeader && archiveHeader!=="Lưu trữ GitHub")
    throw new Error("Cột lưu trữ của bộ nhớ đang được sử dụng; dừng xóa.");
  if (memRows.some(r=>r[7]&&!/^archived:[a-f0-9]{40}$/i.test(String(r[7]))))
    throw new Error("Cột lưu trữ chứa dữ liệu không tương thích; dừng xóa.");
  const covered=new Set();
  const mark=[];
  memRows.forEach((r,i)=>{
    const link=normalizeUrl_(r[0]);
    if (archiveLinks.has(link)) { covered.add(link); mark.push(i+2); }
  });
  if (covered.size!==archiveLinks.size) throw new Error("Bộ nhớ chưa bao phủ đủ văn bản; không xóa.");
  // Preserve an explicit archival tombstone so an export retry cannot
  // resurrect a row intentionally removed from the visible results.
  const marker="archived:"+String(data.commit_sha);
  memory.getRange(1,8).setValue("Lưu trữ GitHub");
  mark.forEach(row=>memory.getRange(row,8).setValue(marker));
  SpreadsheetApp.flush();
  let deleted=0;
  groups.slice().sort((a,b)=>b.start-a.start).forEach(g=>{
    sheet.deleteRows(g.start,g.count);
    deleted+=g.count;
  });
  SpreadsheetApp.flush();
  return {status:"archive_applied",deleted:deleted,commit_sha:data.commit_sha};
}

const WORKER_INBOX = "Kho quét bổ sung";
const WORKER_JOBS = "Điều phối nguồn lỗi";
const MANUAL_CHOICES = ["Đã có văn bản – trùng","Chưa có file gốc","Đã tìm được file gốc","Không phải văn bản mới","Không đúng phạm vi","Sai số hiệu hoặc tiêu đề"];
function ensureManualReview_(sheet) {
  if(!sheet)return;
  const headers=["Kết quả kiểm tra thủ công","Link đối chiếu","Ghi chú kiểm duyệt","Phản hồi GitHub"];
  const range=sheet.getRange(1,8,1,4),old=range.getDisplayValues()[0];
  if(old.some((v,i)=>v&&v!==headers[i]))throw Error("Cột kiểm duyệt H:K đã được sử dụng");
  range.setValues([headers]).setFontWeight("bold").setBackground("#d9ead3").setWrap(true);
  const rule=SpreadsheetApp.newDataValidation().requireValueInList(MANUAL_CHOICES,true).setAllowInvalid(false).build();
  sheet.getRange(2,8,Math.max(1,sheet.getMaxRows()-1),1).setDataValidation(rule);
  sheet.setColumnWidth(8,200);sheet.setColumnWidth(9,260);sheet.setColumnWidth(10,230);sheet.setColumnWidth(11,240);
}
function workerExchange_(ss,data) {
  const jobs=ss.getSheetByName(WORKER_JOBS),inbox=ss.getSheetByName(WORKER_INBOX);
  const review=ss.getSheetByName("Cần xác minh ngày");
  if(review&&review.getRange(1,8).getDisplayValue()!=="Kết quả kiểm tra thủ công")ensureManualReview_(review);
  const safeText=v=>{const s=String(v||"").slice(0,500);return /^[=+@-]/.test(s)?"'"+s:s;};
  const validUrl=v=>/^https:\/\/[a-z0-9.-]+(?:[/?]|$)/i.test(v)&&!/[\s\\]/.test(v)&&!/[?&](?:token|secret|password|key|signature|sig|auth|session)=/i.test(v);
  if(Array.isArray(data.browser_sources)){
    const snapshot=JSON.stringify([...new Set(data.browser_sources.filter(browserBUrl_))].slice(0,100));
    if(snapshot.length<=7000)PropertiesService.getScriptProperties().setProperty("BROWSER_B_ASSIGNMENTS",snapshot);
  }
  const browser=browserBSources_(ss);
  saveRoutingSnapshot_(ss,data,browser);
  const excludeA=new Set((Array.isArray(data.a_excluded)?data.a_excluded:[]).concat(browser).filter(browserBUrl_));
  let added=0,acked=0,manual=[],jobResults=[];
  if(jobs){
    const rows=jobs.getLastRow()>1?jobs.getRange(2,1,jobs.getLastRow()-1,8).getDisplayValues():[];
    if(Array.isArray(data.browser_sources)||Array.isArray(data.a_excluded)) rows.forEach((r,i)=>{if(r[4]==="Chờ xử lý"&&excludeA.has(r[1])){jobs.getRange(i+2,5,1,4).setValues([["Đã chuyển bộ quét","Không giao trùng",0,new Date()]]);r[4]="Đã chuyển bộ quét";}});
    const known=new Set(rows.map(r=>r[0])),pending=new Set(rows.filter(r=>r[4]==="Chờ xử lý").map(r=>r[1]));
    jobResults=rows.filter(r=>r[4]==="Đã thử"||r[4]==="Từ chối").slice(-100).map(r=>({id:r[0],url:r[1],status:r[5],count:Number(r[6])||0,updated:r[7]}));
    const newRows=[];
    for(const job of (Array.isArray(data.jobs)?data.jobs:[]).slice(0,15)){
      const id=String(job.id||""),url=String(job.url||"");
      if(!/^[a-f0-9]{64}$/.test(id)||!validUrl(url)||excludeA.has(url)||known.has(id)||pending.has(url))continue;
      known.add(id);pending.add(url);
      newRows.push([id,url,safeText(job.error),new Date(),"Chờ xử lý","","",""]);
    }
    if(newRows.length){jobs.getRange(jobs.getLastRow()+1,1,newRows.length,8).setValues(newRows);added=newRows.length;}
  }
  let items=[];
  const browserInbox=ss.getSheetByName("Kho quét Chrome B");
  for(const activeInbox of [browserInbox,inbox]){
  if(activeInbox&&activeInbox.getLastRow()>1){
    const acks=new Set((Array.isArray(data.acks)?data.acks:[]).slice(0,200));
    const rejected=new Set((Array.isArray(data.rejected)?data.rejected:[]).slice(0,100));
    const rows=activeInbox.getRange(2,1,activeInbox.getLastRow()-1,8).getDisplayValues();
    const notes=activeInbox===browserInbox?activeInbox.getRange(2,6,rows.length,1).getNotes():[];
    const ordered=rows.map((r,i)=>({r,i}));
    if(activeInbox===browserInbox){
      // Display newest first, but process oldest pending records first.
      const times=activeInbox.getRange(2,1,rows.length,1).getValues();
      ordered.sort((a,b)=>{
        const stamp=i=>times[i][0] instanceof Date?times[i][0].getTime():0;
        return stamp(a.i)-stamp(b.i)||a.i-b.i;
      });
    }
    ordered.forEach(({r,i})=>{
      if(r[6]!=="Chờ GitHub xác minh")return;
      if(acks.has(r[7])){activeInbox.getRange(i+2,7).setValue("GitHub đã tiếp nhận");acked++;return;}
      if(rejected.has(r[7])){activeInbox.getRange(i+2,7).setValue("Cần kiểm tra: đầu vào chưa đạt điều kiện");return;}
      const quota=activeInbox===browserInbox?50:100;
      if(items.length<quota){
        let meta={};
        if(activeInbox===browserInbox&&notes[i]&&notes[i][0]){
          try{const n=JSON.parse(notes[i][0]);if(browserBDeepFile_(r[2],{...n,link:r[5]}))meta={deep_file:true,article_url:n.article_url,conflict:n.conflict===true};}catch(e){}
        }
        items.push({id:r[7],source:r[2],title:r[3],doc_number:r[4],link:r[5],...(activeInbox===browserInbox?{worker:"Browser B",...meta}:{})});
      }
    });
  }
  }
  const submitted=manualSubmissionExchange_(ss,data);
  items.push(...submitted);
  if(review&&review.getLastRow()>1){
    const responses=new Map((Array.isArray(data.manual_responses)?data.manual_responses:[]).slice(0,100).map(r=>[normalizeUrl_(r.link),r]));
    const count=review.getLastRow()-1;
    const rows=review.getRange(2,1,count,11).getDisplayValues();
    // Read notes once, not one network call per reviewed row.
    const feedbackNotes=review.getRange(2,11,count,1).getNotes();
    rows.forEach((r,i)=>{
      if(!r[7])return;
      const response=responses.get(normalizeUrl_(r[4]));
      const signature=JSON.stringify([r[7],r[8],r[9]]);
      if(response&&response.choice===r[7]&&response.target===r[8]&&response.note===r[9]){
        if(r[10]!==safeText(response.message)||feedbackNotes[i][0]!==signature)
          review.getRange(i+2,11).setValue(safeText(response.message)).setNote(signature);
      }
      else if(manual.length<100&&(!r[10]||feedbackNotes[i][0]!==signature))manual.push({link:r[4],choice:r[7],target:r[8],note:r[9],current:r[10]});
    });
  }
  const workerLog=ss.getSheetByName("Nhật ký quét bổ sung");
  let workerState="missing_tables",lastRun="";
  if(jobs&&inbox&&workerLog){
    workerState="not_started";
    if(workerLog.getLastRow()>1){
      const value=workerLog.getRange(workerLog.getLastRow(),1).getValue();
      const stamp=value instanceof Date?value.getTime():NaN;
      if(Number.isFinite(stamp)){
        lastRun=new Date(stamp).toISOString();
        workerState=Date.now()-stamp<=30*60000?"recent":"stale";
      }else workerState="invalid_timestamp";
    }
  }
  const browserLog=ss.getSheetByName("Nhật ký Chrome B");
  let browserState=browserLog?"not_started":"missing_tables",browserLastRun="";
  if(browserLog&&browserLog.getLastRow()>1){
    const value=browserLog.getRange(browserLog.getLastRow(),1).getValue();
    const stamp=value instanceof Date?value.getTime():NaN;
    if(Number.isFinite(stamp)){
      browserLastRun=new Date(stamp).toISOString();
      browserState=Date.now()-stamp<=30*60000?"recent":"stale";
    }else browserState="invalid_timestamp";
  }
  return {status:"worker_exchange",items,manual,added,acked,job_results:jobResults,available:Boolean(jobs&&inbox&&workerLog),worker_state:workerState,worker_last_run:lastRun,browser_state:browserState,browser_last_run:browserLastRun};
}

/** Browser B uses a separate, newest-first staging sheet and a scoped token.
 * Notifications return only opaque result IDs. No memory or credential access. */
const BROWSER_B_INBOX = "Kho quét Chrome B";
const BROWSER_B_LOG = "Nhật ký Chrome B";
function browserBUrl_(v) {
  if(typeof v!=="string" || v.length>2000 || /[\s\\#]/.test(v))return false;
  const m=v.match(/^https:\/\/([a-z0-9.-]+)(?:[/?]|$)/i);
  if(!m || !/(?:^|\.)(?:gov\.vn|chinhphu\.vn|thuvienphapluat\.vn|luatvietnam\.vn|vbpl\.vn|edu\.vn|nhandan\.vn|giaoducthoidai\.vn)$/i.test(m[1]))return false;
  try{return !(v.split("?")[1]||"").split("&").some(p=>/token|secret|password|signature|credential|auth|session|api[_-]?key|^key$|^sig$/i.test(decodeURIComponent(p.split("=")[0])));}catch(e){return false;}
}
function browserBSameHost_(a,b){
  const h=v=>v.match(/^https:\/\/([^/?]+)/i)[1].toLowerCase();
  const x=h(a),y=h(b);return x===y||x.endsWith("."+y)||y.endsWith("."+x);
}
function browserBDeepFile_(source,it){
  if(!it||it.deep_file!==true||!browserBUrl_(source)||!browserBUrl_(it.article_url)||!browserBSameHost_(source,it.article_url))return false;
  const v=it.link;
  if(typeof v!=="string"||v.length>2000||/[\s\\#]/.test(v))return false;
  const m=v.match(/^https:\/\/([a-z0-9.-]+)(\/[^?#]*\.(?:pdf|docx?|zip|rar))(?:\?[^#]*)?$/i);
  if(!m)return false;
  try{if((v.split("?")[1]||"").split("&").some(p=>/token|secret|password|signature|credential|auth|session|api[_-]?key|^key$|^sig$/i.test(decodeURIComponent(p.split("=")[0]))))return false;}catch(e){return false;}
  const articleHost=it.article_url.match(/^https:\/\/([^/?]+)/i)[1].toLowerCase();
  const h=m[1].toLowerCase(),base=articleHost.replace(/^www\./,"");
  return h===articleHost||(base==="nhandan.vn"&&h==="cdn.nhandan.vn")||(base==="giaoducthoidai.vn"&&h==="cdn.giaoducthoidai.vn")||(base==="ninhbinh.gov.vn"&&h==="storage-vnportal.vnpt.vn");
}
function browserBTable_(ss,name,head){
  let sh=ss.getSheetByName(name);if(!sh)sh=ss.insertSheet(name);
  if(!sh.getLastRow()){sh.getRange(1,1,1,head.length).setValues([head]).setFontWeight("bold");sh.setFrozenRows(1);}
  if(JSON.stringify(sh.getRange(1,1,1,head.length).getDisplayValues()[0])!==JSON.stringify(head))throw Error("Sai cấu trúc "+name);
  return sh;
}
function browserBSources_(ss){
  const raw=PropertiesService.getScriptProperties().getProperty("BROWSER_B_ASSIGNMENTS")||"[]";
  return JSON.parse(raw).filter(browserBUrl_).slice(0,100);
}
function browserBNotificationSnapshot_(ss) {
  const sheet=ss.getSheetByName(CONFIG.SHEET_RESULTS);
  if(!sheet)return {status:"error",message:"Chưa có bảng Văn Bản Mới."};
  const count=Math.min(100,Math.max(0,sheet.getLastRow()-1));
  const rows=count?sheet.getRange(2,6,count,2).getDisplayValues():[];
  const ids=rows.filter(row=>row[0]).map(row=>{
    const fingerprint=String(row[1]||"").trim();
    if(/^[a-f0-9]{64}$/i.test(fingerprint))return fingerprint.toLowerCase();
    return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,normalizeUrl_(row[0]))
      .map(byte=>(byte&255).toString(16).padStart(2,"0")).join("");
  });
  return {status:"browser_b",notification_ids:[...new Set(ids)]};
}
function browserBExchange_(ss,data){
  const props=PropertiesService.getScriptProperties();
  const now=Date.now(),last=Number(props.getProperty("BROWSER_B_LAST_REQUEST")||0);
  if(now-last<2000)return {status:"error",retryable:true,message:"Giới hạn tần suất Worker B"};
  props.setProperty("BROWSER_B_LAST_REQUEST",String(now));
  if(data.mode==="notifications")return browserBNotificationSnapshot_(ss);
  const sources=browserBSources_(ss);
  const inbox=browserBTable_(ss,BROWSER_B_INBOX,["Thời điểm phát hiện","Bộ quét","Nguồn","Tiêu đề","Số hiệu","Liên kết","Trạng thái","Mã nhận diện"]);
  const log=browserBTable_(ss,BROWSER_B_LOG,["Thời điểm","Nguồn","Trạng thái","Số mục nhận diện","Số mục mới","Ghi chú"]);
  if(data.mode==="sources")return {status:"browser_b",sources,deep_protocol:1};
  if(data.mode!=="submit" || !sources.includes(data.source))return {status:"error",message:"Nguồn không thuộc nhiệm vụ hiện tại"};
  if(!/^[a-f0-9-]{36}$/.test(String(data.batch||"")))return {status:"error",message:"Mã lô không hợp lệ"};
  const recent=log.getLastRow()>1?log.getRange(Math.max(2,log.getLastRow()-499),6,Math.min(500,log.getLastRow()-1),1).getDisplayValues().flat():[];
  if(recent.includes(data.batch))return {status:"browser_b",batch:data.batch,duplicate:true,deep_protocol:1};
  const known=new Set(inbox.getLastRow()>1?inbox.getRange(2,8,inbox.getLastRow()-1,1).getDisplayValues().flat():[]);
  const safe=s=>/^[=+@-]/.test(s)?"'"+s:s;
  let rows=[],notes=[];
  for(const it of (Array.isArray(data.items)?data.items:[]).slice(0,60)){
    const deep=browserBDeepFile_(data.source,it);
    if(!it||(it.deep_file===true?!deep:!browserBUrl_(it.link)||!browserBSameHost_(data.source,it.link)))continue;
    const title=String(it.title||"").trim().slice(0,500);
    const number=deep&&it.conflict?"":String(it.number||"").trim().slice(0,80);
    if(title.length<12||/[\r\n]/.test(number))continue;
    const id="B-"+Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,it.link+"|"+number,Utilities.Charset.UTF_8).map(b=>("0"+((b+256)%256).toString(16)).slice(-2)).join("");
    if(known.has(id))continue;known.add(id);
    rows.push([new Date(),"Browser B",data.source,safe(title),safe(number),it.link,"Chờ GitHub xác minh",id]);
    notes.push([deep?JSON.stringify({deep_file:true,article_url:it.article_url,conflict:it.conflict===true}):""]);
  }
  if(rows.length){
    // New rows belong below the header. Preserve existing IDs and statuses.
    inbox.insertRowsAfter(1,rows.length);
    inbox.getRange(2,1,rows.length,8).setValues(rows);
    inbox.getRange(2,6,rows.length,1).setNotes(notes);
    inbox.getRange(2,1,rows.length,1).setNumberFormat("dd/MM/yyyy HH:mm:ss");
    inbox.getRange(2,1,inbox.getLastRow()-1,8).sort({column:1,ascending:false});
  }
  const status=(data.deep_scan===true?"deep_":"")+(["detected","no_candidates","access_restricted","navigation_error","timeout"].includes(data.scan_status)?data.scan_status:"unknown");
  log.appendRow([new Date(),data.source,status,Array.isArray(data.items)?Math.min(60,data.items.length):0,rows.length,data.batch]);
  SpreadsheetApp.flush();
  return {status:"browser_b",batch:data.batch,accepted:rows.length,deep_protocol:1};
}


/** Read-only source observations. No credentials or document content are returned. */
function workerCoverage_(ss){
  const now=Date.now(), assigned=new Set(browserBSources_(ss));
  function latest(name,worker){
    const sh=ss.getSheetByName(name);
    if(!sh||sh.getLastRow()<2)return [];
    const n=Math.min(600,sh.getLastRow()-1), width=worker==="A"?7:6;
    const rows=sh.getRange(sh.getLastRow()-n+1,1,n,width).getValues(),seen=new Set(),out=[];
    for(let i=rows.length-1;i>=0;i--){
      const r=rows[i],url=String(r[1]||"");
      if(!browserBUrl_(url)||seen.has(url))continue;
      seen.add(url);
      const stamp=r[0] instanceof Date?r[0].getTime():NaN;
      if(!Number.isFinite(stamp)||stamp>now||now-stamp>120*60000)continue;
      const ok=worker==="A"?r[2]==="Có mục nhận diện"&&Number(r[3])===200&&Number(r[4])>0&&/^routing=v3;/.test(String(r[6]||"")):r[2]==="detected"&&Number(r[3])>0&&assigned.has(url);
      out.push({url,worker,ok,observed_at:new Date(stamp).toISOString()});
    }
    return out;
  }
  return {status:"worker_coverage",version:1,observations:latest("Nhật ký quét bổ sung","A").concat(latest("Nhật ký Chrome B","B"))};
}


// Fast, bounded review-only delivery. Never touches official results or memory.
function reviewSafeText_(v){
  const s=String(v||"").slice(0,1000);
  return /^[=+@-]/.test(s)?"'"+s:s;
}
function formatNewReviewRows_(sheet,count){
  sheet.setFrozenRows(1);
  sheet.getRange(2,1,count,7).setFontFamily("Times New Roman").setFontSize(11).setWrap(true).setVerticalAlignment("middle");
  sheet.getRange(2,1,count,1).setBackground("#d9ead3");
  sheet.getRange(2,5,count,1).setFontColor("#1155cc");
}
function earlyReview_(ss,data){
  const docs=data.review_docs;
  if(!Array.isArray(docs)||docs.length<1||docs.length>20)throw Error("Lô cảnh báo phải có 1–20 hồ sơ.");
  const unique=new Set();
  for(const d of docs){
    if(!d||!browserBUrl_(d.link)||!String(d.title||"").trim())throw Error("Hồ sơ cảnh báo không hợp lệ.");
    const key=normalizeUrl_(d.link);
    if(unique.has(key))throw Error("Lô cảnh báo trùng URL.");
    unique.add(key);
  }
  const now=Utilities.formatDate(new Date(),CONFIG.TIMEZONE,"dd/MM/yyyy HH:mm:ss");
  const added=saveReviewDocs_(ss,docs,now,true);
  SpreadsheetApp.flush();
  const sheet=ss.getSheetByName("Cần xác minh ngày");
  const present=new Set(sheet.getLastRow()>1?sheet.getRange(2,5,sheet.getLastRow()-1,1).getDisplayValues().map(r=>normalizeUrl_(r[0])):[]);
  if([...unique].some(u=>!present.has(u)))throw Error("Chưa xác nhận đủ hồ sơ cảnh báo trên Sheets.");
  return {status:"early_review_saved",added,received:docs.length,links:docs.map(d=>d.link)};
}
// A single current routing snapshot is shared through the same spreadsheet.
// A stale or absent snapshot cannot cause automatic escalation of blocked URLs.
function saveRoutingSnapshot_(ss,data,browser){
  if(!Array.isArray(data.a_fixed)||!Array.isArray(data.a_excluded)||!Array.isArray(data.browser_sources))return;
  const name="Phân công bộ quét";
  const sh=ss.getSheetByName(name)||ss.insertSheet(name);
  const fixed=[...new Set(data.a_fixed.filter(browserBUrl_))].filter(u=>!browser.includes(u)).slice(0,100);
  const denied=[...new Set(data.a_excluded.filter(browserBUrl_))].filter(u=>!fixed.includes(u)&&!browser.includes(u)).slice(0,500);
  const now=new Date();
  const rows=[...fixed.map(u=>[u,"A",now]),...browser.map(u=>[u,"B",now]),...denied.map(u=>[u,"HOLD",now])];
  if(!rows.length)return;
  const header=["URL","Bộ phụ trách","Cập nhật"];
  if(sh.getLastRow()&&JSON.stringify(sh.getRange(1,1,1,3).getDisplayValues()[0])!==JSON.stringify(header))throw Error("Sai cấu trúc bảng phân công.");
  sh.getRange(1,1,1,3).setValues([header]);
  sh.getRange(2,1,rows.length,3).setValues(rows);
  if(sh.getLastRow()>rows.length+1)sh.getRange(rows.length+2,1,sh.getLastRow()-rows.length-1,3).clearContent();
  sh.setFrozenRows(1);
}


// Operator-supplied public links are leads only. Never fetch from Apps Script.
function manualSubmissionExchange_(ss,data){
  const name="Hồ sơ gửi kiểm tra";
  const head=["Liên kết công khai","Tên văn bản","Số hiệu (nếu có)","Trạng thái","Mã hồ sơ"];
  let sh=ss.getSheetByName(name);
  if(!sh){sh=ss.insertSheet(name);sh.getRange(1,1,1,head.length).setValues([head]).setFontWeight("bold");sh.setFrozenRows(1);return [];}
  if(JSON.stringify(sh.getRange(1,1,1,5).getDisplayValues()[0])!==JSON.stringify(head))return [];
  if(sh.getLastRow()<2)return [];
  const ack=new Set(Array.isArray(data.acks)?data.acks:[]),reject=new Set(Array.isArray(data.rejected)?data.rejected:[]);
  const rows=sh.getRange(2,1,sh.getLastRow()-1,5).getDisplayValues(),out=[];
  for(let i=0;i<rows.length;i++){
    const [url,title,number,status,oldId]=rows[i];
    if(!url||!title||!browserBUrl_(url))continue;
    const id="M-"+Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,url+"|"+title+"|"+number,Utilities.Charset.UTF_8).map(b=>("0"+((b+256)%256).toString(16)).slice(-2)).join("");
    if(ack.has(id)){sh.getRange(i+2,4,1,2).setValues([["GitHub đã tiếp nhận",id]]);continue;}
    if(reject.has(id)){sh.getRange(i+2,4,1,2).setValues([["Cần kiểm tra lại liên kết hoặc tiêu đề",id]]);continue;}
    if(oldId===id&&["GitHub đã tiếp nhận","Cần kiểm tra lại liên kết hoặc tiêu đề"].includes(status))continue;
    if(out.length<10)out.push({id,link:url,title:String(title).slice(0,500),doc_number:String(number).slice(0,80),worker:"Manual"});
  }
  return out;
}
function operationsSummary_(ss,data){
  const values=data.metrics||{};
  const rows=[["Chỉ số","Giá trị"],["Lần báo cáo",Utilities.formatDate(new Date(),CONFIG.TIMEZONE,"dd/MM/yyyy HH:mm:ss")]];
  const labels={scanned:"Nguồn GitHub đã quét",failed:"Nguồn lỗi",deferred:"Nguồn nhường lượt cho A/B",early:"Hồ sơ cảnh báo sớm",saved:"Số thêm mới theo phản hồi",review:"Hồ sơ xác minh mới",pdf_pending:"PDF còn xử lý",pdf_ready:"PDF sẵn sàng ghi",pdf_conflicts:"PDF xung đột",pdf_delivered:"PDF ghi thành công",export_pending:"Gói dữ liệu chưa xác nhận"};
  for(const k of Object.keys(labels)){
    const v=values[k];rows.push([labels[k],typeof v==="number"&&Number.isFinite(v)&&v>=0?v:"Chưa có số liệu"]);
  }
  // Always replace these report cells, including when an older scanner omits
  // the new receipt counters. A missing metric is not zero evidence.
  const receiptLabels={acknowledged_docs:"Hồ sơ gửi đã xác nhận",visible_docs:"Hồ sơ đối soát hiện diện đúng link",alias_visible_docs:"Hồ sơ hiện diện theo định danh tương đương",archived_docs:"Hồ sơ đã lưu trữ",unaudited_docs:"Hồ sơ chưa có đối soát hiện diện",visible_without_added_min:"Hiện diện không quy được cho số thêm mới (ít nhất)"};
  for(const k of Object.keys(receiptLabels)){
    const v=values[k];rows.push([receiptLabels[k],typeof v==="number"&&Number.isFinite(v)&&v>=0?v:"Chưa có số liệu"]);
  }
  const name="Tổng quan điều hành";
  const sh=ss.getSheetByName(name)||ss.insertSheet(name);
  if(sh.getLastRow()&&JSON.stringify(sh.getRange(1,1,1,2).getDisplayValues()[0])!==JSON.stringify(rows[0]))throw Error("Sai cấu trúc tổng quan");
  sh.getRange(1,1,rows.length,2).setValues(rows);
  sh.getRange(1,1,1,2).setFontWeight("bold").setBackground("#d9ead3");
  sh.setFrozenRows(1);
  SpreadsheetApp.flush();
  return {status:"operations_summary_saved",rows:rows.length-1};
}

// Readback reconciliation: exact URL first; issuer-aware identity only if
// supported by an actual visible row. Archive markers never trigger restoration.
function deliveryAudit_(ss,data){
  const requested=Array.isArray(data.documents)?data.documents:[];
  if(requested.length>200)throw Error("Lô đối soát tối đa 200 hồ sơ.");
  const sh=ss.getSheetByName(CONFIG.SHEET_RESULTS);
  if(!sh)throw Error("Không tìm thấy bảng kết quả.");
  const rows=sh.getLastRow()>1?sh.getRange(2,1,sh.getLastRow()-1,8).getDisplayValues():[];
  const links=new Set(), comparisonLinks=new Set(), identities=new Set();
  for(const row of rows){
    const link=normalizeUrl_(row[5]);
    if(!link)continue;
    links.add(link);
    comparisonLinks.add(resultComparisonLink_(link));
    identities.add(legacyDocumentIdentity_(row[4],row[3],row[2],link));
  }
  const archived=new Set(), aliases=new Map();
  const memory=ss.getSheetByName(CONFIG.SHEET_MEMORY);
  let records=[];
  if(memory&&memory.getLastRow()>1){
    records=memory.getRange(2,1,memory.getLastRow()-1,8).getDisplayValues();
    for(const row of records){
      const link=normalizeUrl_(row[0]);
      const key=String(row[6]||"").trim();
      if(/^archived:[a-f0-9]{40}$/i.test(String(row[7]||""))){archived.add(resultComparisonLink_(link));if(key)archived.add(key);}
      if(key&&comparisonLinks.has(resultComparisonLink_(link)))aliases.set(key,link);
    }
  }
  const auditedLegacy=angiangLegacyComparisons_(rows,records);
  // Navigation equality alone is not a delivery receipt. Require a matching
  // visible + unarchived hidden pair for these two newly introduced aliases.
  const agMemByRaw=new Map();
  for(const r of records){
    if(!angiangNavigationKey_(r[0]))continue;
    if(!agMemByRaw.has(r[0]))agMemByRaw.set(r[0],[]);
    agMemByRaw.get(r[0]).push(r);
  }
  const agNavPairs=new Map();
  for(const v of rows){
    const nav=angiangNavigationKey_(v[5]);if(!nav)continue;
    const ms=agMemByRaw.get(v[5])||[];
    if(ms.length!==1)continue;
    const r=ms[0];
    const ownRef=nav.includes("itemID=471&")?"81/2026/NQ-HĐND":"91/2026/NQ-HĐND";
    if(v[4]===ownRef&&v[1]==="Nghị quyết"&&v[6]&&r[1]===v[4]&&r[2]===String(v[3]||"").toLowerCase()&&
       r[3]===v[6]&&r[4]===v[1]&&r[6]&&!r[7])agNavPairs.set(nav,ownRef);
  }
  const knownCanonical=new Map(ANGIANG_LEGACY_COMPARISONS_.map(a=>[a[6],{ref:a[1],date:a[7]}]));
  const results=requested.map(d=>{
    const link=normalizeUrl_(d.link||""), key=String(d.identity||"");
    if(!link||!key)throw Error("Thiếu định danh đối soát.");
    const legacy=legacyDocumentIdentity_(d.doc_number,d.title,d.agency,link);
    const comparisonLink=resultComparisonLink_(link);
    const audited=angiangLegacyMatch_(auditedLegacy,d);
    const claimedDate=String(d.document_date||d.issue_date||"");
    const exactAudited=audited&&(!claimedDate||claimedDate===audited.date);
    // A conflicting issued date or own reference cannot earn a scoped alias
    // acknowledgement, even through another canonical-key or URL fallback.
    const expected=knownCanonical.get(key);
    const metadataMatch=!expected||(expected.ref===String(d.doc_number||"").trim()&&
      (!claimedDate||claimedDate===expected.date));
    const aliasIdentity=metadataMatch&&(aliases.has(key)||exactAudited||
      (!expected&&identities.has(legacy)));
    const nav=angiangNavigationKey_(link);
    const navDate=nav.includes("itemID=471&")?"2026-10-30":"2026-12-08";
    const navMatch=nav&&agNavPairs.get(nav)===String(d.doc_number||"")&&
      (!claimedDate||claimedDate===navDate);
    // Exact link visibility is not a certification of its stored issue date.
    const status=links.has(link)?"visible":
      comparisonLinks.has(comparisonLink)?(metadataMatch&&(!nav||navMatch)?"alias_visible":"missing"):
      archived.has(comparisonLink)||archived.has(key)?"archived":
      aliasIdentity?"alias_visible":"missing";
    return {link,identity:key,status};
  });
  return {status:"delivery_audit",results};
}


function pdfBacklogSnapshot_(ss,data) {
  const headers=["Số hiệu","Trạng thái","Trích yếu (theo hồ sơ)","Cơ quan (đã xác minh)","Ngày ban hành (theo PDF)","Lý do tồn / mã lỗi","Lần xác minh","Lần gửi","Cập nhật (UTC)","Thử lại sau (UTC)","Link nguồn","PDF đã xác minh","Số link ứng viên","Tạo hồ sơ (UTC)"];
  const rows=data.rows;
  if(!Array.isArray(rows)||rows.length>3000||rows.some(r=>!Array.isArray(r)||r.length!==headers.length))throw Error("Sai cấu trúc hồ sơ PDF");
  const sh=ss.getSheetByName("Hồ sơ PDF tồn đọng");
  if(!sh || sh.getSheetId()!==219612101 || JSON.stringify(sh.getRange(1,1,1,headers.length).getDisplayValues()[0])!==JSON.stringify(headers))throw Error("Tab PDF không đúng cấu trúc đã xác nhận");
  const previous=sh.getLastRow();
  if(sh.getMaxRows()<rows.length+1)sh.insertRowsAfter(sh.getMaxRows(),rows.length+1-sh.getMaxRows());
  const clean=rows.map(r=>r.map(v=>typeof v==="number"&&Number.isFinite(v)?v:(/^[=+@-]/.test(String(v??""))?"'":"")+String(v??"").slice(0,4000)));
  if(clean.length)sh.getRange(2,1,clean.length,headers.length).setValues(clean);
  if(previous>clean.length+1)sh.getRange(clean.length+2,1,previous-clean.length-1,headers.length).clearContent();
  sh.getRange("A1").setNote("Cập nhật tự động từ GitHub: "+Utilities.formatDate(new Date(),CONFIG.TIMEZONE,"dd/MM/yyyy HH:mm:ss"));
  const oldFilter=sh.getFilter();if(oldFilter)oldFilter.remove();
  sh.getRange(1,1,Math.max(2,clean.length+1),headers.length).createFilter();
  SpreadsheetApp.flush();
  return {status:"pdf_backlog_saved",rows:rows.length};
}
