/**
 * Independent, read-only health monitor for Trạm Tin Tức.
 * Paste this file into the existing Apps Script project, then run
 * installTramHealthMonitor once and approve the requested Google permissions.
 * No ChatGPT/OpenAI calls; no scanner dispatch, no spreadsheet writes.
 */
const TRAM_HEALTH = {
  id: "1hP8ODp5Y3QbRvN8Gt5M4OuvbWH7nkP3pOPk8TdJtfMI",
  stateKey: "TRAM_HEALTH_MONITOR_STATE_V1",
  recipientKey: "TRAM_HEALTH_MONITOR_RECIPIENT",
  reportMinutes: 60,
  quietMinutes: 90,
  repeatHours: 6
};

function tramHealthActiveMinutes_(from, to) {
  function total(value) {
    const local = value / 60000 + 420;
    const day = Math.floor(local / 1440);
    return day * 1080 + Math.max(0, Math.min(1080, local - day * 1440 - 360));
  }
  return Math.max(0, total(to) - total(from));
}

function tramHealthParseDate_(value) {
  if (value instanceof Date) return value.getTime();
  const m = String(value || "").trim().match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})\s+(\d{1,2}):(\d{2}):(\d{2})$/);
  if (!m) return NaN;
  const d = +m[1], mo = +m[2], y = +m[3], h = +m[4], min = +m[5], sec = +m[6];
  if (mo<1 || mo>12 || d<1 || d>31 || h>23 || min>59 || sec>59) return NaN;
  const local = Date.UTC(y,mo-1,d,h,min,sec);
  const date = new Date(local);
  if (date.getUTCMonth() !== mo-1 || date.getUTCDate() !== d) return NaN;
  return local - 7*3600000;
}

function tramHealthAssess_(reportTime, latestDoc, metrics, now) {
  const alerts = [];
  const future = v => Number.isFinite(v) && v > now + 5*60000;
  const reportAge = Number.isFinite(reportTime) && !future(reportTime) ? tramHealthActiveMinutes_(reportTime,now) : null;
  const docAge = Number.isFinite(latestDoc) && !future(latestDoc) ? tramHealthActiveMinutes_(latestDoc,now) : null;
  if (reportAge === null || reportAge > TRAM_HEALTH.reportMinutes) alerts.push({code:"REPORT_STALE",text:"Báo cáo điều hành thiếu, sai thời gian hoặc quá 60 phút trong giờ quét."});
  if (docAge === null) alerts.push({code:"DOC_TIME_UNKNOWN",text:"Không xác định được thời gian văn bản mới nhất; cần kiểm tra cột thời gian."});
  else if (docAge >= TRAM_HEALTH.quietMinutes) alerts.push({code:"DOC_QUIET",text:"Không có dòng văn bản mới trong "+Math.floor(docAge)+" phút hoạt động; cần đối chiếu, chưa phải bằng chứng lỗi."});
  if (Number(metrics["Gói dữ liệu chưa xác nhận"]) > 0) alerts.push({code:"PENDING_EXPORT",text:"Còn gói dữ liệu chưa xác nhận: "+metrics["Gói dữ liệu chưa xác nhận"]+"."});
  if (Number(metrics["Nguồn lỗi"]) > 0) alerts.push({code:"SOURCE_ERRORS",text:"Báo cáo ghi nhận "+metrics["Nguồn lỗi"]+" nguồn lỗi."});
  if (metrics["Gói dữ liệu chưa xác nhận"] === undefined || metrics["Nguồn lỗi"] === undefined) alerts.push({code:"METRICS_UNKNOWN",text:"Báo cáo thiếu chỉ số xác nhận hoặc nguồn lỗi."});
  return {alerts,reportAge,docAge};
}

function tramHealthRead_(ss, now) {
  const docs = ss.getSheetByName("Văn bản mới") || ss.getSheetByName("Văn Bản Mới");
  const ops = ss.getSheetByName("Tổng quan điều hành");
  if (!docs || !ops) throw new Error("Thiếu tab Văn bản mới hoặc Tổng quan điều hành.");
  const metrics = {};
  for (const row of ops.getRange(1,1,Math.max(1,Math.min(ops.getLastRow(),50)),2).getDisplayValues()) {
    if (row[0]) metrics[row[0]] = row[1];
  }
  // Read the real result timestamp column, regardless of sort order or blank group cells.
  let latest = NaN;
  if (docs.getLastRow() > 1) {
    const values = docs.getRange(2,1,docs.getLastRow()-1,1).getDisplayValues();
    for (const row of values) {
      const v = tramHealthParseDate_(row[0]);
      if (Number.isFinite(v) && (!Number.isFinite(latest) || v > latest)) latest = v;
    }
  }
  const report = tramHealthParseDate_(metrics["Lần báo cáo"]);
  return {...tramHealthAssess_(report,latest,metrics,now),report,latest};
}

