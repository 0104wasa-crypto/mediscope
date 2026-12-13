"use strict";
if(document.querySelector('meta[name="mediscope-release"]')?.content!=="5.3"||!document.getElementById("functionPicker")||!document.getElementById("liveSpecCount"))throw new Error("MEDISCOPE_RELEASE_MISMATCH");
const $=id=>document.getElementById(id);
const data=JSON.parse($("data").textContent);
const facilities=data.facilities, byId=new Map(facilities.map(f=>[f.facility_id,f]));
const TEST=new URLSearchParams(location.search).get("selftest")==="1";
const states={
 previous_positive_candidate:{label:"医師募集の記載あり",color:"#18845c",rank:0},
 needs_review:{label:"要確認",color:"#c78a22",rank:1},
 no_evidence_in_scope:{label:"募集記載を確認できず",color:"#407eb1",rank:2},
 unknown_or_unavailable:{label:"未調査・取得不可等",color:"#88939b",rank:3}
};
const functions={
 dialysis_related:"人工透析関連",hemodialysis_named:"血液透析の記載",peritoneal_dialysis_named:"腹膜透析の記載",
 endoscopy_related:"内視鏡関連",endoscopy_exam_named:"内視鏡検査の記載",home_visit_named:"訪問診療の記載",health_check_named:"健診の記載"
};
const linkLabels={name_matched_observed:"施設名・採用記載照合済み（自動）",scope_or_content_unconfirmed:"施設帰属・内容要確認",historical_observation_or_candidate:"過去の取得・候補"};
const jobLabels={previous_positive_candidate:"前回の確認で募集記載あり",historical_or_closed:"過去・終了の記載あり",stale_candidate:"鮮度要確認",needs_review:"要確認"};
const discoveryLabels={pending:"未探索",uninvestigated:"未探索",doctor_candidate:"医師募集候補",recruitment_found:"採用記載あり（医師募集とは限らない）",recruitment_candidate:"採用ページ候補",manual_review:"要確認",not_found:"探索範囲内で未発見",blocked:"アクセス制限等",error:"取得エラー",needs_official_url:"公式HP要調査"};
const qualityLabels={indexed:"診療科情報あり",partial_review:"診療科情報一部要確認",needs_review:"診療科情報要確認",no_source:"診療科情報なし"};
const fieldLabels={employment:"雇用形態",specialty:"募集診療科",weekday:"曜日",hours:"勤務時間",pay:"報酬"};
const prefs=["東京都","神奈川県","埼玉県","千葉県"], types={hospital:"病院",clinic:"診療所"};
const now=()=>Date.now(), recent=t=>{const x=Date.parse(t);return Number.isFinite(x)&&x<=now()&&now()-x<=7*86400000};
// The default label reflects dated evidence in this monthly snapshot, not today's vacancy.
const previousPositive=j=>j.evidence_state!=="historical_or_closed"&&
 (j.last_observation_positive===true||j.evidence_state==="recent_positive_candidate");
const positiveDate=j=>{const t=Date.parse(j.observed_at);return Number.isFinite(t)&&t<=now()&&previousPositive(j)?t:null};
const isRecentPositive=j=>positiveDate(j)!==null&&recent(j.observed_at);
const previousDates=new WeakMap();
function previousPositiveDate(f){
 if(!previousDates.has(f)){
  let latest=null;
  for(const j of f.jobs||[]){const t=positiveDate(j);if(t!==null&&(latest===null||t>latest))latest=t}
  previousDates.set(f,latest);
 }
 return previousDates.get(f);
}
const state=f=>previousPositiveDate(f)!==null?"previous_positive_candidate":
 (f.map_evidence_state==="recent_positive_candidate"||f.map_evidence_state==="previous_positive_candidate"?"needs_review":
 (states[f.map_evidence_state]?f.map_evidence_state:"unknown_or_unavailable"));
const jobState=j=>positiveDate(j)!==null?"previous_positive_candidate":
 (j.evidence_state==="recent_positive_candidate"?"needs_review":j.evidence_state);
const date=t=>{const d=new Date(t);return t&&Number.isFinite(d.getTime())?d.toLocaleString("ja-JP",{timeZone:"Asia/Tokyo",year:"numeric",month:"2-digit",day:"2-digit",hour:"2-digit",minute:"2-digit"}):"未確認"};
const norm=s=>String(s??"").normalize("NFKC").toLowerCase().replace(/\s+/g,"");
const arr=v=>Array.isArray(v)?v:[];
const has=(a,b)=>arr(a).some(v=>b.includes(v));
const validCoord=f=>f.coordinate_valid&&Number.isFinite(f.latitude)&&Number.isFinite(f.longitude)&&Math.abs(f.latitude)<=90&&Math.abs(f.longitude)<=180;
const nf=n=>n.toLocaleString("ja-JP");
const stationRows=arr(data.meta?.stations).filter(s=>s.id&&Number.isFinite(s.lat)&&Number.isFinite(s.lon));
const stationById=new Map(stationRows.map(s=>[String(s.id),s]));
const haversineKm=(a,b,c,d)=>{const r=Math.PI/180,p=(c-a)*r,q=(d-b)*r;const h=Math.sin(p/2)**2+Math.cos(a*r)*Math.cos(c*r)*Math.sin(q/2)**2;return 6371.0088*2*Math.asin(Math.sqrt(Math.min(1,Math.max(0,h))))};
function stationOptions(){
 const select=$("stationSelect"),old=select.value,query=norm($("stationFind").value);
 select.replaceChildren();const empty=el("option","駅を指定しない");empty.value="";select.append(empty);
 const tokens=$("stationFind").value.trim().split(/[\s　]+/u).map(x=>norm(x)).filter(Boolean);
 const found=query?stationRows.filter(s=>tokens.every(t=>norm([s.name,s.name+"駅",...arr(s.lines),...arr(s.operators)].join(" ")).includes(t))):stationRows;
 const rows=found.slice(0,100);
 if(old&&stationById.has(old)&&!rows.some(s=>String(s.id)===old))rows.unshift(stationById.get(old));
 for(const s of rows){const o=el("option",s.name+"｜"+arr(s.lines).join("・")+"｜"+arr(s.operators).join("・"));o.value=String(s.id);select.append(o)}
 select.value=stationById.has(old)?old:"";
 $("stationDataNote").textContent=stationRows.length?"駅候補 "+nf(found.length)+"件（最大100件表示）":"駅データ未取り込み。駅距離検索は利用できません。";
 for(const id of ["stationFind","stationSelect","stationRadius","unknownDistance"])$(id).disabled=!stationRows.length;
}
stationOptions();
$("staffDataNote").textContent=data.meta?.staff_data_loaded?"2026年12月1日基準。医師のみ（歯科医師等を除く）。記載なしは不明。求人有無ではありません。":"医師数データ未取り込み";
for(const id of ["partMin","fullMin","unknownStaff","candidateStaff"])$(id).disabled=!data.meta?.staff_data_loaded;
$("stationFind").addEventListener("input",stationOptions);

function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
function safeURL(s){try{const u=new URL(s);return /^https?:$/.test(u.protocol)&&!u.username&&!u.password&&(!u.port||u.port==="80"||u.port==="443")?u.href:null}catch{return null}}
function link(url,text){const href=safeURL(url);if(!href)return el("span","URL未確認","muted");const a=el("a",text||href);a.href=href;a.target="_blank";a.rel="noopener noreferrer";return a}
function dot(st){const d=el("span","","dot");d.style.background=states[st].color;return d}
function labelState(st){const d=el("div",undefined,"state");d.append(dot(st),el("span",states[st].label));return d}
function options(id,values){for(const [v,label] of values){const o=el("option",label);o.value=v;$(id).append(o)}}
function checks(id,items){for(const [v,label] of items){const l=el("label"),input=el("input");input.type="checkbox";input.value=v;input.checked=true;l.append(input,document.createTextNode(" "+label));$(id).append(l)}}
const picked=id=>Array.from($(id).querySelectorAll("input:checked"),x=>x.value);
const selected=id=>Array.from($(id).selectedOptions,x=>x.value).filter(Boolean);

