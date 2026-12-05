"""Offline physician recruitment evidence and cross-page decision rules."""
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit, unquote

ROLE=re.compile(r"医師|診察医|読影医|救急医|常勤医|非常勤医")
EXCLUDE=re.compile(r"歯科医師|研修医|初期研修|専攻医|医師事務|医師補助")
RECRUIT=re.compile(r"採用|求人|募集|recruit|career",re.I)
PATH=re.compile(r"recruit|career|saiyou?|bosyu|boshu|kyujin|求人|採用|募集|rec[_-]",re.I)
PROFILE=re.compile(r"医師紹介|医師一覧|医師略歴|経歴|職歴|所属学会|医師資格|医師免許|医師との連携|医師しか採用|診療をしています|院長の他|専門医を目指|研修プログラム")
PROFILE_PATH=re.compile(r"(?:^|/)(?:dr[_-]?staff|staff|doctors?|profile|members?)(?:[./_-]|$)",re.I)
CLOSED=re.compile(r"充足|定員に達|募集(?:を|は)?(?:終了|停止|休止|締め切|締切)|募集(?:は)?(?:なし|ありません|していません|しておりません)|受付終了")
EXPLICIT=re.compile(r"医師(?:[（(][^）)\n]{1,30}[）)])?\s*(?:を|の)?\s*(?:募集中|募集(?:して|いたし|します|する|要項)|求人情報|採用情報|求人|募集)|募集職種\s*[:：| ]+\s*(?:常勤|非常勤)?医師|(?:診察医|読影医|救急医|常勤医|非常勤医).{0,12}(?:募集|採用)")
FIELDS=re.compile(r"募集職種|募集要項|募集科目|応募資格|勤務場所|勤務地|給与|勤務時間|雇用形態|応募方法|採用人数|募集人数|若干名|常勤|非常勤|当直|スポット")
STRONG=re.compile(r"募集中|募集しています|募集しております|募集します|随時募集|随時受付|募集要項|募集職種")
YEAR=re.compile(r"(?<!\d)(20\d{2})\s*(?:年度?|[./-]\d{1,2}[./-]\d{1,2})")
INQUIRY=re.compile(r"問い合わせ|お問い合わせ|ご連絡")
PATIENT=re.compile(r"初診|再診|休診|診療時間|受付時間|診察時間|外来担当|受付終了\s*[:：]?\s*\d|患者様|代診|診療受付")
OTHER_ROLE=re.compile(r"看護師|看護助手|保育士|保育補助|医療事務|介護職|薬剤師|臨床検査技師|歯科衛生士|理学療法士|作業療法士|放射線技師|事務職")
JOB_CLOSE=re.compile(r"充足|定員に達|募集(?:を|は)?(?:終了|停止|休止|締め切|締切)|募集(?:は)?(?:なし|ありません|していません|しておりません)|(?:応募|採用|求人|募集)受付終了")
JOB_STRONG=re.compile(r"募集中|募集しています|募集しております|募集します|随時募集|随時受付|募集職種\s*[:：| ]")
DETAIL_FIELDS=re.compile(r"募集科目|応募資格|勤務場所|勤務地|給与|勤務時間|雇用形態|応募方法|採用人数|募集人数|勤務日|待遇|診療科|常勤|非常勤|当直|スポット")
TRAINEE=re.compile(r"初期研修|臨床研修医|研修医|専攻医|後期研修|専門研修|研修プログラム|医師国家試験合格見込|マッチング")
GENERAL_JOB=re.compile(r"(?:常勤|非常勤|当直|スポット|中途)医師|(?:医師|診察医|読影医)を募集|医師募集要項")
def trainee_only(text,url=""):
    return bool(TRAINEE.search(text) or re.search(r"intern|resident|residency|kenshu|senkoui",unquote(urlsplit(url).path),re.I)) and not GENERAL_JOB.search(text)

