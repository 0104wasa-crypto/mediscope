"""V1.3 experimental structured HTML evidence. No external AI or network calls."""
import re
import unicodedata
from html.parser import HTMLParser
from datetime import date
import discover
import hospital_review as h
import hospital_live_review as live

def norm(s):
    return unicodedata.normalize("NFKC",s or "").strip()

def compact(s):
    return re.sub(r"\s+","",norm(s))

def address_key(s):
    s=compact(s)
    s=re.sub(r"(?<=\d)(?:丁目|番地|番|号)(?=\d)","-",s)
    s=re.sub(r"(?<=\d)(?:丁目|番地|番|号)","",s)
    return re.sub(r"[-‐‑‒–—―−ーｰ]","-",s)

PHONE=re.compile(r"(?<!\d)0\d{1,4}[-‐‑‒–—―−ー ()]{0,3}\d{1,4}[-‐‑‒–—―−ー ()]{0,3}\d{4}(?!\d)")
def phones(text):
    return {re.sub(r"\D","",m.group()) for m in PHONE.finditer(norm(text))}

def identity(f,page):
    target=re.sub(r"\D","",norm(f.get("phone")))
    addr=address_key(f.get("address"))
    # Master address must have a numeric street number; avoid city-only matches.
    usable=bool(len(addr)>=10 and re.search(r"\d",addr))
    def match(text):
        return dict(name=bool(live.name_match(f["name"],text)),
                    phone=bool(len(target) in (10,11) and target in phones(text)),
                    address=bool(usable and addr in address_key(text)))
    body=match(page.body_text)
    all_=match(page.all_text)
    return {"body":body,"whole_page":all_,
            "homepage_candidate":all_["name"] or (all_["phone"] and all_["address"]),
            "job_scope":"body_identity_candidate" if body["name"] and (body["phone"] or body["address"]) else "requires_facility_specific_review"}