// V5.2 mapping: exact approved source labels; no substring-based clinical inference.
const specialtySections=[
  [
    "内科系",
    {
      "一般内科": "内科|一般内科|総合内科",
      "消化器内科": "消化器内科|消化器科|胃腸内科|胃腸科|肝臓内科|消化器内視鏡内科",
      "循環器内科": "循環器内科|循環器科|心臓内科|心臓血管内科",
      "呼吸器内科": "呼吸器内科|呼吸器科|老年・呼吸器内科",
      "糖尿病内科": "糖尿病内科|糖尿病科|糖尿病・代謝内科|糖尿病・内分泌内科",
      "内分泌・代謝内科": "内分泌内科|甲状腺内科|代謝・内分泌内科|代謝内科|脂質代謝内科|糖尿病・代謝内科|糖尿病・内分泌内科",
      "腎臓内科": "腎臓内科",
      "脳神経内科": "脳神経内科|神経内科|老年神経内科",
      "血液内科": "血液内科|血液・腫瘍内科",
      "腫瘍内科": "腫瘍内科|血液・腫瘍内科",
      "心療内科": "心療内科|老年心療内科",
      "老年内科": "老年内科|高齢者内科|老年・呼吸器内科|老年神経内科",
      "膠原病内科": "膠原病内科|膠原病リウマチ内科|リウマチ膠原病内科",
      "感染症内科": "感染症内科|感染症科|性感染症内科",
      "漢方内科": "漢方内科",
      "その他内科": "女性内科|美容内科|気管食道内科"
    }
  ],
  [
    "外科系",
    {
      "一般外科": "外科|一般外科",
      "消化器外科": "消化器外科|胃腸外科|肝臓外科|大腸外科|大腸・肛門外科|肝臓・胆のう・膵臓外科|胆のう外科|膵臓外科|食道外科|腹部外科|消化器・移植外科|消化器内視鏡外科",
      "整形外科": "整形外科|小児整形外科",
      "脳神経外科": "脳神経外科|脳外科|脳・血管外科",
      "心臓血管外科": "心臓血管外科|心臓外科|循環器外科",
      "呼吸器外科": "呼吸器外科",
      "乳腺外科": "乳腺外科|女性乳腺外科|乳腺・内分泌外科",
      "形成外科": "形成外科",
      "美容外科": "美容外科",
      "肛門外科": "肛門外科|大腸・肛門外科|肛門科",
      "小児外科": "小児外科",
      "血管外科": "血管外科|透析・血管外科",
      "その他外科": "移植外科|消化器・移植外科|腫瘍外科|腎臓外科|甲状腺外科|頭頸部外科|胸部外科|気管食道外科"
    }
  ],
  [
    "その他専門科",
    {
      "精神科": "精神科|精神神経科|児童精神科|思春期精神科|老年精神科",
      "小児科": "小児科|小児アレルギー科|小児循環器内科|小児腎臓内科|新生児内科|小児神経内科|小児神経科",
      "小児神経科": "小児神経科|小児神経内科",
      "皮膚科": "皮膚科|小児皮膚科|頭部皮膚科|皮膚泌尿器科",
      "美容皮膚科": "美容皮膚科",
      "泌尿器科": "泌尿器科|女性泌尿器科|男性泌尿器科|小児泌尿器科|神経泌尿器科|腎臓・泌尿器科|皮膚泌尿器科",
      "産婦人科・産科": "産婦人科|産科|産婦人科(生殖医療)",
      "婦人科": "婦人科|産婦人科|産婦人科(生殖医療)",
      "眼科": "眼科|小児眼科",
      "耳鼻咽喉科": "耳鼻いんこう科|小児耳鼻いんこう科|頭頸部・耳鼻いんこう科|気管食道・耳鼻いんこう科",
      "リハビリテーション科": "リハビリテーション科",
      "麻酔科": "麻酔科",
      "放射線科": "放射線科|放射線診断科|放射線治療科|腫瘍放射線科",
      "病理診断科": "病理診断科",
      "総合診療科": "総合診療科|家庭医療",
      "救急科": "救急科",
      "緩和ケア科": "緩和ケア内科|緩和ケア外科|緩和ケア科",
      "リウマチ科": "リウマチ科|リウマチ内科|リウマチ膠原病内科|膠原病リウマチ内科",
      "アレルギー科": "アレルギー科|アレルギー疾患内科|小児アレルギー科",
      "ペインクリニック": "ペインクリニック内科|ペインクリニック外科|疼痛緩和内科",
      "臨床検査科": "臨床検査科",
      "その他専門科": "神経科|気管食道科|乳腺科|乳腺内科|肛門内科"
    }
  ]
];
const specialtyGroups=Object.fromEntries(specialtySections.flatMap(([name,items])=>Object.entries(items).map(([label,raw])=>[label,raw.split("|")])));
const serviceGroups={
  "dialysis_related": [
    "人工透析",
    "人工透析内科|人工透析外科|透析外科|透析科|腎臓・透析科|透析・血管外科"
  ],
  "endoscopy_related": [
    "内視鏡",
    "内視鏡内科|内視鏡外科|内視鏡科|消化器内視鏡内科|消化器内視鏡外科|消化器内視鏡科"
  ],
  "home_visit_named": [
    "訪問診療",
    ""
  ],
  "health_check_named": [
    "健診・人間ドック",
    "健診科"
  ]
};
const dentalLabels=new Set(["歯科","小児歯科","小児矯正歯科","矯正歯科","歯科口腔外科"]);
const knownRawLabels=new Set([...Object.values(specialtyGroups).flat(),...Object.values(serviceGroups).flatMap(([name,raw])=>raw?raw.split("|"):[]),...dentalLabels]);
const matchesService=(f,k)=>arr(f.function_candidate_keys).includes(k)||(serviceGroups[k]&&serviceGroups[k][1]!==""&&has(f.specialty_labels,serviceGroups[k][1].split("|")));
let groupSelection=new Set(),serviceSelection=new Set(),draftGroups=new Set(),draftServices=new Set(),draftRaw=new Set();
const chosenNames=()=>[...groupSelection,...selected("specialties"),...Array.from(serviceSelection,k=>serviceGroups[k][0])];

const specialties=Array.from(new Set(facilities.flatMap(f=>arr(f.specialty_labels)))).sort((a,b)=>a.localeCompare(b,"ja"));
checks("pref",prefs.map(x=>[x,x]));checks("types",Object.entries(types));checks("states",Object.entries(states).map(([k,v])=>[k,v.label]));
options("specialties",specialties.filter(x=>!dentalLabels.has(x)).map(x=>[x,x]));options("jobSpecialty",specialties.map(x=>[x,x]));
options("function",Object.entries(functions).filter(([k])=>["hemodialysis_named","peritoneal_dialysis_named","endoscopy_exam_named"].includes(k)));options("jobDay",["月曜","火曜","水曜","木曜","金曜","土曜","日曜"].map(x=>[x,x]));
for(const [k,v] of Object.entries(states)){const n=el("span");n.append(dot(k),document.createTextNode(v.label));$("legend").append(n)}
$("snapshot").textContent="データ生成 "+date(data.meta.generated_at)+" JST";
if($("versionLabel"))$("versionLabel").textContent=data.meta.staff_data_loaded?"5.3":String(data.meta.version||"0.9.1");
facilities.forEach(f=>{f._key=norm(f.name+" "+f.address+" "+f.prefecture);});
let filtered=[],visible=[],pageNo=0,clusterIDs=null,selectedId=null,map=null,layer=null,tiles=null,tilesOn=!TEST,lastFilter=null;
const pageSize=50;
const mobile=matchMedia("(max-width:760px)");
let currentView="map",fitOnReturn=false;
function setView(view,scroll=true){
 if(!["filters","map","results"].includes(view))return;
 currentView=view;document.body.dataset.view=view;
 for(const [id,v] of [["tabFilters","filters"],["tabMap","map"],["tabResults","results"]])$(id).setAttribute("aria-pressed",String(v===view));
 if(mobile.matches&&scroll)window.scrollTo({top:0,behavior:"instant"});
 if(view==="map"&&map){map.invalidateSize({pan:false});if(fitOnReturn){fitOnReturn=false;fit()}drawMap()}
}
function buildTouchChoices(selectId,containerId){
 const select=$(selectId),container=$(containerId);
 for(const o of select.options){
   const label=el("label"),box=el("input");box.type="checkbox";box.value=o.value;box.checked=o.selected;
   label.append(box,document.createTextNode(o.textContent));
   box.addEventListener("change",()=>{o.selected=box.checked;applyFilters()});
   container.append(label);
 }
}