function installTramHealthMonitor() {
  const recipient = Session.getEffectiveUser().getEmail();
  if (!recipient || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(recipient)) throw new Error("Không xác định được email tài khoản đang cài đặt.");
  const ss = SpreadsheetApp.openById(TRAM_HEALTH.id);
  tramHealthRead_(ss,Date.now()); // Verify read access before creating triggers.
  if (MailApp.getRemainingDailyQuota() < 1) throw new Error("Hết hạn mức gửi mail Google trong ngày.");
  const props = PropertiesService.getScriptProperties();
  props.setProperty(TRAM_HEALTH.recipientKey,recipient);
  const existing = ScriptApp.getProjectTriggers().filter(t=>t.getHandlerFunction()==="monitorTramHealth");
  if (!existing.length) ScriptApp.newTrigger("monitorTramHealth").timeBased().everyMinutes(15).create();
  for (const extra of existing.slice(1)) ScriptApp.deleteTrigger(extra);
  Logger.log("Đã thiết lập kiểm tra 15 phút/lần; email nhận: "+recipient);
  monitorTramHealth();
}

function monitorTramHealth() {
  const now = Date.now();
  const hour = new Date(now+7*3600000).getUTCHours();
  if (hour < 6) return;
  const lock = LockService.getUserLock();
  if (!lock.tryLock(1000)) return;
  try {
    const props = PropertiesService.getScriptProperties();
    const recipient = props.getProperty(TRAM_HEALTH.recipientKey);
    if (!recipient) throw new Error("Chạy installTramHealthMonitor trước.");
    let old;
    try { old=JSON.parse(props.getProperty(TRAM_HEALTH.stateKey)||"{}"); } catch (_) { old={}; }
    let result;
    try { result=tramHealthRead_(SpreadsheetApp.openById(TRAM_HEALTH.id),now); }
    catch (_) { result={alerts:[{code:"READ_FAILED",text:"Không đọc được bảng điều hành hoặc văn bản mới. Kiểm tra quyền truy cập và trạng thái Google Sheets."}]}; }
    const key = result.alerts.map(a=>a.code).sort().join("|");
    const repeats = key && old.key===key ? (Number(old.repeats)||0)+1 : key ? 1 : 0;
    const next = {key,repeats,lastSent:Number(old.lastSent)||0,sentKey:old.sentKey||""};
    const due = key && repeats>=2 && (key!==old.sentKey || now-next.lastSent>=TRAM_HEALTH.repeatHours*3600000);
    const recovered = !key && Boolean(old.sentKey);
    if (due || recovered) {
      if (MailApp.getRemainingDailyQuota() < 1) throw new Error("Hết hạn mức email Google; chưa gửi cảnh báo.");
      const detail = due ? result.alerts.map(a=>"- "+a.text).join("\n") : "Các cảnh báo đã gửi trước đó không còn xuất hiện trong lần kiểm tra hiện tại.";
      const body = detail+"\n\nBảng điều hành: https://docs.google.com/spreadsheets/d/"+TRAM_HEALTH.id+"/edit\nGitHub: https://github.com/Drak-318/Tr-m-tin-t-c/actions\n\nThông báo bằng Google Apps Script, không sử dụng AI.";
      MailApp.sendEmail(recipient,due?"[Trạm Tin Tức] Cần kiểm tra hệ thống":"[Trạm Tin Tức] Tình trạng phục hồi",body);
      next.lastSent=now; next.sentKey=due?key:"";
    }
    props.setProperty(TRAM_HEALTH.stateKey,JSON.stringify(next));
    Logger.log(key||"Không có cảnh báo theo các chỉ số kiểm tra.");
  } finally { lock.releaseLock(); }
}

function uninstallTramHealthMonitor() {
  for (const trigger of ScriptApp.getProjectTriggers()) if (trigger.getHandlerFunction()==="monitorTramHealth") ScriptApp.deleteTrigger(trigger);
}
