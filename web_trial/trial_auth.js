"use strict";
(() => {
 const config=window.MEDISCOPE_CONFIG;
 const RELEASE="5.3", APP_URL="app.js", APP_INTEGRITY="";
 const $=id=>document.getElementById(id);
 const login=$("loginForm"), message=$("loginMessage"), submit=$("loginSubmit");
 let accessToken=null, loading=false, startupFailed=false;
 const setMessage=text=>{message.textContent=text};
 if(document.querySelector('meta[name="mediscope-release"]')?.content!==RELEASE){setMessage("画面の更新が必要です。最新版のURLを開き直してください。");submit.disabled=true;return}
 const apiHeaders=()=>({apikey:config.publishableKey,Authorization:"Bearer "+accessToken,Accept:"application/json"});
 async function readJSON(url,options){
   const response=await fetch(url,{cache:"no-store",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer",...options});
   if(!response.ok)throw new Error("request_failed");
   return response.json();
 }
 async function decodeChunk(payload){
   if(typeof payload!=="string"||payload.length<1||payload.length>1500000)throw new Error("invalid_chunk");
   if(typeof DecompressionStream!=="function")throw new Error("browser_unsupported");
   const bytes=Uint8Array.from(atob(payload),c=>c.charCodeAt(0));
   const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
   const rows=JSON.parse(await new Response(stream).text());
   if(!Array.isArray(rows))throw new Error("invalid_chunk");
   return rows;
 }
 function loginAlias(value){
   const id=String(value||"").trim().toLowerCase();
   if(!/^[a-z0-9][a-z0-9_-]{2,39}$/.test(id))throw new Error("invalid_id");
   // Reserved, non-deliverable namespace; this is an internal Auth identifier,
   // never a user's email address. Admin confirms accounts on creation.
   return id+"@mediscope.invalid";
 }
 function assertConfig(){
   if(config?.base!=="https://fwhzstchvkkjhqiyyfpj.supabase.co"||!config?.publishableKey?.startsWith("sb_publishable_"))throw new Error("invalid_config");
 }
 async function rest(table,params){
   if(!["trial_members_v10","trial_manifest_v10","trial_chunks_v10"].includes(table)||!accessToken)throw new Error("not_authorized");
   return readJSON(config.base+"/rest/v1/"+table+"?"+new URLSearchParams(params),{headers:apiHeaders()});
 }
 async function loadSnapshot(){
   const members=await rest("trial_members_v10",{select:"enabled",limit:"1"});
   if(!Array.isArray(members)||members.length!==1||members[0].enabled!==true)throw new Error("not_invited");
   const manifests=await rest("trial_manifest_v10",{select:"snapshot_id,total_parts,metadata",id:"eq.1"});
   if(manifests.length!==1)throw new Error("snapshot_not_ready");
   const manifest=manifests[0],count=manifest.total_parts,sid=manifest.snapshot_id;
   if(!Number.isInteger(count)||count<1||count>200||!(/^[0-9a-f-]{36}$/i.test(sid))||manifest.metadata?.facilities!==25997)throw new Error("invalid_manifest");
   const pieces=new Array(count);
   let done=0;
   // Small batches preserve a responsive progress indicator and bound memory.
   for(let start=0;start<count;start+=4){
     await Promise.all(Array.from({length:Math.min(4,count-start)},(_,i)=>start+i).map(async part=>{
       const r=await rest("trial_chunks_v10",{select:"part,payload",snapshot_id:"eq."+sid,part:"eq."+part});
       if(r.length!==1||r[0].part!==part)throw new Error("snapshot_changed");
       pieces[part]=await decodeChunk(r[0].payload);
       done++;setMessage("検索データを読み込み中 "+done+" / "+count);
     }));
   }
   const facilities=pieces.flat();
   if(facilities.length!==manifest.metadata.facilities||new Set(facilities.map(f=>f.facility_id)).size!==facilities.length)throw new Error("incomplete_snapshot");
   return {meta:manifest.metadata,facilities};
 }
 async function revoke(){
   const token=accessToken;accessToken=null;
   if(token){try{await fetch(config.base+"/auth/v1/logout?scope=local",{method:"POST",headers:{apikey:config.publishableKey,Authorization:"Bearer "+token},cache:"no-store",credentials:"omit",redirect:"error",referrerPolicy:"no-referrer"})}catch{}}
 }
 function openApp(data){
   $("data").textContent=JSON.stringify(data);
   $("loginPanel").hidden=true;
   document.body.classList.remove("locked");
   window.MEDISCOPE_APP_READY=null;
   const script=document.createElement("script");script.src=APP_URL;
   if(APP_INTEGRITY)script.integrity=APP_INTEGRITY;
   const fail=()=>{
     if(startupFailed)return;startupFailed=true;
     document.body.classList.add("locked");$("loginPanel").hidden=false;
     const dlg=$("specialtyDialog");if(dlg?.open)dlg.close();
     setMessage("画面の更新に失敗しました。最新版のURLを開き直してください。");
     $("data").textContent="{}";submit.disabled=true;void revoke();
   };
   script.onerror=fail;
   script.onload=()=>{if(window.MEDISCOPE_APP_READY!==RELEASE)fail()};
   document.body.append(script);
 }
 login.addEventListener("submit",async event=>{
   event.preventDefault();
   if(loading||startupFailed)return;
   loading=true;submit.disabled=true;
   const id=$("loginId").value,password=$("loginPassword").value;
   $("loginPassword").value="";
   setMessage("認証中");
   try{
     assertConfig();
     const email=loginAlias(id);
     const result=await readJSON(config.base+"/auth/v1/token?grant_type=password",{method:"POST",headers:{apikey:config.publishableKey,"Content-Type":"application/json"},body:JSON.stringify({email,password})});
     if(typeof result.access_token!=="string"||!result.access_token)throw new Error("login_failed");
     accessToken=result.access_token;
     setMessage("アクセス権を確認中");
     const data=await loadSnapshot();
     openApp(data);
   }catch(e){
     await revoke();
     const messages={invalid_id:"IDは半角英数字で始まる3〜40文字の英数字・_・-を入力してください。",not_invited:"このアカウントには閲覧権限がありません。",snapshot_not_ready:"検索データはまだ準備されていません。",browser_unsupported:"このブラウザは未対応です。最新のSafariまたはChromeをお試しください。",snapshot_changed:"データが更新されました。再度ログインしてください。"};
     setMessage(messages[e.message]||"ログインまたは読み込みに失敗しました。入力内容・接続状況をご確認ください。");
   }finally{loading=false;submit.disabled=startupFailed}
 });
 $("logout").addEventListener("click",async()=>{
   document.body.classList.add("locked");$("loginPanel").hidden=false;$("data").textContent="{}";setMessage("ログアウトしています。");
   await revoke();location.replace(location.pathname);
 });
 // No persistence of access token, refresh token, passwords or dataset in
 // localStorage, sessionStorage, IndexedDB, or a service worker.
 // Drop the in-memory session and dataset on back-forward cache restoration.
 window.addEventListener("pageshow",e=>{if(e.persisted)location.reload()});
 if(new URLSearchParams(location.search).get("trialselftest")==="1"){
   try{assertConfig();if(loginAlias(" Trial_01 ")!=="trial_01@mediscope.invalid"||$("loginId").type!=="text"||$("loginEmail"))throw Error("ID login UI");for(const bad of ["a@b.example","ab","日本語","foo bar"]){let rejected=false;try{loginAlias(bad)}catch{rejected=true}if(!rejected)throw Error("invalid ID accepted")}if(!document.body.classList.contains("locked")||$("data").textContent!=="{}"||document.querySelector('script[src^="app.js"]'))throw Error("public data exposed");
     const marker=document.createElement("div");marker.textContent="MEDISCOPE_TRIAL_SHELL_PASS";document.body.append(marker);
   }catch(e){const marker=document.createElement("div");marker.textContent="MEDISCOPE_TRIAL_SHELL_FAIL";document.body.append(marker)}
 }
})();
