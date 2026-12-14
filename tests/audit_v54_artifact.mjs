import fs from "node:fs";
import {spawn,spawnSync} from "node:child_process";
import path from "node:path";
import {createHash} from "node:crypto";
const [root,fixturePath]=process.argv.slice(2);
const fixture=JSON.parse(fs.readFileSync(fixturePath,"utf8"));
const base="https://fwhzstchvkkjhqiyyfpj.supabase.co";
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
const assert=(ok,msg)=>{if(!ok)throw Error(msg)};
const html=fs.readFileSync(path.join(root,"index.html"),"utf8");
const app=fs.readFileSync(path.join(root,"app.js"),"utf8");
const digest=name=>createHash("sha256").update(fs.readFileSync(path.join(root,name))).digest("hex");
const auth=fs.readFileSync(path.join(root,"trial_auth.js"),"utf8");
for(const name of ["trial_auth.js","trial_config.js","leaflet.js","leaflet.css","maplibre-gl.js","maplibre-gl.css","leaflet-maplibre-gl.js","simple_map.js"])assert(html.includes(name+"?rev="+digest(name)),"missing content-pinned asset "+name);
assert(auth.includes("app.js?rev="+digest("app.js"))&&auth.includes("sha256-"+createHash("sha256").update(fs.readFileSync(path.join(root,"app.js"))).digest("base64")),"app integrity mismatch");
assert(html.includes('id="versionLabel"')&&html.includes('>5.5</span>'),"wrong HTML version");
assert(html.includes('<script id="data" type="application/json">{}</script>'),"private data in shell");
for(const id of ["stationFind","stationSelect","stationRadius","partMin","fullMin","candidateStaff","exportCsv","exportPackage","researchSpecialty","researchHours","researchSupplement","downloadResearch"]){
 assert(html.includes('id="'+id+'"')&&app.includes('"'+id+'"'),"missing control "+id);
}
assert(!html.includes('id="entityName"')&&!html.includes('id="unknownEntity"'),"operator controls visible");
assert(fixture.manifest.metadata.version==="5.0"&&fixture.manifest.metadata.facilities===25997&&fixture.manifest.metadata.stations.length===2422&&fixture.chunks.length===52,"active snapshot not V5.0");
const http=spawn("python3",["-m","http.server","8765","--bind","127.0.0.1","--directory",root],{stdio:"ignore"});
const chrome=spawn(process.env.CHROME,["--headless","--no-sandbox","--disable-dev-shm-usage","--no-first-run","--disable-background-networking","--use-gl=angle","--use-angle=swiftshader","--enable-unsafe-swiftshader","--remote-debugging-port=9222","--user-data-dir="+process.env.RUNNER_TEMP+"/v54-audit-chrome","about:blank"],{stdio:"ignore"});
let ws;
try{
 let target;
 for(let i=0;i<40;i++){try{target=(await (await fetch("http://127.0.0.1:9222/json/list")).json()).find(t=>t.type==="page");if(target)break}catch{}await sleep(250)}
 assert(target,"Chrome unavailable");
 ws=new WebSocket(target.webSocketDebuggerUrl);
 await new Promise((resolve,reject)=>{ws.addEventListener("open",resolve,{once:true});ws.addEventListener("error",reject,{once:true})});
 let id=0;const pending=new Map();
 ws.addEventListener("message",e=>{const m=JSON.parse(e.data);if(pending.has(m.id)){const [resolve,reject]=pending.get(m.id);pending.delete(m.id);m.error?reject(Error(m.error.message)):resolve(m.result)}});
 const call=(method,params={})=>new Promise((resolve,reject)=>{const n=++id;pending.set(n,[resolve,reject]);ws.send(JSON.stringify({id:n,method,params}))});
 const evaluate=async expression=>{const r=await call("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error("browser evaluation failed");return r.result?.value};
 const inject="("+function(base){
   const fixture=window.__auditFixture;
   const trace=window.__auditTrace={token:0,members:0,manifest:0,parts:0,failed:"",runtimeErrors:[]};
   window.addEventListener("error",e=>{trace.runtimeErrors.push(String(e.message||"resource load error").slice(0,160))});
   window.addEventListener("unhandledrejection",()=>{trace.runtimeErrors.push("unhandled rejection")});
   const real=window.fetch.bind(window);
   window.fetch=async function(input,options){
     const u=new URL(typeof input==="string"?input:input.url,location.href);
     if(u.origin!==base)return real(input,options);
     let result;
     try{
     if(u.pathname==="/auth/v1/token"){
       trace.token++;
       const body=JSON.parse(options.body);
       if(body.email!=="audit_test@mediscope.invalid"||body.password!=="audit-fixture-only")throw Error("unexpected test login");
       result={access_token:"local-audit-token"};
     }else if(u.pathname==="/rest/v1/trial_members_v10"){trace.members++;result=[{enabled:true}]}
     else if(u.pathname==="/rest/v1/trial_manifest_v10"){trace.manifest++;result=[fixture.manifest]}
     else if(u.pathname==="/rest/v1/trial_chunks_v10"){
       const n=Number(u.searchParams.get("part").slice(3));
       if(u.searchParams.get("snapshot_id")!=="eq."+fixture.manifest.snapshot_id||!fixture.chunks[n])throw Error("invalid test chunk");
       trace.parts++;result=[fixture.chunks[n]];
     }else if(u.pathname==="/auth/v1/logout")result={};
     else throw Error("unexpected test endpoint");
     return new Response(JSON.stringify(result),{status:200,headers:{"Content-Type":"application/json"}});
     }catch(e){trace.failed=String(e.message).slice(0,120);throw e}
   };
 }.toString()+")("+JSON.stringify(base)+");";
 for(const [width,height] of [[1440,900],[390,844]]){
   await call("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile:width<500});
   const url="http://127.0.0.1:8765/index.html?selftest=1&v50=1&mobile="+(width<500?1:0)+"&audit="+width;
   await call("Page.navigate",{url});
   let ready=false;
   for(let i=0;i<100;i++){ready=await evaluate("location.href==="+JSON.stringify(url)+" && document.readyState==='complete' && !!document.getElementById('loginSubmit')");if(ready)break;await sleep(200)}
   assert(ready,"public shell did not load");
   assert(await evaluate("document.body.classList.contains('locked') && document.getElementById('data').textContent==='{}' && !document.querySelector('script[src^=\"app.js\"]')"),"data exposed before login");
   assert(await evaluate("(()=>{const b=document.getElementById('loginSubmit'),c=getComputedStyle(b);return b.textContent.trim()==='ログイン'&&c.color==='rgb(255, 255, 255)'&&c.backgroundColor==='rgb(7, 106, 112)'&&b.getBoundingClientRect().height>=44})()"),"login button visibility");
   // Explicitly inject the mock after the shell has loaded. Separate each
   // compressed part to avoid a large new-document script / CDP message.
   await evaluate("window.__auditFixture={manifest:"+JSON.stringify(fixture.manifest)+",chunks:[]};true");
   for(const part of fixture.chunks)await evaluate("window.__auditFixture.chunks.push("+JSON.stringify(part)+");true");
   assert(await evaluate(inject+";window.__auditFixture.chunks.length===52 && typeof window.fetch==='function'"),"mock setup");
   const submitted=await evaluate("(()=>{const id=document.getElementById('loginId'),p=document.getElementById('loginPassword'),f=document.getElementById('loginForm');id.value='audit_test';p.value='audit-fixture-only';const valid=f.checkValidity();if(valid)document.getElementById('loginSubmit').click();return {valid,idValid:id.validity.valid,passwordValid:p.validity.valid}})()");
   assert(submitted.valid,"test login form rejected: "+JSON.stringify(submitted));
   console.log("AUDIT_LOGIN_SUBMITTED",width);
   let verdict="";
   for(let i=0;i<240;i++){
     verdict=await evaluate("Array.from(document.body.children).filter(e=>e.tagName==='DIV').map(e=>e.textContent).find(t=>t.startsWith('MEDISCOPE_BROWSER_TEST_FAIL')) || (Array.from(document.body.children).some(e=>e.textContent==='MEDISCOPE_V54_RESEARCH_PASS')&&Array.from(document.body.children).some(e=>e.textContent==='MEDISCOPE_V53_LIVE_PASS')&&Array.from(document.body.children).some(e=>e.textContent==='MEDISCOPE_V52_GROUPS_PASS')&&Array.from(document.body.children).some(e=>e.textContent==='MEDISCOPE_V50_BROWSER_TEST_PASS')&&Array.from(document.body.children).some(e=>e.textContent==='MEDISCOPE_BROWSER_TEST_PASS')?'PASS':'')");
     if(verdict)break;await sleep(500);
   }
   if(verdict!=="PASS"){
     const diagnostic=await evaluate("(()=>({locked:document.body.classList.contains('locked'),loginMessage:document.getElementById('loginMessage')?.textContent,appScript:!!document.querySelector('script[src^=\"app.js\"]'),count:document.getElementById('count')?.textContent,trace:window.__auditTrace}))()");
     console.log("AUDIT_FAILURE_STAGE",JSON.stringify(diagnostic));
   }
   assert(verdict==="PASS","public shell integration "+width+"px: "+(verdict||"timeout"));
   assert(await evaluate("document.getElementById('versionLabel').textContent==='5.5' && document.getElementById('loginPanel').hidden && !document.body.classList.contains('locked') && window.MEDISCOPE_APP_READY==='5.5' && stationRows.length===2422 && filtered.length===25997"),"login/version/filter mismatch");
   if(width<500)await evaluate("document.getElementById('tabResults').click();true");
   assert(await evaluate("(()=>{const b=document.getElementById('exportPackage'),c=getComputedStyle(b);return !b.disabled&&c.color==='rgb(255, 255, 255)'&&c.backgroundColor==='rgb(7, 106, 112)'&&b.getBoundingClientRect().height>=44})()"),"CSV button visibility");
   assert(await evaluate("document.getElementById('activeFilters').textContent==='すべての施設'&&!document.querySelector('#entityName')&&!document.querySelector('#unknownEntity')"),"filter reset and operator removal");
   const csv=await evaluate("(async()=>{let captured=null,download='';const old=URL.createObjectURL,oldClick=HTMLAnchorElement.prototype.click;URL.createObjectURL=b=>{captured=b;return 'blob:audit-csv'};HTMLAnchorElement.prototype.click=function(){download=this.download};try{document.getElementById('exportCsv').click();return captured&&download.endsWith('.csv')?{length:(await captured.text()).split('\\n').length,filename:download}:null}finally{URL.createObjectURL=old;HTMLAnchorElement.prototype.click=oldClick}})()");
   assert(csv&&csv.length>=25997&&csv.filename.includes("25997"),"CSV click did not produce full export");
   if(width<500)await evaluate("document.getElementById('tabFilters').click();true");
   const modal=await evaluate("(()=>{const t=document.getElementById('openSpecialty');t.click();const d=document.getElementById('specialtyDialog'),r=d.getBoundingClientRect(),b=document.getElementById('applySpecialty'),c=getComputedStyle(b);return {open:d.open,width:r.width,height:r.height,viewportWidth:innerWidth,viewportHeight:innerHeight,color:c.color,background:c.backgroundColor,options:document.querySelectorAll('#specialtyPicker .spec-options input').length,services:document.querySelectorAll('#functionPicker input').length,focused:document.activeElement.id}})()");
   assert(modal.open&&modal.width<=modal.viewportWidth&&modal.height<=modal.viewportHeight&&modal.color==="rgb(255, 255, 255)"&&modal.background==="rgb(7, 106, 112)"&&modal.options===51&&modal.services===4&&modal.focused==="specialtyFind","V52 specialty modal visual or accessibility check");
   const live=await evaluate("(()=>{const d=document.getElementById('specialtyDialog'),item=Array.from(document.querySelectorAll('#specialtyPicker .spec-options input')).find(e=>e.value==='消化器内科'),l=item.closest('label'),r=l.getBoundingClientRect(),c=getComputedStyle(l);const visible=r.width>0&&r.height>=30&&l.textContent.includes('消化器内科')&&c.color!=='rgb(255, 255, 255)'&&c.display!=='none';item.click();return {visible,open:d.open,count:document.getElementById('liveSpecCount').textContent,results:filtered.length,mainCount:document.getElementById('count').textContent,closeText:document.getElementById('applySpecialty').textContent}})()");
   assert(live.visible&&live.open&&live.count==="4,721"&&live.results===4721&&live.mainCount==="4,721"&&live.closeText==="閉じる","V53 readable labels and instant count: "+JSON.stringify(live));
   await evaluate("document.getElementById('clearSpecs').click();document.getElementById('cancelSpecialty').click();true");
   assert(await evaluate("filtered.length===25997 && !document.getElementById('specialtyDialog').open"),"V53 immediate clear");
   console.log("ACTUAL_ARTIFACT_V53_LIVE_COUNT_PASS",width,height);
   // Select a small real-data subset, exercise the actual download action, and
   // check the archive with Python's independent ZIP/CSV readers.
   const pkg=await evaluate("(async()=>{const $=id=>document.getElementById(id);$('openSpecialty').click();Array.from($('functionPicker').querySelectorAll('input')).find(e=>e.value==='home_visit_named').click();$('applySpecialty').click();if(matchMedia('(max-width:760px)').matches)$('tabResults').click();$('exportPackage').click();$('copyFacilityConditions').click();const prefill=$('researchSpecialty').value;$('researchEmployment').value='定期非常勤';$('researchDays').querySelector('input[value=土曜]').click();$('researchHours').value='午前';$('researchPay').value='日給5万円以上';$('researchSupplement').value='日給4万円以上も調査対象に含める';$('researchRequired').value='訪問診療経験';$('researchPreferred').value='交通費別途';$('researchDuties').value='訪問診療';$('researchForm').dispatchEvent(new Event('input',{bubbles:true}));const d=$('researchDialog'),r=d.getBoundingClientRect(),b=$('downloadResearch'),c=getComputedStyle(b);const modalOK=d.open&&r.width<=innerWidth&&r.height<=innerHeight&&c.color==='rgb(255, 255, 255)'&&b.getBoundingClientRect().height>=44&&$('researchCount').textContent==='16';let captured=null,download='';const old=URL.createObjectURL,oldClick=HTMLAnchorElement.prototype.click;URL.createObjectURL=b=>{captured=b;return 'blob:audit-package'};HTMLAnchorElement.prototype.click=function(){download=this.download};try{b.click();if(!captured)return null;const raw=new Uint8Array(await captured.arrayBuffer());let binary='';for(let i=0;i<raw.length;i+=16384)binary+=String.fromCharCode(...raw.subarray(i,i+16384));const expected=new Uint8Array(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(buildCSV(sortResults(exportRows())))));return {archive:btoa(binary),download,prefill,modalOK,count:filtered.length,closed:!d.open,expectedHash:Array.from(expected,x=>x.toString(16).padStart(2,'0')).join('')}}finally{URL.createObjectURL=old;HTMLAnchorElement.prototype.click=oldClick}})()");
   assert(pkg&&pkg.modalOK&&pkg.closed&&pkg.prefill==="訪問診療"&&pkg.count===16&&pkg.download.endsWith(".zip"),"V54 package click and form");
   const verify=spawnSync("python3",["-c",`import base64,csv,hashlib,io,json,sys,zipfile
p=json.load(sys.stdin)
with zipfile.ZipFile(io.BytesIO(base64.b64decode(p["archive"]))) as z:
    assert z.testzip() is None
    names=z.namelist()
    assert len(names)==2 and "instructions.txt" in names
    name=next(n for n in names if n.endswith(".csv"))
    data=z.read(name)
    assert data.startswith(b"\\xef\\xbb\\xbf") and hashlib.sha256(data).hexdigest()==p["expectedHash"]
    rows=list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    assert len(rows)==16 and len({r["施設ID"] for r in rows})==16
    instruction=z.read("instructions.txt").decode("utf-8")
    for phrase in ["対象CSV："+name,"出力時の施設数：16施設","募集診療科・診療機能：訪問診療","勤務形態：定期非常勤","勤務曜日：土曜","勤務時間帯：午前","希望給与・最低給与：日給5万円以上","具体的な業務内容：訪問診療","その他の必須条件：訪問診療経験","その他の希望条件：交通費別途","補足条件（調査範囲の拡張）：日給4万円以上も調査対象に含める","条件一致区分","希望条件との差分","4万円未満は対象外","18. リクルートドクターズキャリア","source_audit.csv","anonymous_candidates.csv"]:
        assert phrase in instruction,phrase
print("V54_INDEPENDENT_ZIP_CSV_PROMPT_PASS")
`],{input:JSON.stringify(pkg),encoding:"utf8"});
   assert(verify.status===0,"V54 independent ZIP validation: "+verify.stderr);
   console.log(verify.stdout.trim(),width,height);
   await evaluate("clearResearchConditions();reset();true");
   assert(await evaluate("filtered.length===25997"),"V54 reset retained full scope");
   console.log("ACTUAL_ARTIFACT_V54_RESEARCH_PACKAGE_PASS",width,height);
   console.log("ACTUAL_ARTIFACT_V52_GROUPS_MODAL_PASS",width,height);
   console.log("ACTUAL_ARTIFACT_LOGIN_FILTER_PASS",width,height);
 }
 for(const name of ["index.html","app.js","trial_auth.js","simple_map.js"]){
   console.log("ASSET_SHA256",name,createHash("sha256").update(fs.readFileSync(path.join(root,name))).digest("hex"));
 }
}finally{if(ws)ws.close();chrome.kill();http.kill()}