function syncTouchChoices(){
 const days=new Set(selected("jobDay"));
 for(const box of $("dayChoices").querySelectorAll("input"))box.checked=days.has(box.value);
 const names=chosenNames();
 $("specCount").textContent=names.length?nf(names.length)+"項目を選択中":"診療科を選択";
 $("specSummary").textContent=(names.length?names.slice(0,3).join("・")+(names.length>3?" ほか"+(names.length-3)+"項目":""):"すべての診療科・診療機能")+($("unknownSpec").checked?"（拡張）":"");
}
const pickerGroups=[];
function makeSpecOption(container,label,value,setFn,aliases=[]){
 const row=el("label"),box=el("input");box.type="checkbox";box.value=value;row.append(box,document.createTextNode(label));
 row.dataset.search=norm([label,...aliases].join(" "));container.append(row);
 box.addEventListener("change",()=>{const set=setFn();if(box.checked)set.add(value);else set.delete(value);commitSpecialty()});
 return {row,box,setFn};
}
const draftOptions=[];
for(const [key,[label,raw]] of Object.entries(serviceGroups))draftOptions.push(makeSpecOption($("functionPicker"),label,key,()=>draftServices,raw.split("|")));
for(const [section,items] of specialtySections){
 const group=el("section",undefined,"spec-group"),head=el("div",undefined,"spec-group-head"),all=el("input"),label=el("label"),toggle=el("button","折りたたむ"),container=el("div",undefined,"spec-options");
 all.type="checkbox";label.append(all,document.createTextNode(section+" 全て"));toggle.type="button";toggle.setAttribute("aria-expanded","true");
 head.append(label,toggle);group.append(head,container);$("specialtyPicker").append(group);
 const names=Object.keys(items),options=[];
 for(const [name,raw] of Object.entries(items)){const o=makeSpecOption(container,name,name,()=>draftGroups,raw.split("|"));options.push(o);draftOptions.push(o)}
 const entry={group,container,all,toggle,names,options,expanded:true};pickerGroups.push(entry);
 all.addEventListener("change",()=>{for(const name of names)if(all.checked)draftGroups.add(name);else draftGroups.delete(name);commitSpecialty()});
 toggle.addEventListener("click",()=>{entry.expanded=!entry.expanded;syncDraft()});
}
for(const name of specialties.filter(x=>!dentalLabels.has(x)))draftOptions.push(makeSpecOption($("rawSpecPicker"),name,name,()=>draftRaw));
function syncDraft(){
 const query=norm($("specialtyFind").value);
 for(const o of draftOptions){o.box.checked=o.setFn().has(o.box.value);o.row.hidden=Boolean(query&&!o.box.checked&&!o.row.dataset.search.includes(query))}
 for(const g of pickerGroups){
  const n=g.names.filter(x=>draftGroups.has(x)).length;g.all.checked=n===g.names.length;g.all.indeterminate=n>0&&n<g.names.length;
  g.group.hidden=Boolean(query&&g.options.every(x=>x.row.hidden));g.container.hidden=!g.expanded&&!query;g.toggle.textContent=g.container.hidden?"展開":"折りたたむ";g.toggle.setAttribute("aria-expanded",String(!g.container.hidden));
 }
 $("draftSpecCount").textContent=nf(draftGroups.size+draftServices.size+draftRaw.size)+"項目を選択中";
}
function openSpecialty(){
 draftGroups=new Set(groupSelection);draftServices=new Set(serviceSelection);draftRaw=new Set(selected("specialties"));
 $("specialtyFind").value="";$("expandedSpec").checked=$("unknownSpec").checked;$("standardSpec").checked=!$("unknownSpec").checked;
 for(const g of pickerGroups)g.expanded=true;
 syncDraft();$("liveSpecCount").textContent=nf(filtered.length);$("specialtyDialog").showModal();$("specialtyFind").focus();
}
$("openSpecialty").addEventListener("click",openSpecialty);
$("cancelSpecialty").addEventListener("click",()=>$("specialtyDialog").close());
$("specialtyDialog").addEventListener("close",()=>$("openSpecialty").focus());
function commitSpecialty(){
 groupSelection=new Set(draftGroups);serviceSelection=new Set(draftServices);
 for(const o of $("specialties").options)o.selected=draftRaw.has(o.value);
 $("unknownSpec").checked=$("expandedSpec").checked;
 syncDraft();applyFilters();
}
$("clearSpecs").addEventListener("click",()=>{draftGroups.clear();draftServices.clear();draftRaw.clear();$("specialtyFind").value="";commitSpecialty()});
for(const id of ["standardSpec","expandedSpec"])$(id).addEventListener("change",commitSpecialty);
$("applySpecialty").addEventListener("click",()=>$("specialtyDialog").close());
buildTouchChoices("jobDay","dayChoices");
for(const [id,view] of [["tabFilters","filters"],["tabMap","map"],["tabResults","results"],["showMap","map"],["showResults","results"]]){
 $(id).addEventListener("click",()=>{setView(view);if(id==="showMap")fit()});
}

