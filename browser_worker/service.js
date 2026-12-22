/* One owned tab at a time; never reads user tabs, cookies or private messages. */
const KEY="workerB", ALARM="workerB";
const endpointOk=v=>/^https:\/\/script\.google\.com\/macros\/s\/[A-Za-z0-9_-]+\/exec$/.test(v);
function allowed(v){
  try{const u=new URL(v);return u.protocol==="https:"&&!u.username&&!u.password&&!u.port&&!u.hash&&/(?:^|\.)(?:gov\.vn|chinhphu\.vn|thuvienphapluat\.vn|luatvietnam\.vn|vbpl\.vn|edu\.vn|nhandan\.vn|giaoducthoidai\.vn)$/.test(u.hostname)&&![...u.searchParams.keys()].some(k=>/token|secret|password|signature|credential|auth|session|api[_-]?key|^key$|^sig$/i.test(k));}catch{return false;}
}
async function read(){return (await chrome.storage.local.get(KEY))[KEY]||{};}
async function patch(v){await chrome.storage.local.set({[KEY]:{...await read(),...v}});}
async function api(cfg,body){
  if(!endpointOk(cfg.endpoint)||typeof cfg.token!=="string"||cfg.token.length<32)throw Error("Chưa cấu hình kết nối");
  const response=await fetch(cfg.endpoint,{method:"POST",body:JSON.stringify({action:"browser_b_exchange",token:cfg.token,...body}),headers:{"Content-Type":"text/plain;charset=UTF-8"},credentials:"omit",signal:AbortSignal.timeout(20000)});
  let data;
  try{data=await response.json();}catch{throw Error("Web App không trả JSON (HTTP "+response.status+"). Kiểm tra triển khai.");}
  if(!response.ok)throw Error("Web App HTTP "+response.status);
  if(data.status!=="browser_b"){
    // Never display arbitrary server strings or credentials in diagnostics.
    const reasons={
      "Worker B chưa được cấp quyền.":"Mã Worker B không khớp hoặc chưa được cấp quyền.",
      "Nguồn không thuộc nhiệm vụ hiện tại":"Nguồn của lô chờ đã không còn được giao.",
      "Mã lô không hợp lệ":"Mã lô không hợp lệ; cần kiểm tra.",
      "Kho đang bận.":"Kho đang bận; sẽ thử lại.",
      "Giới hạn tần suất Worker B":"Giới hạn tần suất; sẽ thử lại."
    };
    const e=Error(reasons[data.message]||"Web App từ chối lô; kiểm tra nhật ký Apps Script.");
    if(data.message==="Nguồn không thuộc nhiệm vụ hiện tại")e.code="assignment_changed";
    throw e;
  }
  return data;
}
function extractPublicLinks(deepMode=false){
  const top=(document.title+" "+(document.body?.innerText||"").slice(0,1800)).toLowerCase();
  const visible=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=="hidden";
  const challenge=[...document.querySelectorAll('iframe[src*="recaptcha"], iframe[src*="hcaptcha"]')].some(visible);
  const login=[...document.querySelectorAll('input[type="password"]')].some(visible);
  // Hidden site-wide login dialogs are not an access challenge. A visible
  // login or challenge remains a stop condition; never interact with it.
  if(challenge||login||/verify you are human|access denied|403 forbidden|401 unauthorized|429 too many|too many requests|truy cập bị từ chối|xác minh bạn là người/.test(top))return {status:"access_restricted",items:[]};
  const out=[], seen=new Set();
  const deepLinks=[], files=[], fileSeen=new Set();
  const filePattern=/\.(?:pdf|docx?|zip|rar)$/i;
  const host=location.hostname.toLowerCase().replace(/^www\./,"");
  const allowedFile=u=>u.protocol==="https:"&&!u.username&&!u.password&&!u.port&&![...u.searchParams.keys()].some(k=>/token|secret|password|signature|credential|auth|session|api[_-]?key|^key$|^sig$/i.test(k))&&
    (u.hostname===location.hostname||u.hostname==="cdn."+host&&["nhandan.vn","giaoducthoidai.vn"].includes(host)||host==="ninhbinh.gov.vn"&&u.hostname==="storage-vnportal.vnpt.vn");
  const articleRoute=u=>/-post\d+\.html$/i.test(u.pathname)||/(?:thong-tin-chi-dao-dieu-hanh|tin-chi-tiet|chi-dao-dieu-hanh|news|van-ban\/van-ban-quy-pham-phap-luat|van-ban\/van-ban-chi-dao-dieu-hanh|van-ban\/gop-y-du-thao-van-ban-qppl)\/.+/i.test(u.pathname);
  const legalWords=/thông tư|nghị quyết|nghị định|quyết định|công văn|chỉ thị|dự thảo|bộ luật|luật|văn bản/i;
  if(deepMode){
    const article=document.querySelector("article, .article-content, .article__body, .content-detail, .news-content");
    const root=article||document.body;
    for(const node of root.querySelectorAll("a[href],iframe[src],embed[src],object[data],[data-download-url],[data-file-url],[data-src],[data-href],[data-url]")){
      if(node.closest("nav,footer,header,aside,dialog,[role=dialog]"))continue;
      if(!visible(node)&&(!article||!node.matches("a[download],iframe[src],embed[src],object[data],[data-download-url],[data-file-url]")))continue;
      const label=(node.innerText||node.getAttribute("title")||node.getAttribute("aria-label")||"").replace(/\s+/g," ").trim();
      const parent=node.closest("p,li,td");
      const context=parent&&parent.querySelectorAll("a[href]").length===1?(parent.innerText||"").replace(/\s+/g," ").trim().slice(0,350):"";
      const near=/^(?:tại đây|xem|xem tại đây|tải về|chi tiết)[.!\s]*$/i.test(label)&&/toàn văn|xem|tải|dự thảo/i.test(context)?context:label;
      for(const attr of ["href","src","data","data-file-url","data-download-url","data-href","data-url","data-src"]){
        const raw=node.getAttribute(attr);if(!raw)continue;
        let u;try{u=new URL(raw,location.href);u.hash="";}catch{continue;}
        if(!allowedFile(u))continue;
        for(const key of ["file","url","pdf","src","document"]){
          const value=u.searchParams.get(key);if(!value)continue;
          try{const target=new URL(value,location.href);target.hash="";if(allowedFile(target)&&filePattern.test(target.pathname)){u=target;break;}}catch{}
        }
        if(!filePattern.test(u.pathname)||fileSeen.has(u.href))continue;
        let filename;try{filename=decodeURIComponent(u.pathname.split("/").pop()||"");}catch{continue;}
        const numbers=[...new Set((near.match(/\d{1,7}\s*\/\s*(?:20\d{2}\s*\/\s*)?(?:QH\d+|UBTVQH\d+|[A-ZĐƯƠĂÂÊÔ0-9]+(?:-[A-ZĐƯƠĂÂÊÔ0-9]+)+)(?![\w/-])/giu)||[]).map(n=>n.replace(/\s+/g,"").toUpperCase()))];
        const hint=filename.match(/^(\d{1,3})[-_](20\d{2})[-_]tt[-_]bgddt(?:[-_.]|$)/i);
        if(hint&&!numbers.includes(hint[1]+"/"+hint[2]+"/TT-BGDĐT"))numbers.push(hint[1]+"/"+hint[2]+"/TT-BGDĐT");
        const draft=/dự thảo/i.test(near)||/(?:du[-_]thao|dt[-_]thong[-_]tu)/i.test(filename);
        const number=!draft&&numbers.length===1?numbers[0]:"";
        const title=(draft?"Dự thảo – ":"Văn bản đính kèm – ")+(near.length>=12?near:filename);
        fileSeen.add(u.href);files.push({title:title.slice(0,500),number,link:u.href,article_url:location.href.split("#")[0],deep_file:true,conflict:numbers.length>1});
        if(files.length>=12)break;
      }
      if(files.length>=12)break;
    }
    return {status:files.length?"detected":"no_candidates",items:files};
  }
  for(const a of document.querySelectorAll("a[href]")){
    if(!visible(a))continue;
    const labels=[a.innerText,a.getAttribute("title"),a.getAttribute("aria-label")].map(v=>(v||"").normalize("NFC").replace(/\s+/g," ").trim()).filter(Boolean);
    let title=(host==="moet.gov.vn"?labels.filter(v=>legalWords.test(v)&&v.length>=12).sort((a,b)=>b.length-a.length)[0]:labels.find(v=>legalWords.test(v)&&v.length>=12))||labels.find(v=>/\d+\s*\/\s*20\d{2}\s*\//.test(v))||labels[0]||"";
    let circularNumber=null;
    // MOET's public listing may put the identifier in a separate table
    // cell; its descriptive anchor can cite an entirely different decree.
    // A generic "Chi tiết" link still points to a legal detail route.
    if(host==="moet.gov.vn"){
      let target;try{target=new URL(a.href);target.hash="";}catch{}
      if(target&&target.hostname===location.hostname&&allowedFile(target)&&/^\/van-ban\/van-ban-quy-pham-phap-luat\/thong-tu-[^/]+\.html$/i.test(target.pathname)){
        const row=a.closest?.("tr");
        const ids=[...new Set(Array.from(row?.querySelectorAll("td,th")||[]).map(e=>(e.innerText||"").trim().replace(/\s+/g,"").toUpperCase().replace(/\/TT-BGDDT$/,"/TT-BGDĐT")).filter(v=>/^\d{1,7}\/20\d{2}\/TT-BGDĐT$/.test(v)))];
        const immediate=title.match(/^\s*Thông tư\s+(?:số\s*[:：]?\s*)?(\d{1,7}\/20\d{2}\/TT-BGD(?:ĐT|DT))(?![\w/-])/iu);
        circularNumber=immediate?immediate[1].toUpperCase().replace(/\/TT-BGDDT$/,"/TT-BGDĐT"):ids.length===1?ids[0]:"";
        if(!/^Thông tư\b/iu.test(title)){
          const candidate=Array.from(row?.querySelectorAll("td,th")||[]).map(e=>(e.innerText||"").trim()).filter(v=>/^Thông tư\b/iu.test(v)&&v.length>=12).sort((a,b)=>b.length-a.length)[0];
          title=candidate||("Thông tư – "+target.pathname.split("/").pop().replace(/^thong-tu-|\.[^.]+$/gi,"").replace(/-/g," "));
        }
        // The current MOET catalogue uses div cards: the anchor carries
        // only the number; the adjacent first content column is the subject.
        const card=a.closest?.(".list-legal-document-table .items");
        const subject=(card?.querySelector?.(".content .row-layout > div:first-child")?.innerText||"").normalize("NFC").replace(/\s+/g," ").trim();
        if(circularNumber&&subject){
          const stripped=subject.replace(/^Thông tư\s*/iu,"").replace(/^\d{1,7}\/20\d{2}\/TT-BGD(?:ĐT|DT)\s*/iu,"");
          if(stripped)title="Thông tư "+circularNumber+" "+stripped;
        }else if(circularNumber&&!immediate)title="Thông tư "+circularNumber+" "+title.replace(/^Thông tư\s*/iu,"");
      }
    }
    if(title.length>=12&&legalWords.test(title)&&deepLinks.length<(host==="moet.gov.vn"?16:8)){
      try{const u=new URL(a.href);u.hash="";if(u.hostname===location.hostname&&u.href!==location.href&&allowedFile(u)&&articleRoute(u)&&!filePattern.test(u.pathname)&&!deepLinks.includes(u.href))deepLinks.push(u.href);}catch{}
    }
    const number=circularNumber!==null?circularNumber:(title.match(/\b\d{1,7}\s*\/\s*(?:20\d{2}\s*\/\s*)?(?:QH\d+|UBTVQH\d+|[A-ZĐƯƠĂÂÊÔ0-9]+(?:-[A-ZĐƯƠĂÂÊÔ0-9]+)+)(?![\w/-])/iu)||[])[0]?.replace(/\s+/g,"")||"";
    if(title.length<12||(!number&&!/^(?:toàn văn\s+|đã có\s+|chính thức\s+)?(?:dự thảo|bộ luật|luật|nghị định|nghị quyết|thông tư|quyết định|chỉ thị|công văn|thông báo)(?:\s|$)/iu.test(title)))continue;
    let u;try{u=new URL(a.href);u.hash="";}catch{continue;}
    if(u.protocol!=="https:"||u.hostname!==location.hostname||u.username||u.password||u.port||[...u.searchParams.keys()].some(k=>/token|secret|password|signature|credential|auth|session|api[_-]?key|^key$|^sig$/i.test(k)))continue;
    // On TVPL document listings, accept only direct legal document pages;
    // exclude navigation, account links and alternate download actions.
    if(/(?:^|\.)thuvienphapluat\.vn$/i.test(u.hostname)&&/^\/van-ban-moi(?:\/|$)/i.test(location.pathname)){
      if(!/^\/van-ban\/[^/]+\/[^/]+\.aspx$/i.test(u.pathname))continue;
      if(u.searchParams.has("tab"))continue;
    }
    if(seen.has(u.href))continue;seen.add(u.href);
    out.push({title:title.slice(0,500),number:number.toUpperCase(),link:u.href});
    if(out.length>=60)break;
  }
  return {status:out.length?"detected":"no_candidates",items:out,deepLinks};
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let running=false;
async function tick(){
  if(running)return;running=true;
  let owned;
  try{
    let cfg=await read();
    if(!cfg.enabled)return;
    await patch({lastAttemptAt:new Date().toISOString()});
    if(cfg.pending){
      let ack;
      try{ack=await api(cfg,{mode:"submit",...cfg.pending});}
      catch(e){
        if(e.code!=="assignment_changed")throw e;
        // Retain the entire rejected batch locally; never bypass assignment checks.
        const parked=Array.isArray(cfg.parked)?cfg.parked:[];
        if(parked.length>=50)throw Error("Kho lô tạm giữ đã đầy; cần kiểm tra thủ công.");
        const next=parked.some(p=>p.batch===cfg.pending.batch)?parked:[...parked,cfg.pending];
        await patch({pending:null,parked:next,last:"Lô cũ được giữ an toàn; nguồn không còn được giao",lastAt:new Date().toISOString()});
        return;
      }
      if(ack.batch!==cfg.pending.batch)throw Error("Sai mã xác nhận");
      if(cfg.pending.items.some(x=>x.deep_file)&&ack.deep_protocol!==1){
        const parked=Array.isArray(cfg.parked)?cfg.parked:[];
        if(parked.length>=50)throw Error("Kho lô tạm giữ đã đầy; cần kiểm tra thủ công.");
        const next=parked.some(p=>p.batch===cfg.pending.batch)?parked:[...parked,{...cfg.pending,requiresDeep:true}];
        await patch({pending:null,parked:next,last:"Cổng nhận chưa hỗ trợ quét sâu; giữ lô và tiếp tục quét thường",lastAt:new Date().toISOString()});
        return;
      }
      await patch({pending:null,last:"Đã chuyển lô vào kho",lastAt:new Date().toISOString(),lastSuccessAt:new Date().toISOString(),lastAccepted:ack.accepted??null});
      return;
    }
    const hour=Number(new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Ho_Chi_Minh",hour:"2-digit",hourCycle:"h23"}).format(new Date()));
    if(hour<6||hour>=20){await patch({last:"Ngoài giờ quét tự động (06:00–20:00)",lastAt:new Date().toISOString()});return;}
    const data=await api(cfg,{mode:"sources"});
    const sources=[...new Set((Array.isArray(data.sources)?data.sources:[]).filter(allowed))];
    await patch({sourceCount:sources.length,lastConnectionAt:new Date().toISOString(),deepProtocol:data.deep_protocol===1?1:0});
    if(!sources.length)throw Error("GitHub chưa giao nguồn hợp lệ");
    const parked=Array.isArray(cfg.parked)?cfg.parked:[];
    const due=parked.find(p=>sources.includes(p.source)&&(!p.requiresDeep||data.deep_protocol===1)&&(!p.items?.some(x=>x.deep_file)||data.deep_protocol===1));
    if(due){await patch({pending:due,parked:parked.filter(p=>p.batch!==due.batch),last:"Khôi phục lô cũ đã được giao lại",lastAt:new Date().toISOString()});return;}
    const cooldown=cfg.cooldown||{};const cursor=Math.max(0,Math.floor(Number(cfg.cursor)||0))%sources.length;
    let source,index;
    for(let i=0;i<sources.length;i++){index=(cursor+i)%sources.length;if((cooldown[sources[index]]||0)<Date.now()){source=sources[index];break;}}
    if(!source){await patch({last:"Các nguồn đang trong thời gian nghỉ"});return;}
    const deepQueue=(Array.isArray(cfg.deepQueue)?cfg.deepQueue:[]).filter(x=>sources.includes(x.source)&&allowed(x.url));
    const deepSeen=Object.fromEntries(Object.entries(cfg.deepSeen||{}).filter(([_,v])=>Number(v)>Date.now()-6*3600000).slice(-500));
    const taskIndex=data.deep_protocol===1&&!cfg.lastDeep?deepQueue.findIndex(x=>(cooldown[x.source]||0)<Date.now()):-1;
    const deepTask=taskIndex>=0?deepQueue.splice(taskIndex,1)[0]:null;
    if(deepTask){source=deepTask.source;}
    const target=deepTask?deepTask.url:source;
    await patch({lastSource:source,last:"Đang quét "+target,lastAt:new Date().toISOString()});
    let result={status:"timeout",items:[]};
    try{
      owned=(await chrome.tabs.create({url:target,active:false})).id;
      const deadline=Date.now()+(deepTask&&new URL(target).hostname==="moet.gov.vn"?30000:16000);
      while(Date.now()<deadline){
        const tab=await chrome.tabs.get(owned);
        if(tab.status==="complete"){
          await sleep(1200);
          const current=await chrome.tabs.get(owned);
          if(!allowed(current.url)||new URL(current.url).hostname.replace(/^www\./,"")!==new URL(target).hostname.replace(/^www\./,"")){result={status:"navigation_error",items:[]};break;}
          result=(await chrome.scripting.executeScript({target:{tabId:owned},func:extractPublicLinks,args:[Boolean(deepTask)]}))[0].result||{status:"navigation_error",items:[]};
          break;
        }
        await sleep(500);
      }
    }catch{result={status:"navigation_error",items:[]};}
    finally{if(owned!==undefined){await chrome.tabs.remove(owned).catch(()=>{});owned=undefined;}}
    if(result.status==="access_restricted")cooldown[source]=Date.now()+24*3600000;
    if(deepTask){deepSeen[target]=Date.now()-(["timeout","navigation_error"].includes(result.status)?5.5*3600000:0); }
    else if(data.deep_protocol===1&&(result.status==="detected"||result.status==="no_candidates")){
      for(const url of (result.deepLinks||[]).filter(u=>allowed(u)&&!deepSeen[u]&&!deepQueue.some(x=>x.url===u)).slice(0,new URL(source).hostname==="moet.gov.vn"?4:2)){
        if(deepQueue.length<20&&!deepQueue.some(x=>x.url===url))deepQueue.push({source,url});
      }
    }
    const pending={batch:crypto.randomUUID(),source,scan_status:result.status,deep_scan:Boolean(deepTask),items:result.items.filter(x=>x.deep_file||allowed(x.link))};
    await patch({pending,deepQueue,deepSeen,lastDeep:Boolean(deepTask),cursor:deepTask?cursor:(index+1)%sources.length,cooldown,last:(deepTask?"Quét sâu ":"Đã quét ")+target+" · "+result.status,lastAt:new Date().toISOString()});
    // Persist first, send next alarm: no result lost on a network failure.
  }catch(e){await patch({last:String(e.message||e).slice(0,180),lastAt:new Date().toISOString()});}
  finally{if(owned!==undefined)await chrome.tabs.remove(owned).catch(()=>{});running=false;}
}
const NOTICE_KEY="workerBNotices", NOTICE_ALARM="workerB-notices", NOTICE_ID="workerB-new-document";
const RESULTS_URL="https://docs.google.com/spreadsheets/d/1hP8ODp5Y3QbRvN8Gt5M4OuvbWH7nkP3pOPk8TdJtfMI/edit#gid=1874282947";
async function readNotices(){return (await chrome.storage.local.get(NOTICE_KEY))[NOTICE_KEY]||{};}
let checkingNotices=false;
async function checkNotices(){
  if(checkingNotices)return;
  checkingNotices=true;
  try{
    const settings=await readNotices();
    if(!settings.enabled)return;
    const cfg=await read();
    const data=await api(cfg,{mode:"notifications"});
    if(!Array.isArray(data.notification_ids))throw Error("Cần cập nhật cổng nhận Apps Script.");
    const current=data.notification_ids.filter(id=>typeof id==="string"&&/^[a-f0-9]{64}$/.test(id)).slice(0,100);
    // Only rows inserted above the previous first row qualify. A removal,
    // reorder or reset should never trigger alerts for the existing history.
    const anchor=Array.isArray(settings.ids)?current.indexOf(settings.ids[0]):-1;
    const previous=new Set(settings.ids||[]);
    const count=Array.isArray(settings.ids)&&!settings.ids.length?current.length
      :anchor>0?current.slice(0,anchor).filter(id=>!previous.has(id)).length:0;
    const latest=await readNotices();
    if(!latest.enabled||latest.changedAt!==settings.changedAt||cfg.endpoint!==(await read()).endpoint)return;
    if(count){
      await chrome.notifications.create(NOTICE_ID,{
        type:"basic",iconUrl:"notice.png",title:"Trạm Tin Tức",
        message:"Có "+count+" văn bản mới. Bấm để mở tab Văn Bản Mới."
      });
    }
    await chrome.storage.local.set({[NOTICE_KEY]:{
      ...latest,ids:current,status:"Đã kiểm tra tab Văn Bản Mới.",checkedAt:new Date().toISOString()
    }});
  }catch{
    const latest=await readNotices();
    if(latest.enabled)await chrome.storage.local.set({[NOTICE_KEY]:{
      ...latest,status:"Chưa đọc được bảng. Kiểm tra kết nối và bản triển khai Apps Script."
    }});
  }finally{checkingNotices=false;}
}
async function syncNoticeAlarm(){
  if(!(await readNotices()).enabled){await chrome.alarms.clear(NOTICE_ALARM);return;}
  if(!await chrome.alarms.get(NOTICE_ALARM))await chrome.alarms.create(NOTICE_ALARM,{periodInMinutes:5});
  await checkNotices();
}
chrome.notifications?.onClicked.addListener(id=>{
  if(id===NOTICE_ID)void chrome.tabs.create({url:RESULTS_URL});
});
chrome.storage.local.setAccessLevel({accessLevel:"TRUSTED_CONTEXTS"});
async function ensureAlarm(){if(!await chrome.alarms.get(ALARM))await chrome.alarms.create(ALARM,{periodInMinutes:1});}
async function resume(){await ensureAlarm();await syncNoticeAlarm();await tick();}
chrome.runtime.onInstalled.addListener(()=>void resume());
chrome.runtime.onStartup.addListener(()=>void resume());
chrome.alarms.onAlarm.addListener(a=>{if(a.name===ALARM)void tick();
  if(a.name===NOTICE_ALARM)void checkNotices();});
chrome.action.onClicked.addListener(()=>chrome.runtime.openOptionsPage());
chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
  if(sender.id!==chrome.runtime.id)return;
  if(msg?.action==="workerB_notices"){
    syncNoticeAlarm().then(()=>reply({ok:true})).catch(()=>reply({ok:false}));
    return true;
  }
  if(msg?.action!=="workerB_retry")return;
  ensureAlarm().then(()=>tick()).then(()=>reply({ok:true})).catch(()=>reply({ok:false}));
  return true;
});
