const fs=require("fs"),vm=require("vm"),assert=require("assert");
const event={addListener(){}};
const ctx={URL,chrome:{storage:{local:{setAccessLevel(){}}},runtime:{onInstalled:event,onStartup:event,onMessage:event},alarms:{onAlarm:event},action:{onClicked:event},notifications:{onClicked:event}}};
vm.createContext(ctx);vm.runInContext(fs.readFileSync("browser_worker/service.js","utf8"),ctx);
for(const u of ["https://moet.gov.vn/van-ban","https://vanban.chinhphu.vn/?mode=1"])assert(ctx.allowed(u));
for(const u of ["http://moet.gov.vn","https://gov.vn.evil.test","https://user@moet.gov.vn","https://moet.gov.vn/?access_token=abc","https://moet.gov.vn/?%74oken=abc","https://moet.gov.vn/#x"])assert(!ctx.allowed(u));
const receiver=fs.readFileSync("apps_script/Code.gs","utf8");
const server={};vm.createContext(server);vm.runInContext(receiver,server);
assert(server.browserBUrl_("https://moet.gov.vn/van-ban"));
assert(!server.browserBUrl_("https://moet.gov.vn/?%74oken=abc"));
assert(!server.browserBUrl_("https://gov.vn.evil.test"));
assert(!server.browserBSameHost_("https://moet.gov.vn/a","https://bacninh.gov.vn/b"));
assert(receiver.includes('data.action === "browser_b_exchange"'));
assert(receiver.includes('getProperty("BROWSER_B_TOKEN")'));
// A hidden login dialog on a public catalogue is not an access challenge.
const link=(title,href,show=true)=>({innerText:title,href,getAttribute(){return null;},getClientRects(){return show?[{}]:[];}});
const law=link("Bộ luật Tố tụng hình sự số 50/2026/QH16","https://thuvienphapluat.vn/van-ban/To-tung/Luat-50-2026-1.aspx");
const amendment=link("Luật sửa đổi Luật Thương mại","https://thuvienphapluat.vn/van-ban/Thuong-mai/Luat-sua-doi-1.aspx");
const menu=link("Luật mới ban hành 2026","https://thuvienphapluat.vn/van-ban-moi/Luat");
const hidden=link("Luật số 33/2026/QH16","https://thuvienphapluat.vn/van-ban/To-tung/Luat-33.aspx",false);
ctx.location={hostname:"thuvienphapluat.vn",pathname:"/van-ban-moi/Luat"};
ctx.getComputedStyle=()=>({visibility:"visible"});
let loginVisible=false;
ctx.document={title:"Luật mới",body:{innerText:"Danh mục công khai"},querySelectorAll(sel){if(sel==="a[href]")return [law,amendment,menu,hidden];if(sel.includes("password"))return [{getClientRects:()=>loginVisible?[{}]:[]}];return [];}};
let result=ctx.extractPublicLinks();
assert.strictEqual(result.status,"detected");
assert.strictEqual(result.items.length,2);
assert.strictEqual(result.items[0].number,"50/2026/QH16");
assert.strictEqual(result.items[1].number,"");
loginVisible=true;
assert.strictEqual(ctx.extractPublicLinks().status,"access_restricted");

loginVisible=false;
ctx.location=new URL("https://moet.gov.vn/van-ban/van-ban-quy-pham-phap-luat");
const base=ctx.location.href+"/";
const tt111=link("Thông tư Quy định chi tiết một số điều của Nghị định số 88/2026/NĐ-CP ngày 28/3/2026",base+"thong-tu-quy-dinh-chi-tiet.html");
const tt108=link("Chi tiết",base+"thong-tu-quy-dinh-quan-ly-nhiem-vu.html");
tt108.closest=()=>({querySelectorAll:()=>[{innerText:"108/2026/TT-BGDĐT"},{innerText:"Thông tư quy định về quản lý nhiệm vụ khoa học"}]});
const tt109=link("Thông tư 109/2026/TT-BGDĐT",base+"thong-tu-quy-dinh-2026.html");
tt109.closest=selector=>selector===".list-legal-document-table .items"?{querySelector:selector=>selector===".content .row-layout > div:first-child"?{innerText:"Quy định về hoạt động giáo dục theo Nghị định số 88/2026/NĐ-CP"}:null}:null;
const unrelated=link("Nghị định 88/2026/NĐ-CP", "https://example.gov.vn/a.html");
ctx.document={title:"Văn bản quy phạm pháp luật",body:{innerText:"Cổng thông tin"},querySelectorAll(sel){return sel==="a[href]"?[tt111,tt108,tt109,unrelated]:[];}};
result=ctx.extractPublicLinks();
assert.equal(result.items.length,3);
assert.equal(result.items[0].number,"","Cited decree must not become circular number");
assert.equal(result.items[1].number,"108/2026/TT-BGDĐT");
assert(result.items[1].title.startsWith("Thông tư 108/2026/TT-BGDĐT"));
assert.equal(result.items[2].number,"109/2026/TT-BGDĐT");
assert.equal(result.items[2].title,"Thông tư 109/2026/TT-BGDĐT Quy định về hoạt động giáo dục theo Nghị định số 88/2026/NĐ-CP");
assert.equal(result.deepLinks.length,3);
console.log("Browser B URL, public catalogue and receiver contract tests passed");


async function verifyLocalNotifications(){
  const id=n=>String(n).padStart(64,"0");
  const values={workerB:{endpoint:"https://script.google.com/macros/s/test/exec",token:"x".repeat(32)},
    workerBNotices:{enabled:true,changedAt:1}};
  const sent=[];
  let ids=[id(1)];
  ctx.chrome.storage.local.get=async key=>({[key]:values[key]});
  ctx.chrome.storage.local.set=async data=>Object.assign(values,data);
  ctx.chrome.notifications.create=async (...args)=>sent.push(args);
  ctx.fetch=async ()=>({ok:true,json:async()=>({status:"browser_b",notification_ids:ids})});
  ctx.AbortSignal=AbortSignal;
  await ctx.checkNotices();
  assert.equal(sent.length,0);
  ids=[id(2),id(1)];
  await ctx.checkNotices();
  await ctx.checkNotices();
  assert.equal(sent.length,1);
  values.workerBNotices.enabled=false;
  ids=[id(3),id(2),id(1)];
  await ctx.checkNotices();
  assert.equal(sent.length,1);
}
verifyLocalNotifications().catch(error=>{console.error(error);process.exitCode=1;});


const fingerprint="a".repeat(64);
const snapshot=server.browserBNotificationSnapshot_({
  getSheetByName(name){
    assert.equal(name,"Văn Bản Mới");
    return {getLastRow:()=>3,getRange:()=>({getDisplayValues:()=>[
      ["https://moet.gov.vn/a",fingerprint],["https://moet.gov.vn/b",fingerprint]
    ]})};
  }
});
assert.equal(JSON.stringify(snapshot),JSON.stringify({status:"browser_b",notification_ids:[fingerprint]}));
