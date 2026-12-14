const $=id=>document.getElementById(id);
async function state(){return (await chrome.storage.local.get("workerB")).workerB||{};}
async function refresh(){const c=await state();$("status").textContent=(c.last||"Chưa có lượt quét")+"\n"+(c.lastAt||"")+"\nLần thử gần nhất: "+(c.lastAttemptAt||"chưa có")+"\nKết nối gần nhất: "+(c.lastConnectionAt||"chưa có")+"\nGửi thành công gần nhất: "+(c.lastSuccessAt||"chưa có")+"\nSố nguồn được giao: "+(c.sourceCount??"chưa rõ")+"\nLô chờ gửi: "+(c.pending?1:0)+"\nLô tạm giữ an toàn: "+(Array.isArray(c.parked)?c.parked.length:0);}
(async()=>{const c=await state();$("endpoint").value=c.endpoint||"";$("enabled").checked=!!c.enabled;await refresh();})();
$("save").addEventListener("click",async()=>{
  const c=await state(),endpoint=$("endpoint").value.trim(),token=$("token").value.trim()||c.token||"";
  if(!/^https:\/\/script\.google\.com\/macros\/s\/[A-Za-z0-9_-]+\/exec$/.test(endpoint)||token.length<32){$("message").textContent="Cần Web App hợp lệ và mã Worker B từ 32 ký tự.";return;}
  if((c.pending||(Array.isArray(c.parked)&&c.parked.length))&&c.endpoint!==endpoint){$("message").textContent="Còn lô chưa xử lý; không đổi địa chỉ Web App.";return;}
  await chrome.storage.local.set({workerB:{...c,endpoint,token,enabled:$("enabled").checked}});$("token").value="";$("message").textContent="Đã lưu trên máy. Chưa xác nhận kết nối thực tế.";await refresh();
  if($("enabled").checked)try{await chrome.runtime.sendMessage({action:"workerB_retry"});}catch{$("message").textContent="Đã lưu; chưa đánh thức được bộ quét. Bấm Kiểm tra lại.";} 
});
$("retry").addEventListener("click",async()=>{
  $("retry").disabled=true;
  $("message").textContent="Đang kiểm tra lô chờ...";
  try{const result=await chrome.runtime.sendMessage({action:"workerB_retry"});$("message").textContent=result?.ok?"Đã kiểm tra; xem trạng thái bên dưới.":"Chưa thể chạy kiểm tra.";}catch{$("message").textContent="Không kết nối được bộ quét."; }
  finally{$("retry").disabled=false;await refresh();}
});
chrome.storage.onChanged.addListener(()=>void refresh());

const NOTICE_KEY="workerBNotices";
async function refreshNotices(){
  const config=(await chrome.storage.local.get(NOTICE_KEY))[NOTICE_KEY]||{};
  $("notices").checked=Boolean(config.enabled);
  $("noticeStatus").textContent=config.enabled
    ? config.status||"Đang lấy mốc ban đầu. Kiểm tra lại mỗi 5 phút khi Chrome mở."
    : "Đang tắt.";
}
$("notices").addEventListener("change",async()=>{
  const enabled=$("notices").checked;
  await chrome.storage.local.set({[NOTICE_KEY]:{enabled,changedAt:Date.now()}});
  await refreshNotices();
  try{await chrome.runtime.sendMessage({action:"workerB_notices"});}
  catch{$("noticeStatus").textContent="Chưa kết nối được tiện ích. Hãy tải lại tiện ích trong Chrome.";}
});
chrome.storage.onChanged.addListener(changes=>{if(changes[NOTICE_KEY])void refreshNotices();});
void refreshNotices();