class Structure(HTMLParser):
    """Keep heading, table row/cell, list and definition-list boundaries.
    Content is extracted only from visible body-like elements. Links alone
    are navigation leads, not job evidence. Bounded by existing HTTP byte cap."""
    SKIP={"script","style","noscript","template","header","footer","nav","aside","head"}
    VOID={"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}
    BLOCK={"p","div","section","article","main","li","dt","dd","h1","h2","h3","h4","h5","h6","tr","td","th","table","br","ul","ol","dl","hr"}
    def __init__(self,html):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.parts=[];self.units=[];self.row=None;self.cell=None;self.heading=None
        self.truncated=False
        self.feed(html);self.close();self.flush()
        if self.row is not None: self.finish_row()
    def hidden(self):
        return any(x[1] for x in self.stack)
    def linked(self):
        return any(x[0]=="a" for x in self.stack)
    def emit(self,kind,text="",**extra):
        text=re.sub(r"\s+"," ",text).strip()
        if not text and kind!="table_row": return
        if len(self.units)>=12000: self.truncated=True; return
        if len(text)>12000: self.truncated=True
        self.units.append(dict(kind=kind,text=text[:12000],**extra))
    def flush(self):
        if not self.parts: return
        text="".join(x[0] for x in self.parts)
        link_only=not any(t.strip() and not a for t,a in self.parts)
        self.parts=[]
        if text.strip():
            if self.row is not None and self.cell is not None: self.cell["parts"].append((text,link_only))
            elif self.heading is not None: self.heading["parts"].append((text,link_only))
            elif not link_only: self.emit("text",text)
    def finish_cell(self):
        if self.cell is None: return
        self.flush()
        c=self.cell;self.cell=None
        txt=re.sub(r"\s+"," "," ".join(t for t,_ in c["parts"])).strip()
        if len(txt)>12000: self.truncated=True
        if self.row is not None:
            self.row.append(dict(tag=c["tag"],text=txt[:12000],rowspan=c["rowspan"],colspan=c["colspan"],
                                 link_only=not any(t.strip() and not a for t,a in c["parts"])))
    def finish_row(self):
        self.finish_cell()
        cells=self.row;self.row=None
        if cells and any(c["text"] and not c["link_only"] for c in cells):
            self.emit("table_row"," | ".join(c["text"] for c in cells),cells=cells)
    def finish_heading(self):
        self.flush()
        v=self.heading;self.heading=None
        if v and any(t.strip() and not a for t,a in v["parts"]):
            self.emit("heading"," ".join(t for t,_ in v["parts"]),level=v["level"])
    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        was=self.hidden()
        hide=tag in self.SKIP or "hidden" in attrs or attrs.get("aria-hidden")=="true" or bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden",attrs.get("style") or "",re.I))
        if not was and (tag in self.BLOCK or hide): self.flush()
        if tag not in self.VOID: self.stack.append((tag,hide))
        if was or hide: return
        if tag=="tr":
            if self.row is not None: self.finish_row()
            self.row=[]
        if tag in ("td","th") and self.row is not None:
            self.finish_cell()
            def span(k):
                try:return max(1,min(100,int(attrs.get(k,"1"))))
                except (TypeError,ValueError):return 1
            self.cell=dict(tag=tag,parts=[],rowspan=span("rowspan"),colspan=span("colspan"))
        if re.fullmatch(r"h[1-6]",tag):
            if self.heading is not None: self.finish_heading()
            self.heading=dict(level=int(tag[1]),parts=[])
    def handle_startendtag(self,tag,attrs):
        self.handle_starttag(tag,attrs)
        if tag not in self.VOID: self.handle_endtag(tag)
    def handle_endtag(self,tag):
        if not self.hidden():
            if tag in self.BLOCK: self.flush()
            if tag in ("td","th"):self.finish_cell()
            if tag=="tr" and self.row is not None:self.finish_row()
            if re.fullmatch(r"h[1-6]",tag) and self.heading is not None:self.finish_heading()
        if tag not in self.VOID:
            for i in range(len(self.stack)-1,-1,-1):
                if self.stack[i][0]==tag:
                    del self.stack[i:];break
    def handle_data(self,text):
        if not self.hidden():self.parts.append((text,self.linked()))

class StructuredPage(discover.Page):
    def __init__(self,html):
        super().__init__(html)
        self.structure=Structure(html)
    @property
    def body_text(self):
        return "\n".join(u["text"] for u in self.structure.units)

PHYS=re.compile(r"医師|ドクター|医員|診察医|読影医")
EXCLUDED=re.compile(r"歯科医師|研修医師?|初期研修|専攻医|医師事務|医師補助|ドクター補助|医師の指示")
OTHER=re.compile(r"看護師|准看護師|医療事務|事務スタッフ|薬剤師|受付スタッフ|理学療法士|作業療法士|臨床検査技師|臨床工学技士|放射線技師|介護職")
HIRING=re.compile(r"募集|求人|採用|応募|エントリー|recruit|career",re.I)
PROFILE=re.compile(r"医師紹介|ドクター紹介|医師一覧|スタッフ紹介|院長紹介|担当医|外来担当表|診療体制")
CLOSE=re.compile(r"募集.{0,12}(?:終了|休止|停止|締切|締め切|していません|しておりません|行っておりません|ありません|なし)|受付終了|充足|定員に達|採用予定なし")
POS=re.compile(r"募集中|募集(?:を行って)?(?:しています|しております|いたします|します)|随時募集|随時受付")
FIELDS=re.compile(r"募集職種|募集科目|募集診療科|勤務地|勤務場所|勤務時間|勤務曜日|給与|報酬|年俸|応募資格|応募方法|雇用形態|募集人数|採用人数|勤務条件")
ROLE_FIELD=re.compile(r"^(?:募集職種|募集対象|職種|募集人員)(?:[：:]|$)")
def role(text):
    s=norm(text)
    phys=bool(PHYS.search(EXCLUDED.sub("",s)))
    other=bool(OTHER.search(s) or EXCLUDED.search(s))
    return "mixed" if phys and other else "physician" if phys else "other" if other else "unknown"

def assess_section(section,checked):
    texts=[u["text"] for u in section["units"]]
    lines=[section["heading"]]+texts
    s="\n".join(lines)
    fields=[]
    for u in section["units"]:
        if u["kind"]=="table_row" and len(u["cells"])>=2:
            label=u["cells"][0]["text"]
            if FIELDS.search(label):
                fields.append({"label":label,"values":[c["text"] for c in u["cells"][1:]],"quote":u["text"],
                               "spans":[[c["rowspan"],c["colspan"]] for c in u["cells"]]})
    closure=[q for q in lines if CLOSE.search(norm(q))]
    positives=[q for q in lines if POS.search(norm(q)) and not CLOSE.search(norm(q))]
    historical=[]
    for q in lines:
        # Only explicit old recruitment-as-of dates or expired deadline rows,
        # not founding dates or training history.
        if not re.search(r"現在|時点|掲載日|募集期間|応募期限|締切|締め切",q):continue
        for y,m,d in re.findall(r"(20\d{2})[年/.-](\d{1,2})[月/.-](\d{1,2})",norm(q)):
            try:
                when=date(int(y),int(m),int(d))
            except ValueError:continue
            if when<checked.date() and (re.search(r"期限|締切|締め切",q) or (checked.date()-when).days>365):historical.append(q)
        if re.search(r"現在|時点|掲載日",q) and any(int(y)<checked.year-1 for y in re.findall(r"(20\d{2})年",norm(q))):historical.append(q)
    distinct_fields=len({f["label"] for f in fields})
    status=("mixed_status" if (closure or historical) and positives else "closed_or_historical" if closure or historical else
            "positive_wording_unverified" if positives else "detailed_requirements_unverified" if distinct_fields>=2 else "role_lead_unverified")
    return dict(heading=section["heading"],role=section["role"],status=status,fields=fields,closure_quotes=list(dict.fromkeys(closure)),
                positive_quotes=positives,historical_quotes=list(dict.fromkeys(historical)),units=section["units"])

def analyze(page,f,checked):
    units=page.structure.units
    ident=identity(f,page)
    # A profile heading without job context is not a recruitment heading.
    recruitment_context=any(u["kind"]=="heading" and HIRING.search(u["text"]) and not PROFILE.search(u["text"]) for u in units)
    sections=[];current=None;context=False
    def finish():
        nonlocal current
        if current is not None:
            sections.append(assess_section(current,checked));current=None
    for u in units:
        t=u["text"];r=role(t)
        if u["kind"]=="heading":
            if PROFILE.search(t):
                finish();context=False;continue
            if HIRING.search(t):context=True
            # Role-only heading is valid only below a hiring heading.
            if r!="unknown" and (HIRING.search(t) or context):
                finish();current=dict(heading=t,role=r,units=[]);continue
            # Generic new headings are boundaries unless clearly job conditions.
            if current and not FIELDS.search(t):finish()
        if u["kind"]=="table_row" and u["cells"]:
            first=u["cells"][0]["text"]
            r=role(" ".join(c["text"] for c in u["cells"][1:])) if ROLE_FIELD.search(norm(first)) else role(first)
            if r!="unknown" and (context or recruitment_context or ROLE_FIELD.search(norm(first))) and not PROFILE.search(t):
                finish();current=dict(heading=t,role=r,units=[u]);continue
        if current:
            if len(current["units"])<400:current["units"].append(u)
            else:page.structure.truncated=True
        elif r!="unknown" and HIRING.search(t) and not PROFILE.search(t) and (POS.search(t) or CLOSE.search(t)):
            sections.append(assess_section(dict(heading=t,role=r,units=[u]),checked))
    finish()
    return {"identity":ident,"sections":sections,"unit_count":len(units),"truncated":page.structure.truncated,
            "recruitment_context":recruitment_context,"verification":"experimental_not_employer_confirmed"}
