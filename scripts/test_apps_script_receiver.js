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
console.log("[APPS SCRIPT TEST] Receiver opens the configured spreadsheet by ID, acknowledges saves, and marks lock contention retryable.");