mobile.addEventListener("change",()=>setView(currentView,false));
setView("map",false);
function criteria(){
 return {partMin:$("partMin").value===""?null:Number($("partMin").value),fullMin:$("fullMin").value===""?null:Number($("fullMin").value),unknownStaff:$("unknownStaff").checked,candidateStaff:$("candidateStaff").checked,entity:"",includeUnknownEntity:true,station:stationById.get($("stationSelect").value)||null,radius:Number($("stationRadius").value),includeUnknownDistance:$("unknownDistance").checked,key:norm($("keyword").value),prefs:picked("pref"),types:picked("types"),states:picked("states"),
 specs:[...new Set([...selected("specialties"),...Array.from(groupSelection).flatMap(x=>specialtyGroups[x]||[])])],serviceKeys:[...serviceSelection],includeUnknownSpec:$("unknownSpec").checked,func:$("function").value,includeUnknownFunc:$("unknownSpec").checked,
 hasLinks:$("hasLinks").checked,employment:$("jobEmployment").value,jobSpec:$("jobSpecialty").value,days:selected("jobDay"),
 unknownJob:$("unknownJob").checked,recentOnly:$("jobRecent").checked};
}
function jobMatch(j,q){
 if(q.recentOnly&&!isRecentPositive(j))return "mismatch";
 const checks=[[q.employment?[q.employment]:[],j.employment_labels],[q.jobSpec?[q.jobSpec]:[],j.job_specialty_labels],[q.days,j.weekday_labels]];
 let unknown=false;
 for(const [want,got] of checks){if(!want.length)continue;if(has(got,want))continue;if(!arr(got).length)unknown=true;else return "mismatch"}
 return unknown?"unknown":"match";
}
function match(f,q){
 if(!q.prefs.includes(f.prefecture)||!q.types.includes(f.facility_type)||!q.states.includes(state(f)))return null;
 if(q.key&&!f._key.includes(q.key))return null;
 if(q.hasLinks&&!f.links.length&&!arr(f.source_inventory).length)return null;
 let spec="not_selected",func="not_selected",job="not_selected",entity="not_selected",distance="not_selected",staff="not_selected",km=null;
 if(q.entity){entity=["legal_entity","public_operator"].includes(f.entity_status)&&f.entity_name?(norm(f.entity_name).includes(q.entity)?(f.enrichment_confidence==="candidate"?"candidate_match":"match"):"mismatch"):f.entity_status==="individual"||f.entity_status==="individual_candidate"?"mismatch":"unknown";if(entity==="mismatch"||(entity==="unknown"&&!q.includeUnknownEntity))return null}
 const staffChecks=[[q.partMin,f.part_time_doctors],[q.fullMin,f.full_time_doctors]].filter(([want])=>want!==null&&want!==undefined);
 if(staffChecks.length){
  if(f.enrichment_confidence==="candidate"&&!q.candidateStaff)return null;
  const results=staffChecks.map(([want,got])=>Number.isInteger(got)?(got>=want?"match":"mismatch"):"unknown");
  staff=results.includes("mismatch")?"mismatch":results.includes("unknown")?"unknown":f.enrichment_confidence==="candidate"?"candidate_match":"match";
  if(staff==="mismatch"||(staff==="unknown"&&!q.unknownStaff))return null;
 }
 if(q.station){if(validCoord(f)){km=haversineKm(q.station.lat,q.station.lon,f.latitude,f.longitude);distance=km<=q.radius?"match":"mismatch"}else distance="unknown";if(distance==="mismatch"||(distance==="unknown"&&!q.includeUnknownDistance))return null}
 if(q.specs.length){spec=has(f.specialty_labels,q.specs)?"match":f.quality_status!=="indexed"?"unknown":"mismatch";if(spec==="mismatch"||(spec==="unknown"&&!q.includeUnknownSpec))return null}
 if(q.serviceKeys?.length||q.func){const serviceOK=!q.serviceKeys?.length||q.serviceKeys.some(k=>matchesService(f,k));const detailOK=!q.func||arr(f.function_candidate_keys).includes(q.func);func=serviceOK&&detailOK?"match":"unknown";if(func==="unknown"&&!q.includeUnknownFunc)return null}
 if(q.employment||q.jobSpec||q.days.length||q.recentOnly){
   const results=f.jobs.map(j=>jobMatch(j,q));
   job=results.includes("match")?"match":results.includes("unknown")||(!f.jobs.length&&!q.recentOnly)?"unknown":"mismatch";
   if(job==="mismatch"||(job==="unknown"&&!q.unknownJob))return null;
 }
 return {f,spec,func,job,entity,distance,staff,km,station:q.station,radius:q.radius,unknown:[spec,func,job,entity,distance,staff].filter(x=>x==="unknown"||x==="candidate_match").length};
}
function applyFilters(){
 syncTouchChoices();lastFilter=criteria();clusterIDs=null;pageNo=0;
 filtered=facilities.map(f=>match(f,lastFilter)).filter(Boolean);
 $("liveSpecCount").textContent=nf(filtered.length);
 const summary=[];if(lastFilter.key)summary.push($("keyword").value.trim());if(lastFilter.station)summary.push(lastFilter.station.name+"駅 "+lastFilter.radius+"km以内");const chosen=chosenNames();if(chosen.length)summary.push(chosen.slice(0,2).join("・")+(chosen.length>2?" ほか"+(chosen.length-2)+"項目":""));if(lastFilter.func)summary.push(functions[lastFilter.func]);if(lastFilter.includeUnknownSpec&&(chosen.length||lastFilter.func))summary.push("拡張検索");if(lastFilter.types.length===1)summary.push(types[lastFilter.types[0]]);if(lastFilter.partMin!==null)summary.push("非常勤 "+lastFilter.partMin+"人以上");if(lastFilter.fullMin!==null)summary.push("常勤 "+lastFilter.fullMin+"人以上");if(lastFilter.states.length!==4)summary.push("採用情報 "+lastFilter.states.length+"分類");if(lastFilter.prefs.length!==4)summary.push(lastFilter.prefs.join("・")||"都県なし");if(lastFilter.hasLinks)summary.push("採用リンクあり");if(lastFilter.employment||lastFilter.jobSpec||lastFilter.days.length||lastFilter.recentOnly)summary.push("求人条件あり");$("activeFilters").textContent=summary.length?summary.join(" / "):"すべての施設";
 drawMap();renderList();
}
function fit(){
 if(!map)return;
 if(mobile.matches&&currentView!=="map"){fitOnReturn=true;return}
 const points=filtered.filter(x=>validCoord(x.f)).map(x=>[x.f.latitude,x.f.longitude]);
 if(points.length===1)map.setView(points[0],15);
 else if(points.length)map.fitBounds(L.latLngBounds(points),{padding:[25,25],maxZoom:15});
}
function drawMap(){
 if(!map||!layer||(mobile.matches&&currentView!=="map"))return;
 layer.clearLayers();
 const b=map.getBounds().pad(.08), zoom=map.getZoom(),grid=zoom>=16?18:zoom>=13?34:52;
 const cells=new Map();
 for(const x of filtered){const f=x.f;if(!validCoord(f)||!b.contains([f.latitude,f.longitude]))continue;
   const p=map.latLngToContainerPoint([f.latitude,f.longitude]),k=Math.floor(p.x/grid)+":"+Math.floor(p.y/grid);
   if(!cells.has(k))cells.set(k,{rows:[],lat:0,lng:0});const c=cells.get(k);c.rows.push(f);c.lat+=f.latitude;c.lng+=f.longitude;
 }
 let shown=0;
 for(const c of cells.values()){
   const n=c.rows.length;shown+=n;
   if(n===1){const f=c.rows[0];const circle=L.circleMarker([f.latitude,f.longitude],{radius:state(f)==="previous_positive_candidate"?7:5,color:"#fff",weight:1.2,fillColor:states[state(f)].color,fillOpacity:.92});circle.bindTooltip(el("span",f.name+(previousPositiveDate(f)===null?"":"｜"+states[state(f)].label+"（"+date(previousPositiveDate(f))+" JST）")),{direction:"top"});circle.on("click",()=>openDetail(f,true));circle.addTo(layer)}
   else{
      const size=n>=100?36:n>=10?30:24,icon=L.divIcon({className:"cluster",html:String(n),iconSize:[size,size]});
      const marker=L.marker([c.lat/n,c.lng/n],{icon,keyboard:true,title:n+"施設"});
      marker.on("click",()=>{const bounds=L.latLngBounds(c.rows.map(f=>[f.latitude,f.longitude]));
         if(map.getZoom()<16&&bounds.getNorthEast().distanceTo(bounds.getSouthWest())>2){map.fitBounds(bounds,{maxZoom:16,padding:[30,30]})}
         else{clusterIDs=new Set(c.rows.map(f=>f.facility_id));pageNo=0;renderList();if(mobile.matches)setView("results");if(n===1)openDetail(c.rows[0],false)}
      });marker.addTo(layer);
   }
 }
 $("mapCount").textContent="地図内 "+nf(shown)+"施設｜全検索結果 "+nf(filtered.length)+"施設";
}
const csvHeaders=["常勤医師数（報告値）","非常勤医師数（報告値）","医師数照合信頼度","医師数照合方法","医師数基準日","医師数情報出典","医師数検索条件の判定","V4.9確認済み医師採用ページURL（現在求人未確認）","V4.9採用関連URL候補","V4.9アクセス制限・手動確認URL","V4.9情報源最終観測日","運営法人名","法人名照合状況","法人情報出典","法人情報基準日","指定駅","駅ID","駅距離（km・直線）","指定半径（km）","駅距離出典","駅距離条件","法人名条件","医療機関名","診療科（施設標榜）","住所","電話番号","施設ID","都県","施設種別","公式HP候補","HP確認状況","施設名照合済み採用関連URL","その他採用関連URL候補","採用情報状態","絞り込み条件の確認状況","診療科情報の出典日","電話番号の出典日","採用情報の最終探索日時（JST）","診療機能の関連記載","公式HP等の未確認調査候補URL","求人条件と根拠（JSON・過去の記載含む）","診療科条件判定","診療機能条件判定","求人条件判定"];
function csvCell(v){
 let s=String(v??"");
 // Guard formula injection, including leading whitespace/control characters.
 if(/^\s*[=+\-@]/u.test(s)||/^[\t\r\n]/u.test(s))s="'"+s;
 return '"'+s.replace(/"/g,'""')+'"';
}
function csvUrls(urls){return Array.from(new Set(urls.map(safeURL).filter(Boolean))).join(" | ")}
function csvValues(x){
 const f=x.f,home=f.name_matched_homepage_url||f.hospital_homepage_candidate||f.website;
 const inventory=arr(f.source_inventory),restricted=new Set(inventory.filter(r=>["blocked","manual_only"].includes(r.policy_state)).map(r=>safeURL(r.url)).filter(Boolean)),isAllowed=u=>!restricted.has(safeURL(u)),allowed=inventory.filter(r=>isAllowed(r.url));
 const jobEvidence=arr(f.jobs).filter(j=>isAllowed(j.url)).map(j=>({url:safeURL(j.url)||"",observed_at:j.observed_at||"",status:j.evidence_state||j.status||"",anchor:j.anchor||"",status_quote:j.status_quote||"",fields:j.fields||{},employment_labels:arr(j.employment_labels),job_specialty_labels:arr(j.job_specialty_labels),weekday_labels:arr(j.weekday_labels)}));
 return [f.full_time_doctors??"",f.part_time_doctors??"",f.enrichment_confidence||"unmatched",f.enrichment_match_method||"",f.entity_source_date||"",f.entity_source_url||"",x.staff||"not_selected",csvUrls(allowed.filter(r=>r.source_state==="verified_page").map(r=>r.url)),csvUrls(allowed.filter(r=>r.source_state==="candidate").map(r=>r.url)),csvUrls(inventory.filter(r=>["blocked","manual_only"].includes(r.policy_state)).map(r=>r.url)),inventory.map(r=>r.last_seen_at).filter(Boolean).sort().at(-1)||"",f.entity_name||"",f.entity_name?(f.enrichment_confidence==="candidate"?"法人等照合候補":"法人等照合済み"):["individual","individual_candidate"].includes(f.entity_status)?"個人開設（候補含む）":"未確認",f.entity_source_url||"",f.entity_source_date||"",x.station?.name||"",x.station?.id||"",x.km===null||x.km===undefined?"":x.km.toFixed(3),x.station?x.radius:"",x.station?data.meta.station_source:"",x.distance||"not_selected",x.entity||"not_selected",f.name,arr(f.specialty_labels).join("、"),f.address,f.phone,f.facility_id,f.prefecture,types[f.facility_type],isAllowed(home)?safeURL(home)||"":"",
 f.name_matched_homepage_url?"施設名照合済み（自動）":home?"URL候補・未検証":"未特定",
 csvUrls(arr(f.links).filter(r=>r.link_status==="name_matched_observed"&&isAllowed(r.url)).map(r=>r.url)),
 csvUrls(arr(f.links).filter(r=>r.link_status!=="name_matched_observed"&&isAllowed(r.url)).map(r=>r.url)),
 states[state(f)].label,x.unknown?"要確認条件あり":"指定条件の記載あり、または条件指定なし",
 f.specialty_source_date,f.phone_source_date,date(f.last_checked_at),
 arr(f.function_candidate_keys).map(k=>functions[k]||k).join("、"),
 csvUrls(arr(f.leads).filter(r=>isAllowed(r.url)).map(r=>r.url)),JSON.stringify(jobEvidence),x.spec||"not_selected",x.func||"not_selected",x.job||"not_selected"];
}
function buildCSV(rows){
 return "\uFEFF"+[csvHeaders,...rows.map(csvValues)].map(row=>row.map(csvCell).join(",")).join("\r\n")+"\r\n";
}
function exportRows(){const b=$("viewport").checked&&map?map.getBounds():null;return b?filtered.filter(x=>validCoord(x.f)&&b.contains([x.f.latitude,x.f.longitude])):filtered;}
function sortResults(rows){
 const byName=(a,b)=>a.f.name.localeCompare(b.f.name,"ja")||a.f.facility_id.localeCompare(b.f.facility_id);
 return rows.slice().sort((a,b)=>$("sort").value==="part"?((b.f.enrichment_confidence==="exact"?1:0)-(a.f.enrichment_confidence==="exact"?1:0)||(b.f.part_time_doctors??-1)-(a.f.part_time_doctors??-1)||byName(a,b)):$("sort").value==="distance"?((a.km??Infinity)-(b.km??Infinity)||byName(a,b)):a.unknown-b.unknown||($("sort").value==="name"?byName(a,b):states[state(a.f)].rank-states[state(b.f)].rank||byName(a,b)));
}
function exportCSV(){
 // A pending keyword debounce must not export an earlier search.
 if(timer){clearTimeout(timer);timer=null;applyFilters()}
 const rows=sortResults(exportRows());
 if(!rows.length)return;
 const count=rows.length;
 const blob=new Blob([buildCSV(rows)],{type:"text/csv;charset=utf-8"});
 const u=URL.createObjectURL(blob),a=el("a");
 const ts=new Date().toISOString().slice(0,10);
 a.href=u;a.download="Mediscope_"+ts+"_"+count+"施設.csv";
 document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(u),30000);
 $("csvNote").textContent=nf(count)+"施設のCSVを生成しました。現在の募集は各公式ページで確認してください。";
}