def page_evidence(text,url="",today=None):
    year=(today or datetime.now(timezone.utc)).year
    path=unquote(urlsplit(url).path)
    recruit_path=bool(PATH.search(path))
    profile_path=bool(PROFILE_PATH.search(path)) and not recruit_path
    lines=[re.sub(r"\s+"," ",x).strip(" |") for x in text.splitlines() if x.strip(" |")]
    clean=[EXCLUDE.sub(" ",x) for x in lines]
    hits=[]
    role_section=None
    role_age=99
    for i,line in enumerate(clean):
        if TRAINEE.search(lines[i]) and not GENERAL_JOB.search(lines[i]):
            role_section="other"; role_age=0
            continue
        # Mixed-role navigation or concatenated cards are never proof of a physician opening.
        doctor=bool(ROLE.search(line))
        other=bool(OTHER_ROLE.search(line))
        explicit=bool(EXPLICIT.search(line))
        if PATIENT.search(line) and not explicit:
            continue
        if doctor and other and not re.search(r"医師(?:を|の)?(?:募集中|募集しています|募集しております)",line):
            role_section=None; role_age=99
            if recruit_path: hits.append(("review",line))
            continue
        if other and not doctor:
            role_section="other"; role_age=0
            continue
        if doctor and (explicit or re.fullmatch(r"(?:常勤|非常勤)?医師(?:[（(][^）)]{1,30}[）)])?",line) or re.search(r"募集職種",line)):
            role_section="doctor"; role_age=0
        else: role_age+=1
        scoped=doctor or (role_section=="doctor" and role_age<=5)
        if not scoped: continue
        if PROFILE.search(line) and not explicit: continue
        if profile_path and not explicit: continue
        if JOB_CLOSE.search(line) and (doctor or role_section=="doctor"):
            hits.append(("closed",line)); continue
        years=[int(x) for x in YEAR.findall(line)]
        if explicit and years and max(years)<year-1:
            hits.append(("historical",line)); continue
        # Only look ahead within the current role, not into nurse/other job sections.
        nearby=[line]
        for nxt in clean[i+1:i+4]:
            if OTHER_ROLE.search(nxt) or (ROLE.search(nxt) and not doctor): break
            nearby.append(nxt)
        window=" ".join(nearby)
        fields=set(DETAIL_FIELDS.findall(window))
        if INQUIRY.search(line) and not JOB_STRONG.search(line):
            hits.append(("review",line))
        elif explicit and (JOB_STRONG.search(line) or re.search(r"医師募集\s*(?:月|火|水|木|金|土|日)曜日",line)):
            hits.append(("active",line))
        elif recruit_path and scoped and len(fields)>=2 and not PROFILE.search(window):
            hits.append(("active",window))
        elif recruit_path and doctor and "|" in line and re.search(r"常勤|非常勤|当直",line) and any(RECRUIT.search(x) for x in clean[max(0,i-2):i+1]):
            hits.append(("active",line))
        elif explicit or (recruit_path and doctor):
            hits.append(("review",line))
    if trainee_only(text,url):
        hits=[(k,v) for k,v in hits if k not in {"active","review"}]
    kinds={k for k,_ in hits}
    if "closed" in kinds:
        kind="review" if "active" in kinds else "closed"
    elif "active" in kinds:
        kind="review" if "historical" in kinds else "active"
    elif "review" in kinds: kind="review"
    elif "historical" in kinds: kind="historical"
    else: kind="excluded"
    # Bounded context for later review, only relevant recruitment lines.
    context=[]
    for i,line in enumerate(lines):
        if ROLE.search(line) and (recruit_path or EXPLICIT.search(line)) and not PATIENT.search(line):
            for v in lines[max(0,i-1):i+4]:
                if v not in context: context.append(v)
    return {"page_decision":kind,"signals":[{"type":k,"text":t[:240]} for k,t in hits[:12]],"recruitment_page":bool(recruit_path or any(RECRUIT.search(x) for x in lines)),"physician_closure":"closed" in kinds,"review_context":"\n".join(context)[:2400]}

def physician_detail(url):
    path=unquote(urlsplit(url).path)
    return bool(PATH.search(path) and re.search(r"doctor|physician|医師|jokin|hijokin",path,re.I))

def integrate(pages,incomplete=False,critical_incomplete=False):
    active=[p for p in pages if p.get("page_decision")=="active"]
    closed=[p for p in pages if p.get("physician_closure")]
    review=[p for p in pages if p.get("page_decision")=="review"]
    # A specific closure must never be overridden by a generic recruiting index.
    if closed:
        return {"decision":"needs_review" if active else "excluded","reason":"closure_conflict" if active else "explicit_closure","review_type":"conflict" if active else None}
    if active:
        if any(p.get("scope")=="group_or_facility_unverified" for p in active):
            return {"decision":"needs_review","reason":"group_scope","review_type":"promising"}
        if critical_incomplete:
            return {"decision":"needs_review","reason":"physician_detail_unavailable","review_type":"promising"}
        return {"decision":"active_candidate","reason":"positive_job_evidence","review_type":None}
    if review:
        return {"decision":"needs_review","reason":"weak_physician_evidence","review_type":"promising" if any(physician_detail(p.get("url","")) for p in review) else "insufficient_evidence"}
    if incomplete or critical_incomplete:
        return {"decision":"needs_review","reason":"incomplete_discovery","review_type":"unavailable"}
    return {"decision":"excluded","reason":"no_current_physician_evidence_in_scope","review_type":None}

def classify_doctor(text,today=None,url=""):
    p=page_evidence(text,url,today)
    k=p["page_decision"]
    # Compatibility for historical callers and tests; active is still a candidate.
    mapping={"active":"doctor_candidate","review":"manual_review","closed":"historical_or_closed","historical":"historical_or_closed","excluded":"recruitment_candidate"}
    evidence=p["signals"][0]["text"] if p["signals"] else ""
    return mapping[k],evidence
