const $=id=>document.getElementById(id);
async function state(){return (await chrome.storage.local.get("workerB")).workerB||{};}
async function refresh(){const c=await state();$("status").textContent=(c.last||"Chưa có lượt quét")+"\n"+(c.lastAt||"")+"\nLô chờ gửi: "+(c.pending?1:0);}
(async()=>{const c=await state();$("endpoint").value=c.endpoint||"";$("enabled").checked=!!c.enabled;await refresh();})();
$("save").addEventListener("click",async()=>{
  const c=await state(),endpoint=$("endpoint").value.trim(),token=$("token").value.trim()||c.token||"";
  if(!/^https:\/\/script\.google\.com\/macros\/s\/[A-Za-z0-9_-]+\/exec$/.test(endpoint)||token.length<32){$("message").textContent="Cần Web App hợp lệ và mã Worker B từ 32 ký tự.";return;}
  if(c.pending&&(c.endpoint!==endpoint||c.token!==token)){$("message").textContent="Còn lô chờ gửi; hãy giữ cấu hình cũ đến khi gửi xong.";return;}
  await chrome.storage.local.set({workerB:{...c,endpoint,token,enabled:$("enabled").checked}});$("token").value="";$("message").textContent="Đã lưu trên máy. Chưa xác nhận kết nối thực tế.";await refresh();
});
chrome.storage.onChanged.addListener(()=>void refresh());
