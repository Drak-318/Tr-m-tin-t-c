/** Trạm Tin Tức - worker A. No official results are written here. */
const CFG = {
  "version": 3,
  "timezone": "Asia/Ho_Chi_Minh",
  "hours": [
    6,
    20
  ],
  "fixed_sources": [
    "https://chinhphu.vn/he-thong-van-ban",
    "https://vanban.chinhphu.vn/he-thong-van-ban?classid=1&mode=1&orggroupid=2",
    "https://vanban.chinhphu.vn/he-thong-van-ban?classid=1&mode=1&orggroupid=4",
    "https://vanban.chinhphu.vn/",
    "https://vanban.chinhphu.vn/he-thong-van-ban?classid=1&mode=1&typegroupid=3",
    "https://xaydungchinhsach.chinhphu.vn/chinh-sach-moi.htm",
    "https://snv.lamdong.gov.vn/van-ban-chi-dao-dieu-hanh",
    "https://nghean.gov.vn/van-ban-chi-dao-dieu-hanh",
    "https://ninhbinh.gov.vn/Default.aspx?pageid=27172",
    "https://songoaivu.lamdong.gov.vn/"
  ],
  "budget_minutes": {
    "fixed": 60,
    "assigned": 15,
    "reserve": 15
  },
  "browser_fixed_sources": [
    "https://moet.gov.vn/van-ban/van-ban-quy-pham-phap-luat",
    "https://moet.gov.vn/van-ban/van-ban-chi-dao-dieu-hanh",
    "https://moet.gov.vn/van-ban/gop-y-du-thao-van-ban-qppl",
    "https://thuvienphapluat.vn/van-ban-moi/Luat",
    "https://vbpl.vn/van-ban/trung-uong",
    "https://vbpl.vn/",
    "https://syt.lamdong.gov.vn/van-ban-quan-ly",
    "https://stp.lamdong.gov.vn/van-ban-chi-dao-dieu-hanh",
    "https://snnmt.lamdong.gov.vn/he-thong-van-ban",
    "https://sxd.lamdong.gov.vn/van-ban",
    "https://vbpq.mof.gov.vn/",
    "https://haiphong.baohiemxahoi.gov.vn/vanban/pages/default.aspx",
    "https://baohiemxahoi.gov.vn/vanban/pages/default.aspx",
    "https://soyte.caobang.gov.vn/Default.aspx?pageid=32323",
    "https://vanban.hanoi.gov.vn/",
    "https://www.laocai.gov.vn/Default.aspx?pageid=95221",
    "https://sonla.gov.vn/Default.aspx?sid=4&pageid=33434&p_cate=9263%2C6394&p_agency=6396%2C6397",
    "https://sonla.gov.vn/Default.aspx?sid=4&pageid=33896&p_cate=6767",
    "https://dbnd.cantho.gov.vn/?pageid=37010&p_agency=4533",
    "https://stc.lamdong.gov.vn/",
    "https://moit.gov.vn/van-ban-phap-luat"
  ],
  "hold_sources": [
    "https://snnmt.bacninh.gov.vn/vanbanchidaodieuhanh",
    "https://thuvienphapluat.vn/van-ban-moi",
    "https://thuvienphapluat.vn/van-ban-moi/Cong-van",
    "https://bacninh.gov.vn/van-ban-tinh-bac-ninh",
    "https://snv.bacninh.gov.vn/van-ban-chi-dao",
    "https://stp.bacninh.gov.vn/van-ban-chi-dao",
    "https://stc.bacninh.gov.vn/van-ban-chi-dao",
    "https://sxd.bacninh.gov.vn/van-ban-chi-dao",
    "https://sgddt.bacninh.gov.vn/van-ban-qppl",
    "https://sgddt.bacninh.gov.vn/van-ban-chi-dao",
    "https://yentrung.bacninh.gov.vn/van-ban",
    "https://bacninh.gov.vn/vi/van-ban-chi-dao-dieu-hanh",
    "https://congbao.lamdong.gov.vn/congbao/congbao.nsf/TrangChu",
    "https://congbao.chinhphu.vn/cac-van-ban-moi-ban-hanh.rss",
    "https://thuvienphapluat.vn/van-ban-moi/Thong-tu",
    "https://syt.bacninh.gov.vn/v%C4%83n-b%E1%BA%A3n-ch%E1%BB%89-%C4%91%E1%BA%A1o-%C4%91i%E1%BB%81u-h%C3%A0nh",
    "https://www.toaan.gov.vn/webcenter/portal/tatc/home",
    "https://vbpl.moj.gov.vn/boyte/Pages/Home.aspx"
  ],
  "previous_fixed_sources": [
    "https://chinhphu.vn/he-thong-van-ban",
    "https://moet.gov.vn/van-ban/van-ban-quy-pham-phap-luat",
    "https://moet.gov.vn/van-ban/van-ban-chi-dao-dieu-hanh",
    "https://moet.gov.vn/van-ban/gop-y-du-thao-van-ban-qppl",
    "https://vanban.chinhphu.vn/he-thong-van-ban?classid=1&mode=1&orggroupid=2",
    "https://snv.lamdong.gov.vn/van-ban-chi-dao-dieu-hanh",
    "https://syt.lamdong.gov.vn/van-ban-quan-ly",
    "https://stp.lamdong.gov.vn/van-ban-chi-dao-dieu-hanh",
    "https://snnmt.lamdong.gov.vn/he-thong-van-ban",
    "https://sxd.lamdong.gov.vn/van-ban",
    "https://snnmt.bacninh.gov.vn/vanbanchidaodieuhanh",
    "https://thuvienphapluat.vn/van-ban-moi",
    "https://thuvienphapluat.vn/van-ban-moi/Cong-van",
    "https://bacninh.gov.vn/van-ban-tinh-bac-ninh",
    "https://snv.bacninh.gov.vn/van-ban-chi-dao",
    "https://stp.bacninh.gov.vn/van-ban-chi-dao",
    "https://stc.bacninh.gov.vn/van-ban-chi-dao",
    "https://sxd.bacninh.gov.vn/van-ban-chi-dao",
    "https://sgddt.bacninh.gov.vn/van-ban-qppl",
    "https://sgddt.bacninh.gov.vn/van-ban-chi-dao",
    "https://yentrung.bacninh.gov.vn/van-ban",
    "https://bacninh.gov.vn/vi/van-ban-chi-dao-dieu-hanh",
    "https://congbao.lamdong.gov.vn/congbao/congbao.nsf/TrangChu",
    "https://congbao.chinhphu.vn/cac-van-ban-moi-ban-hanh.rss",
    "https://vanban.chinhphu.vn/he-thong-van-ban?classid=1&mode=1&orggroupid=4",
    "https://xaydungchinhsach.chinhphu.vn/chinh-sach-moi.htm",
    "https://vanban.chinhphu.vn/",
    "https://vanban.chinhphu.vn/he-thong-van-ban?classid=1&mode=1&typegroupid=3",
    "https://thuvienphapluat.vn/van-ban-moi/Thong-tu"
  ],
  "routing_note": "2026-12-05: evidence-based supplemental ownership. Hold means no automatic A/B assignment; primary registry retained. Public catalog experiments remain subject to access restrictions.; v3: fresh per-source coverage, fallback when unavailable, no automatic access-denial escalation."
};
const SHEET_ID = "1hP8ODp5Y3QbRvN8Gt5M4OuvbWH7nkP3pOPk8TdJtfMI";
const INBOX = "Kho quét bổ sung", JOBS = "Điều phối nguồn lỗi", LOGS = "Nhật ký quét bổ sung";
const HEAD = ["Thời điểm phát hiện","Bộ quét","Nguồn","Tiêu đề","Số hiệu","Liên kết","Trạng thái","Mã nhận diện"];
const JOB_HEAD = ["Mã nhiệm vụ","URL","Lỗi GitHub","Thời điểm giao","Trạng thái","Kết quả","Số mục","Cập nhật"];
const LOG_HEAD = ["Thời điểm","Nguồn","Trạng thái","HTTP","Số mục phát hiện","Thời gian (ms)","Ghi chú"];
function table_(ss,name,head) {
  let sh=ss.getSheetByName(name);
  if(!sh) sh=ss.insertSheet(name);
  if(!sh.getLastRow()) {sh.getRange(1,1,1,head.length).setValues([head]).setFontWeight("bold");sh.setFrozenRows(1);}
  if(JSON.stringify(sh.getRange(1,1,1,head.length).getDisplayValues()[0])!==JSON.stringify(head)) throw Error("Sai cấu trúc bảng "+name);
  return sh;
}
function caiDatBoQuet(){
  const ss=SpreadsheetApp.openById(SHEET_ID);
  table_(ss,INBOX,HEAD);table_(ss,JOBS,JOB_HEAD);table_(ss,LOGS,LOG_HEAD);
  dungBoQuet();
  ScriptApp.newTrigger("quetBoSung").timeBased().everyMinutes(5).create();
}
function dungBoQuet(){ScriptApp.getProjectTriggers().filter(t=>t.getHandlerFunction()==="quetBoSung").forEach(t=>ScriptApp.deleteTrigger(t));}
function quetBoSung(){run_(false);}
function kiemTraBoQuet(){run_(true);}
function safe_(s){s=String(s||"");return /^[=+@-]/.test(s)?"'"+s:s;}
function public_(url){
  const m=String(url||"").match(/^https:\/\/([a-z0-9.-]+)(?=\/|\?|$)/i);
  if(!m||/[\s\\]/.test(url)||/[?&](?:token|secret|password|key|signature|sig|auth|session)=/i.test(url))return false;
  return /(?:^|\.)(?:gov\.vn|chinhphu\.vn|thuvienphapluat\.vn|luatvietnam\.vn|vbpl\.vn|edu\.vn)$/.test(m[1].toLowerCase());
}
function resolve_(href,source){
  href=String(href||"").replace(/&amp;/g,"&").trim().split("#")[0];
  const base=source.match(/^https:\/\/[^/]+/);
  if(href.startsWith("//"))href="https:"+href;
  else if(href.startsWith("/"))href=base[0]+href;
  else if(href.startsWith("?"))href=source.split("?")[0]+href;
  else if(!/^https:/i.test(href)&&!/:|^\./.test(href))href=source.split("?")[0].replace(/[^/]*$/,"")+href;
  return public_(href)?href:"";
}
function clean_(s){return String(s||"").replace(/<[^>]*>/g," ").replace(/&nbsp;|&#160;/gi," ").replace(/&amp;/g,"&").replace(/&#(\d+);/g,(_,n)=>String.fromCharCode(Number(n))).replace(/\s+/g," ").trim();}
function parse_(html,source){
  const out=[],seen=new Set();
  function add(title,href){
    title=clean_(title);const link=resolve_(href,source);
    const n=title.match(/\b\d{1,6}\/(?:20\d{2}\/)?[A-ZĐ0-9]+(?:-[A-ZĐ0-9]+)+/i);
    if(!link||title.length<12||(!n&&!/^(?:dự thảo|luật|nghị định|nghị quyết|thông tư|quyết định|chỉ thị|công văn|thông báo)\b/i.test(title)))return;
    const number=n?n[0].toUpperCase():"";
    const key=link+"|"+number;
    if(seen.has(key)||out.length>=100)return;
    seen.add(key);out.push({title:title.slice(0,500),link,number});
  }
  if(/^\s*(?:<\?xml[^>]*>\s*)?<rss\b/i.test(html)){
    try{const channel=XmlService.parse(html).getRootElement().getChild("channel");channel.getChildren("item").forEach(it=>add(it.getChildText("title"),it.getChildText("link")));return out;}catch(e){throw Error("RSS parser: "+e.message);}
  }
  const re=/<a\b[^>]*href\s*=\s*["']([^"']+)["'][^>]*>([\s\S]*?)<\/a>/gi;let m;
  while((m=re.exec(html))!==null&&out.length<100)add(m[2],m[1]);
  return out;
}
function key_(s){return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256,s,Utilities.Charset.UTF_8).map(b=>("0"+((b+256)%256).toString(16)).slice(-2)).join("");}
function run_(manual){
  const hour=Number(Utilities.formatDate(new Date(),CFG.timezone,"HH"));
  if(!manual&&(hour<6||hour>=20))return;
  const lock=LockService.getScriptLock();if(!lock.tryLock(500))return;
  const p=PropertiesService.getScriptProperties(),start=Date.now();let hist=[],networkMs=0;
  try{
    const buckets=new Map();
    JSON.parse(p.getProperty("WORKER_USAGE")||"[]").filter(r=>r[0]>start-90000000).forEach(r=>{const t=Math.floor(r[0]/3600000)*3600000,k=t+"|"+r[1];if(!buckets.has(k))buckets.set(k,[t,r[1],0]);buckets.get(k)[2]+=r[2];});
    hist=Array.from(buckets.values());
    const reserve=(kind,delta)=>{const hour=Math.floor(Date.now()/3600000)*3600000;let bucket=hist.find(r=>r[0]===hour&&r[1]===kind);if(!bucket){bucket=[hour,kind,0];hist.push(bucket);}bucket[2]+=delta;p.setProperty("WORKER_USAGE",JSON.stringify(hist));};
    // Count per-run bookkeeping as part of a conservative rolling budget.
    if(hist.reduce((n,r)=>n+r[2],0)>=75*60000)return;
    const used=k=>hist.filter(r=>r[1]===k).reduce((n,r)=>n+r[2],0);
    const ss=SpreadsheetApp.openById(SHEET_ID),inbox=table_(ss,INBOX,HEAD),jobs=table_(ss,JOBS,JOB_HEAD),log=table_(ss,LOGS,LOG_HEAD);
    const known=new Set(inbox.getLastRow()>1?inbox.getRange(2,8,inbox.getLastRow()-1,1).getDisplayValues().flat():[]);
    // Reserve pessimistically before network activity so a hard timeout counts.
    function scan(url,kind){
      if(!public_(url)||Date.now()-start>35000||used(kind)+360000>CFG.budget_minutes[kind]*60000||hist.reduce((n,r)=>n+r[2],0)+360000>75*60000)return null;
      const t=Date.now();reserve(kind,360000);
      let status="Lỗi",http="",count=0,note="";
      try{
        const response=UrlFetchApp.fetch(url,{muteHttpExceptions:true,followRedirects:false});
        http=response.getResponseCode();
        if(http!==200){status="HTTP "+http;note="Không tự vượt hạn chế hoặc chuyển hướng";}
        else{
          const html=response.getContentText();
          if(/captcha|verify you are human|access denied/i.test(html.slice(0,2500)))status="Cần kiểm tra truy cập";
          else{
            const items=parse_(html,url),rows=[];
            count=items.length;
            for(const it of items){const k=key_(it.link+"|"+it.number);if(known.has(k))continue;
              rows.push([new Date(),"Apps Script A",url,safe_(it.title),it.number,it.link,"Chờ GitHub xác minh",k]);known.add(k);}
            if(rows.length)inbox.getRange(inbox.getLastRow()+1,1,rows.length,8).setValues(rows);
            status=count?"Có mục nhận diện":"Chưa nhận diện được mục";note="Mục mới: "+rows.length;
          }
        }
      }catch(e){note=String(e.message||e).slice(0,200);}
      finally{const elapsed=Date.now()-t;networkMs+=elapsed;reserve(kind,elapsed-360000);log.appendRow([new Date(),url,status,http,count,elapsed,safe_("routing=v"+CFG.version+"; "+note)]);}
      return {status,count};
    }
    // Use the current GitHub routing snapshot when present; retain legacy defaults only if no snapshot exists.
    const routing=ss.getSheetByName("Phân công bộ quét");
    let fixed=CFG.fixed_sources,blocked=new Set([...CFG.browser_fixed_sources,...CFG.hold_sources]);
    if(routing&&routing.getLastRow()>1){
      const snapshot=routing.getRange(2,1,routing.getLastRow()-1,3).getValues();
      const latest=snapshot[0][2];
      if(!(latest instanceof Date)||Date.now()-latest.getTime()>120*60000)return;
      fixed=snapshot.filter(r=>r[1]==="A"&&public_(r[0])).map(r=>r[0]);
      blocked=new Set(snapshot.filter(r=>r[1]!=="A").map(r=>r[0]));
    }
    // Fixed rotation always executes first; assigned jobs never replace it.
    let cursor=Number(p.getProperty("FIXED_CURSOR")||0)%Math.max(1,fixed.length);
    const core=fixed.filter(u=>/moet\.gov\.vn|thuvienphapluat\.vn|vanban\.chinhphu\.vn/.test(u));
    let coreCursor=Number(p.getProperty("CORE_CURSOR")||0)%core.length;
    if(core.length&&scan(core[coreCursor],"fixed"))p.setProperty("CORE_CURSOR",String((coreCursor+1)%core.length));
    for(let i=0;i<Math.min(2,fixed.length);i++){
      if(!scan(fixed[cursor],"fixed"))break;
      cursor=(cursor+1)%fixed.length;p.setProperty("FIXED_CURSOR",String(cursor));
    }
    if(jobs.getLastRow()>1&&Date.now()-start<35000){
      const rows=jobs.getRange(2,1,jobs.getLastRow()-1,8).getDisplayValues();
      for(let i=0;i<rows.length;i++){
        if(rows[i][4]!=="Chờ xử lý")continue;
        const url=rows[i][1];if(fixed.includes(url)||blocked.has(url)){jobs.getRange(i+2,5,1,4).setValues([["Từ chối","Chuyển bộ phụ trách hoặc chờ kiểm tra nguồn",0,new Date()]]);continue;}if(!public_(url)){jobs.getRange(i+2,5,1,4).setValues([["Từ chối","URL ngoài phạm vi",0,new Date()]]);continue;}
        const result=scan(url,"assigned");if(result)jobs.getRange(i+2,5,1,4).setValues([["Đã thử",result.status,result.count,new Date()]]);
        break;
      }
    }
    SpreadsheetApp.flush();
    reserve("overhead",Math.max(0,Date.now()-start-networkMs));
  }finally{lock.releaseLock();}
}