function renderList(){
 const inView=$("viewport").checked&&map,b=map?.getBounds();
 visible=filtered.filter(x=>(!clusterIDs||clusterIDs.has(x.f.facility_id))&&(!inView||(validCoord(x.f)&&b.contains([x.f.latitude,x.f.longitude]))));
 visible=sortResults(visible);
 const pages=Math.max(1,Math.ceil(visible.length/pageSize));pageNo=Math.min(pageNo,pages-1);
 $("count").textContent=nf(visible.length);$("tabResults").textContent="一覧 "+nf(visible.length);$("showResults").textContent=nf(visible.length)+"件を見る";$("page").textContent=(pageNo+1)+" / "+pages;
 $("prev").disabled=pageNo<=0;$("next").disabled=pageNo+1>=pages;
 const exportCount=exportRows().length;
 $("exportCsv").disabled=!exportCount;$("exportCsv").textContent="CSV出力（"+nf(exportCount)+"施設）";$("csvNote").textContent=$("viewport").checked?"地図範囲内の一覧を全ページ出力。":"絞り込み結果を全件出力します。";
 const unknown=visible.filter(x=>x.unknown).length;
 $("resultNote").textContent=(unknown?"条件の確認が必要な施設 "+nf(unknown)+"件":"")+(clusterIDs?"｜地図の集約内を表示中":"");
 $("clearCluster").classList.toggle("hidden",!clusterIDs);$("list").replaceChildren();
 if(!visible.length){$("list").append(el("p","該当施設がありません。条件を緩めてください。","muted"));return}
 for(const x of visible.slice(pageNo*pageSize,(pageNo+1)*pageSize)){
   const f=x.f,r=el("article",undefined,"result-row");r.dataset.id=f.facility_id;if(f.facility_id===selectedId)r.classList.add("selected");
   const btn=el("button",f.name);btn.type="button";r.append(btn,el("div",types[f.facility_type]+"｜"+f.address,"muted"),labelState(state(f)));
   const confirmed=previousPositiveDate(f);if(confirmed!==null)r.append(el("div","確認日："+date(confirmed).split(" ")[0],"muted"));
   const tags=el("div",undefined,"row-tags");
   for(const t of arr(f.specialty_labels).slice(0,3))tags.append(el("span",t));
   if(arr(f.specialty_labels).length>3)tags.append(el("span","+"+(f.specialty_labels.length-3)));
   if(Number.isInteger(f.part_time_doctors))tags.append(el("span","非常勤医師 "+f.part_time_doctors+"人"+(f.enrichment_confidence==="candidate"?"（照合候補）":"")));if(x.km!==null)tags.append(el("span","駅から "+x.km.toFixed(1)+"km（直線）"));
   if(x.unknown)tags.append(el("span","絞り込み条件：要確認"));
   
   if(f.links.length||arr(f.source_inventory).length)tags.append(el("span","採用関連 "+new Set([...f.links,...arr(f.source_inventory)].map(r=>r.url)).size+"件"));
   r.append(tags);btn.addEventListener("click",()=>openDetail(f,true));r.addEventListener("click",e=>{if(e.target!==btn)openDetail(f,true)});$("list").append(r);
 }
}
function section(body,title){const s=el("section");s.append(el("h3",title));body.append(s);return s}
function para(s,label,value){const p=el("p");p.append(el("strong",label+"："),document.createTextNode(String(value||"未確認")));s.append(p)}
function urlRow(s,label,url,info){const r=el("div",undefined,"linkrow");r.append(link(url,label),el("p",info,"muted"));if(safeURL(url))r.title=url;s.append(r)}
function openDetail(f,pan){
 selectedId=f.facility_id;$("detailTitle").textContent=f.name;$("detailSub").textContent=types[f.facility_type]+"｜"+f.prefecture;
 const body=$("detailBody");body.replaceChildren();
 let s=section(body,"施設情報");s.append(labelState(state(f)));if(previousPositiveDate(f)!==null)para(s,"募集記載の確認日（JST）",date(previousPositiveDate(f)));para(s,"常勤医師数",Number.isInteger(f.full_time_doctors)?String(f.full_time_doctors)+"人":"不明");para(s,"非常勤医師数",Number.isInteger(f.part_time_doctors)?String(f.part_time_doctors)+"人":"不明");if(f.enrichment_confidence==="candidate")s.append(el("p","医師数は施設照合候補の値です。原資料を確認してください。","notice"));para(s,"住所",f.address);para(s,"電話",f.phone);const meta=el("details");meta.append(el("summary","情報の出典・調査履歴"));para(meta,"電話情報の出典日",f.phone_source_date);para(meta,"施設データ基準日",f.source_snapshot);para(meta,"最終探索日時（JST）",date(f.last_checked_at));para(meta,"探索状態",discoveryLabels[f.discovery_status]||f.discovery_status);s.append(meta);
 s=section(body,"診療科・診療機能");para(s,"標榜診療科",arr(f.specialty_labels).join("、"));para(s,"診療機能の関連記載",arr(f.function_candidate_keys).map(k=>functions[k]||k).join("、"));s.append(el("p","診療機能の実施有無は未確認。施設の診療科は求人の募集診療科とは別です。","notice"));if(f.unresolved_labels.length)para(s,"要確認の原文",f.unresolved_labels.join("／"));const raw=el("details");raw.append(el("summary","診療科情報の出典・原文"),el("p",f.raw_specialty_labels.join("／")||"なし","muted"));para(raw,"診療科情報の出典日",f.specialty_source_date);para(raw,"確認状態",qualityLabels[f.quality_status]||f.quality_status);s.append(raw);
 s=section(body,"公式HP・採用情報");
 const homes=new Set();
 if(f.name_matched_homepage_url){urlRow(s,"公式HP候補（施設名照合済み）",f.name_matched_homepage_url,"自動照合・独立した確認なし");homes.add(f.name_matched_homepage_url)}
 for(const [u,l] of [[f.hospital_homepage_candidate,"病院HP候補（帰属未確認）"],[f.website,"マスタ登録HP（未検証）"]])if(u&&!homes.has(u)){urlRow(s,l,u,"URL候補");homes.add(u)}
 if(!homes.size)s.append(el("p","公式HP未特定。施設名・住所から個別確認してください。","notice"));
 if(f.links.length){for(const r of f.links)urlRow(s,linkLabels[r.link_status]||"採用関連候補",r.url,"取得 "+date(r.observed_at)+" JST｜募集継続は公式ページで確認")}
 else s.append(el("p","採用ページは未特定です。求人がないという意味ではありません。","muted"));
 if(arr(f.source_inventory).length){const d=el("details");d.append(el("summary","追加の採用関連ページ（募集状況未確認）"));for(const r of f.source_inventory){const label=r.source_state==="verified_page"?"確認済み採用ページ":"採用候補";urlRow(d,label,r.url,"アクセス状態："+r.policy_state+"｜最終観測："+date(r.last_seen_at)+" JST")}s.append(d)}
 if(f.leads.length){const d=el("details");d.append(el("summary","未確認リンク・追加調査候補（"+nf(f.leads.length)+"件）"));for(const r of f.leads)urlRow(d,"未確認の調査候補",r.url,date(r.observed_at)+"｜"+r.reason);s.append(d)}
 s=section(body,"医師募集の記載");s.append(el("p","表示は前回の公式ページ確認時点です。現在の募集・空き枠は公式ページでご確認ください。","notice"));
 const js=f.jobs.slice().sort((a,b)=>(positiveDate(b)??0)-(positiveDate(a)??0));
 if(!js.length)s.append(el("p","医師募集の根拠は未取得。","muted"));
 for(const j of js){const d=el("details");if(isRecentPositive(j))d.open=true;const matchLabel=lastFilter&&(lastFilter.employment||lastFilter.jobSpec||lastFilter.days.length||lastFilter.recentOnly)? "｜条件："+({match:"一致記載",unknown:"要確認",mismatch:"不一致"}[jobMatch(j,lastFilter)]):"";d.append(el("summary",(jobLabels[jobState(j)]||"要確認")+matchLabel+"｜"+(j.anchor||"医師募集")),el("p","公式ページの確認日："+date(j.observed_at)+" JST","muted"),link(j.url,"出典ページを開く"));if(j.status_quote)d.append(el("p",j.status_quote,"quote"));for(const [k,label] of Object.entries(fieldLabels)){const vals=arr(j.fields?.[k]);if(!vals.length)continue;d.append(el("p",label));for(const v of vals){d.append(el("p",String(v.value||"")+"｜根拠："+String(v.quote||"未確認"),"quote"))}}for(const q of arr(j.agency_refusal_quotes))d.append(el("p","紹介会社に関する記載（原文確認）："+(typeof q==="string"?q:JSON.stringify(q)),"quote"));s.append(d)}
 $("detail").classList.add("open");$("detail").setAttribute("aria-hidden","false");$("detail").scrollTop=0;$("closeDetail").focus();
 if(pan&&map&&validCoord(f)&&(!mobile.matches||currentView==="map"))map.setView([f.latitude,f.longitude],Math.max(15,map.getZoom()));renderList();
}
function closeDetail(){$("detail").classList.remove("open");$("detail").setAttribute("aria-hidden","true");selectedId=null;renderList()}
function reset(){
 $("keyword").value="";$("specialtyFind").value="";$("stationFind").value="";$("stationSelect").value="";$("stationRadius").value="5";$("unknownDistance").checked=false;$("partMin").value="";$("fullMin").value="";$("unknownStaff").checked=true;$("candidateStaff").checked=true;stationOptions();for(const id of ["pref","types","states"])for(const e of $(id).querySelectorAll("input"))e.checked=true;
 groupSelection.clear();serviceSelection.clear();draftGroups.clear();draftServices.clear();draftRaw.clear();for(const o of $("specialties").options){o.selected=false;o.hidden=false}
 for(const id of ["function","jobEmployment","jobSpecialty"])$(id).value="";
 for(const o of $("jobDay").options)o.selected=false;
 $("unknownSpec").checked=false;$("unknownJob").checked=true;
 for(const id of ["hasLinks","viewport","jobRecent"])$(id).checked=false;
 $("sort").value="state";closeDetail();applyFilters();fit();
}
function setupMap(){
 if(typeof L==="undefined"){$("map").append(el("p","地図ライブラリを読み込めません。施設一覧は利用できます。","fallback"));$("fit").disabled=true;$("tiles").disabled=true;return}
 map=L.map("map",{preferCanvas:true,minZoom:6,maxZoom:18,zoomControl:true}).setView([35.70,139.72],9);
 layer=L.layerGroup().addTo(map);
 // The public V5.0 shell restores the original V1.2 minimal vector basemap.
 // Private legacy previews without vector assets retain a pale GSI fallback.
 if(window.MediscopeSimpleMap){
   try{tiles=window.MediscopeSimpleMap.create()}
   catch(e){tiles=null;tilesOn=false}
 }else if(!document.getElementById("loginPanel")){
   tiles=L.tileLayer("https://cyberjapandata.gsi.go.jp/xyz/pale/{z}/{x}/{y}.png",{minZoom:6,maxZoom:18,maxNativeZoom:18,noWrap:true,attribution:'<a href="https://maps.gsi.go.jp/development/ichiran.html" target="_blank" rel="noopener noreferrer">地理院タイル</a>'});
 }
 if(tilesOn&&tiles)try{tiles.addTo(map)}catch(e){if(map.hasLayer(tiles))try{map.removeLayer(tiles)}catch{};tilesOn=false}
 if(!tiles)tilesOn=false;
 $("tiles").disabled=!tiles;
 $("tiles").textContent=tilesOn?"背景地図 OFF":"背景地図 ON";
 if(!tiles)$("tiles").title="背景地図を利用できません。施設検索とCSVは利用できます。";
 map.on("moveend zoomend",()=>{drawMap();if($("viewport").checked){pageNo=0;renderList()}});
}
$("reset").addEventListener("click",reset);$("fit").addEventListener("click",fit);
 $("tiles").addEventListener("click",()=>{if(!map||!tiles)return;tilesOn=!tilesOn;try{if(tilesOn)tiles.addTo(map);else map.removeLayer(tiles)}catch(e){if(map.hasLayer(tiles))try{map.removeLayer(tiles)}catch{};tilesOn=false}$("tiles").textContent=tilesOn?"背景地図 OFF":"背景地図 ON"});
