/* One owned tab at a time; never reads user tabs, cookies or private messages. */
const KEY="workerB", ALARM="workerB";
const endpointOk=v=>/^https:\/\/script\.google\.com\/macros\/s\/[A-Za-z0-9_-]+\/exec$/.test(v);
function allowed(v){
  try{const u=new URL(v);return u.protocol==="https:"&&!u.username&&!u.password&&!u.port&&!u.hash&&/(?:^|\.)(?:gov\.vn|chinhphu\.vn|thuvienphapluat\.vn|luatvietnam\.vn|vbpl\.vn|edu\.vn)$/.test(u.hostname)&&![...u.searchParams.keys()].some(k=>/token|secret|password|signature|credential|auth|session|api[_-]?key|^key$|^sig$/i.test(k));}catch{return false;}
}
async function read(){return (await chrome.storage.local.get(KEY))[KEY]||{};}
async function patch(v){await chrome.storage.local.set({[KEY]:{...await read(),...v}});}
async function api(cfg,body){
  if(!endpointOk(cfg.endpoint)||typeof cfg.token!=="string"||cfg.token.length<32)throw Error("Chưa cấu hình kết nối");
  const response=await fetch(cfg.endpoint,{method:"POST",body:JSON.stringify({action:"browser_b_exchange",token:cfg.token,...body}),headers:{"Content-Type":"text/plain;charset=UTF-8"},credentials:"omit",signal:AbortSignal.timeout(20000)});
  const data=await response.json();if(!response.ok||data.status!=="browser_b")throw Error("Cổng nhận chưa xác nhận");
  return data;
}
function extractPublicLinks(){
  const top=(document.title+" "+(document.body?.innerText||"").slice(0,1800)).toLowerCase();
  const visible=e=>!!e&&e.getClientRects().length>0&&getComputedStyle(e).visibility!=="hidden";
  const challenge=[...document.querySelectorAll('iframe[src*="recaptcha"], iframe[src*="hcaptcha"]')].some(visible);
  const login=[...document.querySelectorAll('input[type="password"]')].some(visible);
  // Hidden site-wide login dialogs are not an access challenge. A visible
  // login or challenge remains a stop condition; never interact with it.
  if(challenge||login||/verify you are human|access denied|403 forbidden|401 unauthorized|429 too many|too many requests|truy cập bị từ chối|xác minh bạn là người/.test(top))return {status:"access_restricted",items:[]};
  const out=[], seen=new Set();
  for(const a of document.querySelectorAll("a[href]")){
    if(!visible(a))continue;
    const title=(a.getAttribute("aria-label")||a.getAttribute("title")||a.innerText||"").normalize("NFC").replace(/\s+/g," ").trim();
    const number=(title.match(/\b\d{1,7}\s*\/\s*(?:20\d{2}\s*\/\s*)?(?:QH\d+|UBTVQH\d+|[A-ZĐƯƠĂÂÊÔ0-9]+(?:-[A-ZĐƯƠĂÂÊÔ0-9]+)+)(?![\w/-])/iu)||[])[0]?.replace(/\s+/g,"")||"";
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
  return {status:out.length?"detected":"no_candidates",items:out};
}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
let running=false;
async function tick(){
  if(running)return;running=true;
  let owned;
  try{
    let cfg=await read();
    if(!cfg.enabled)return;
    if(cfg.pending){
      const ack=await api(cfg,{mode:"submit",...cfg.pending});
      if(ack.batch!==cfg.pending.batch)throw Error("Sai mã xác nhận");
      await patch({pending:null,last:"Đã chuyển lô vào kho",lastAt:new Date().toISOString()});
      return;
    }
    const hour=Number(new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Ho_Chi_Minh",hour:"2-digit",hourCycle:"h23"}).format(new Date()));
    if(hour<6||hour>=20)return;
    const data=await api(cfg,{mode:"sources"});
    const sources=(data.sources||[]).filter(allowed);if(!sources.length)throw Error("Không có nguồn hợp lệ");
    const cooldown=cfg.cooldown||{};const cursor=Number(cfg.cursor||0)%sources.length;
    let source,index;
    for(let i=0;i<sources.length;i++){index=(cursor+i)%sources.length;if((cooldown[sources[index]]||0)<Date.now()){source=sources[index];break;}}
    if(!source){await patch({last:"Các nguồn đang trong thời gian nghỉ"});return;}
    let result={status:"timeout",items:[]};
    try{
      owned=(await chrome.tabs.create({url:source,active:false})).id;
      const deadline=Date.now()+16000;
      while(Date.now()<deadline){
        const tab=await chrome.tabs.get(owned);
        if(tab.status==="complete"){
          await sleep(1200);
          const current=await chrome.tabs.get(owned);
          if(!allowed(current.url)||new URL(current.url).hostname!==new URL(source).hostname){result={status:"navigation_error",items:[]};break;}
          result=(await chrome.scripting.executeScript({target:{tabId:owned},func:extractPublicLinks}))[0].result||{status:"navigation_error",items:[]};
          break;
        }
        await sleep(500);
      }
    }catch{result={status:"navigation_error",items:[]};}
    finally{if(owned!==undefined){await chrome.tabs.remove(owned).catch(()=>{});owned=undefined;}}
    if(result.status==="access_restricted")cooldown[source]=Date.now()+24*3600000;
    const pending={batch:crypto.randomUUID(),source,scan_status:result.status,items:result.items.filter(x=>allowed(x.link))};
    await patch({pending,cursor:(index+1)%sources.length,cooldown,last:"Đã quét "+source+" · "+result.status,lastAt:new Date().toISOString()});
    // Persist first, send next alarm: no result lost on a network failure.
  }catch(e){await patch({last:String(e.message||e).slice(0,180),lastAt:new Date().toISOString()});}
  finally{if(owned!==undefined)await chrome.tabs.remove(owned).catch(()=>{});running=false;}
}
chrome.storage.local.setAccessLevel({accessLevel:"TRUSTED_CONTEXTS"});
async function ensureAlarm(){if(!await chrome.alarms.get(ALARM))await chrome.alarms.create(ALARM,{periodInMinutes:1});}
chrome.runtime.onInstalled.addListener(ensureAlarm);
chrome.runtime.onStartup.addListener(ensureAlarm);
chrome.alarms.onAlarm.addListener(a=>{if(a.name===ALARM)void tick();});
chrome.action.onClicked.addListener(()=>chrome.runtime.openOptionsPage());