$("prev").addEventListener("click",()=>{pageNo--;renderList()});$("next").addEventListener("click",()=>{pageNo++;renderList()});
$("viewport").addEventListener("change",()=>{pageNo=0;renderList()});$("sort").addEventListener("change",()=>{pageNo=0;renderList()});
$("clearCluster").addEventListener("click",()=>{clusterIDs=null;pageNo=0;renderList()});$("closeDetail").addEventListener("click",closeDetail);
document.addEventListener("keydown",e=>{if(e.key==="Escape")closeDetail()});
let timer; $("keyword").addEventListener("input",()=>{clearTimeout(timer);timer=setTimeout(()=>{timer=null;applyFilters()},160)});
$("exportCsv").addEventListener("click",exportCSV);
$("specialtyFind").addEventListener("input",syncDraft);
for(const id of ["partMin","fullMin","unknownStaff","candidateStaff","stationSelect","stationRadius","unknownDistance","pref","types","states","specialties","unknownSpec","function","hasLinks","jobEmployment","jobSpecialty","jobDay","unknownJob","jobRecent"])$(id).addEventListener("change",applyFilters);
setupMap();applyFilters();window.MEDISCOPE_APP_READY="5.3";
if(TEST){
 try{
   const assert=(ok,msg)=>{if(!ok)throw new Error(msg)};
   assert(Math.abs(haversineKm(0,0,0,1)-111.195)<0.01&&haversineKm(35,139,35,139)===0,"station haversine");
   assert(facilities.length===25997&&byId.size===25997,"all facilities");
   assert(filtered.length===25997,"default scope");
   assert(facilities.filter(validCoord).length===25330,"coords");
   assert($("list").children.length===50,"pagination");
   assert(map&&layer.getLayers().length>0,"map markers");
   const pref=$("pref").querySelectorAll("input");for(const p of pref)p.checked=p.value==="神奈川県";
   for(const t of $("types").querySelectorAll("input"))t.checked=t.value==="clinic";
   for(const o of $("specialties").options)o.selected=o.value==="消化器内科";
   $("unknownSpec").checked=false;applyFilters();assert(filtered.length===798,"pref/type/specialty combined");
   assert(visible.length===798&&$("list").children.length===50&&$("exportCsv").textContent.includes("798"),"CSV all filtered pages");
   const csv=buildCSV(visible);assert(csv.charCodeAt(0)===0xFEFF&&csv.includes(csvCell(visible[797].f.facility_id))&&csv.includes(csvCell("電話番号")),"CSV data and BOM");
   assert(csvCell("a,b\"c")==='"a,b""c"'&&csvCell("=1+1")==='"\'=1+1"'&&csvCell("045-123-4567")==='"045-123-4567"'&&csvCell(null)==='""',"CSV escaping and empty phone");
   assert(filtered.every(x=>x.f.prefecture==="神奈川県"&&x.f.facility_type==="clinic"&&x.f.specialty_labels.includes("消化器内科")),"scope");
   openDetail(filtered[0].f,false);assert($("detail").classList.contains("open")&&$("detailTitle").textContent===filtered[0].f.name,"detail");
   assert(!safeURL("javascript:alert(1)")&&!safeURL("https://u:p@example.com"),"unsafe URLs");
   const a={employment_labels:["非常勤"],weekday_labels:["月曜"],job_specialty_labels:[]},b={employment_labels:["常勤"],weekday_labels:["土曜"],job_specialty_labels:[]},q={employment:"非常勤",days:["土曜"],jobSpec:"",recentOnly:false};
   assert(jobMatch(a,q)==="mismatch"&&jobMatch(b,q)==="mismatch","no cross-block inference");
   reset();assert(filtered.length===25997,"reset");
   if(mobile.matches)setView("filters");
   $("openSpecialty").click();assert($("specialtyDialog").open,"V52 dialog opens");
   const touch=Array.from($("specialtyPicker").querySelectorAll("input")).find(x=>x.value==="消化器内科");
   touch.click();assert(draftGroups.has("消化器内科")&&groupSelection.has("消化器内科")&&filtered.length===4721&&$("liveSpecCount").textContent===nf(4721)&&exportRows().length===4721,"V53 instant group filter and modal count");
   $("specialtyFind").value="胃腸内科";syncDraft();assert(!touch.closest("label").hidden,"V52 aliases search");
   $("specialtyFind").value="消化器";syncDraft();assert(Array.from($("specialtyPicker").querySelectorAll(".spec-options label")).some(x=>x.hidden),"V52 search filters options");
   $("applySpecialty").click();assert(!$("specialtyDialog").open&&groupSelection.has("消化器内科")&&filtered.length===4721,"V53 close retains live filters");
   $("openSpecialty").click();$("clearSpecs").click();assert(filtered.length===25997&&$("liveSpecCount").textContent===nf(25997),"V53 clear immediately");$("cancelSpecialty").click();assert(!groupSelection.size&&filtered.length===25997,"V53 close keeps cleared filters");
   $("openSpecialty").click();$("clearSpecs").click();$("applySpecialty").click();assert(filtered.length===25997,"V52 clear applies");
   if(mobile.matches)setView("map");
   if(new URLSearchParams(location.search).get("mobile")==="1"){assert(mobile.matches,"mobile viewport");$("tabFilters").click();assert(document.body.dataset.view==="filters"&&getComputedStyle(document.querySelector(".map-area")).display==="none","mobile filter tab");$("showResults").click();assert(document.body.dataset.view==="results"&&getComputedStyle($("exportCsv")).display!=="none","mobile list CSV");$("tabMap").click();assert(document.body.dataset.view==="map"&&map.getSize().x>0,"mobile map resize");assert(document.documentElement.scrollWidth<=innerWidth+1,"mobile no horizontal overflow")}
   const missing=facilities.find(f=>!validCoord(f));openDetail(missing,false);assert(!$("detailBody").textContent.includes("座標未取得")&&$("detailTitle").textContent===missing.name,"missing coordinate facility retained without exposing coordinates");closeDetail();
   if(new URLSearchParams(location.search).get("v50")==="1"){
     assert(data.meta.staff_data_loaded&&data.meta.entity_data_loaded,"V50 enriched data required");
     assert(stationRows.length===2422&&stationById.size===2422,"V50 station master");
     assert(facilities.filter(f=>f.enrichment_confidence==="exact").length===14521&&facilities.filter(f=>f.enrichment_confidence==="candidate").length===8593,"V50 linkage coverage");
     assert(facilities.filter(f=>Number.isInteger(f.part_time_doctors)&&f.part_time_doctors>=1).length===11402,"V50 staffing coverage");
     assert(facilities.reduce((n,f)=>n+arr(f.source_inventory).length,0)===5619,"V50 source inventory");
     reset();
     $("stationFind").value="東神奈川駅";$("stationFind").dispatchEvent(new Event("input"));
     const station=stationRows.find(s=>s.name==="東神奈川");
     assert(station&&Array.from($("stationSelect").options).some(o=>o.value===String(station.id)),"V50 station suffix search");
     for(const p of $("pref").querySelectorAll("input"))p.checked=p.value==="神奈川県";
     for(const t of $("types").querySelectorAll("input"))t.checked=t.value==="clinic";
     $("stationSelect").value=String(station.id);$("stationRadius").value="5";$("unknownDistance").checked=false;
     $("stationSelect").dispatchEvent(new Event("change"));assert(filtered.length===657,"V50 5km clinic count");
     const radiusCounts=[];
     for(const radius of [5,10,20,30]){
       $("stationRadius").value=String(radius);
       assert($("stationRadius").value===String(radius),"V51 radius option "+radius);
       $("stationRadius").dispatchEvent(new Event("change"));
       const expected=facilities.filter(f=>f.prefecture==="神奈川県"&&f.facility_type==="clinic"&&validCoord(f)&&haversineKm(station.lat,station.lon,f.latitude,f.longitude)<=radius);
       const actualIds=new Set(filtered.map(x=>x.f.facility_id));
       assert(actualIds.size===expected.length&&expected.every(f=>actualIds.has(f.facility_id)),"V51 "+radius+"km filter completeness");
       assert(filtered.every(x=>x.km<=radius&&x.radius===radius),"V51 "+radius+"km boundary");
       assert(exportRows().length===expected.length,"V51 "+radius+"km CSV scope");
       radiusCounts.push(expected.length);
     }
     assert(radiusCounts[3]>radiusCounts[2]&&radiusCounts[2]>radiusCounts[1]&&radiusCounts[1]>radiusCounts[0],"V51 expanding radius");
     $("stationRadius").value="5";$("stationRadius").dispatchEvent(new Event("change"));
     assert(filtered.length===657,"V51 restored 5km");

     $("partMin").value="1";$("unknownStaff").checked=false;$("partMin").dispatchEvent(new Event("change"));
     assert(filtered.length===305,"V50 part time count");
     assert(filtered.filter(x=>arr(x.f.source_inventory).length).length===47,"V50 known inventory subset");
     $("candidateStaff").checked=false;$("candidateStaff").dispatchEvent(new Event("change"));
     assert(filtered.length===163,"V50 exact staff count");
     $("candidateStaff").checked=true;$("candidateStaff").dispatchEvent(new Event("change"));
     $("sort").value="distance";$("sort").dispatchEvent(new Event("change"));
     const rows=sortResults(exportRows());
     assert(rows.length===305&&rows.every((x,i)=>x.km<=5&&(!i||rows[i-1].km<=x.km)),"V50 sorted full export");
     clusterIDs=new Set([rows[0].f.facility_id]);renderList();
     assert(visible.length===1&&exportRows().length===305&&$("exportCsv").textContent.includes("305"),"V50 cluster does not restrict CSV");
     const captured=buildCSV(sortResults(exportRows()));
     assert(captured.charCodeAt(0)===0xFEFF&&captured.includes(csvCell(rows[304].f.facility_id))&&csvValues(rows[0]).length===csvHeaders.length,"V50 CSV fields and complete scope");
     assert(!$("entityName")&&!$("unknownEntity"),"V51 no operator filter");
     assert(!Array.from($("stationSelect").options).some(o=>/\d{2}\.\d{3},\d{3}\.\d{3}/.test(o.textContent)),"V51 no coordinates in station options");
     const primary=getComputedStyle($("exportCsv"));assert(primary.backgroundColor==="rgb(7, 106, 112)"&&primary.color==="rgb(255, 255, 255)","V51 CSV contrast");
     assert($("activeFilters").textContent.includes("東神奈川")&&$("activeFilters").textContent.includes("非常勤"),"V51 filter summary");
     reset();assert(filtered.length===25997,"V50 reset");
     assert(specialties.length===160&&knownRawLabels.size===160&&specialties.every(x=>knownRawLabels.has(x)),"V52 full source mapping");
     assert(Object.keys(specialtyGroups).length===51&&Object.keys(serviceGroups).length===4,"V52 category count");
     const expectedGroups={"一般内科":14782,"消化器内科":4721,"循環器内科":3907,"呼吸器内科":2368,"糖尿病内科":1782,"内分泌・代謝内科":1051,"腎臓内科":818,"脳神経内科":1394,"血液内科":317,"腫瘍内科":156,"心療内科":1847,"老年内科":255,"膠原病内科":11,"感染症内科":252,"漢方内科":381,"その他内科":123,"一般外科":3122,"消化器外科":593,"整形外科":3811,"脳神経外科":1133,"心臓血管外科":352,"呼吸器外科":275,"乳腺外科":583,"形成外科":1195,"美容外科":687,"肛門外科":902,"小児外科":179,"血管外科":149,"その他外科":98,"精神科":2888,"小児科":5033,"小児神経科":18,"皮膚科":4797,"美容皮膚科":1308,"泌尿器科":1813,"産婦人科・産科":1118,"婦人科":1744,"眼科":2694,"耳鼻咽喉科":1980,"リハビリテーション科":3143,"麻酔科":884,"放射線科":999,"病理診断科":236,"総合診療科":14,"救急科":292,"緩和ケア科":321,"リウマチ科":1258,"アレルギー科":2646,"ペインクリニック":264,"臨床検査科":103,"その他専門科":305};
     const baseCriteria=criteria();
     for(const [label,n] of Object.entries(expectedGroups)){
       const result=facilities.filter(f=>match(f,{...baseCriteria,specs:specialtyGroups[label]}));
       assert(result.length===n,"V52 group "+label+" expected "+n+" actual "+result.length);
     }
     const expectedServices={dialysis_related:503,endoscopy_related:606,home_visit_named:16,health_check_named:16};
     for(const [key,n] of Object.entries(expectedServices)){
       const result=facilities.filter(f=>match(f,{...baseCriteria,serviceKeys:[key]}));
       assert(result.length===n,"V52 service "+key+" expected "+n+" actual "+result.length);
     }
     assert(!matchesService({specialty_labels:["腎臓内科","泌尿器科"],function_candidate_keys:[]},"dialysis_related"),"V52 no dialysis inference");
     assert(!matchesService({specialty_labels:["消化器内科","胃腸内科"],function_candidate_keys:[]},"endoscopy_related"),"V52 no endoscopy inference");
     const both=facilities.filter(f=>match(f,{...baseCriteria,specs:specialtyGroups["消化器内科"],serviceKeys:["endoscopy_related"]}));
     assert(both.length===586,"V52 specialty AND service");
     const coverage=facilities.filter(f=>Object.values(specialtyGroups).some(raw=>has(f.specialty_labels,raw))||Object.keys(serviceGroups).some(k=>matchesService(f,k))).length;
     assert(coverage===25904,"V52 medical coverage");
     if(mobile.matches)setView("filters");
     $("openSpecialty").click();
     const dlg=$("specialtyDialog").getBoundingClientRect();assert(dlg.width<=innerWidth&&dlg.height<=innerHeight,"V52 modal viewport");
     const all=pickerGroups[0].all;all.click();assert(draftGroups.size===16,"V52 whole group selection");all.click();assert(draftGroups.size===0,"V52 whole group deselect");
     const service=Array.from($("functionPicker").querySelectorAll("input")).find(x=>x.value==="dialysis_related");service.click();assert(filtered.length===503&&exportRows().length===503&&$("liveSpecCount").textContent===nf(503),"V53 instant standard service CSV");
     $("applySpecialty").click();
     $("openSpecialty").click();$("expandedSpec").click();assert(filtered.length===25997&&filtered.filter(x=>x.func==="unknown").length===25494&&$("liveSpecCount").textContent===nf(25997),"V53 expanded service instant count");$("applySpecialty").click();
     reset();if(mobile.matches)setView("map");
     assert(filtered.length===25997&&!$("unknownSpec").checked&&!groupSelection.size&&!serviceSelection.size,"V52 final reset");
     document.body.append(el("div","MEDISCOPE_V52_GROUPS_PASS"));
     document.body.append(el("div","MEDISCOPE_V53_LIVE_PASS"));

     document.body.append(el("div","MEDISCOPE_V50_BROWSER_TEST_PASS"));
   }
   document.body.append(el("div","MEDISCOPE_BROWSER_TEST_PASS"));
 }catch(e){document.body.append(el("div","MEDISCOPE_BROWSER_TEST_FAIL "+e.message));console.error(e)}
}
