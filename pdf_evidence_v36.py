"""Evidence tiers for already captured official PDF documents. Review only."""
import re,hashlib,json
from python_core_v33 import compact,employment,blocked_text,TRAIN,OTHER
from pdf_title_v351 import extract
from pdf_review_v34 import BAD
from review_v34 import validate_document

WORKPLACE=re.compile(r'^(?:勤務地|勤務場所|勤務先|就業場所)[:：](.+)$')
CONTACT=re.compile(r'^(?:■)?(?:応募・)?(?:お問い合わせ先|問合せ先|問い合わせ先|連絡先|応募先)[:：](.+)$')
APPLICATION=re.compile(r'^(?:■)?応募方法[:：].{0,140}(?:お送りください|ご送付ください|ご応募ください|ご連絡ください)')
DIRECT=re.compile(r'^\(?紹介(?:会社|業者)等?を介さず、?直接ご応募いただける方を歓迎いたします。?\)?$|^\(紹介業者と通さず直接応募、歓迎いたします\)$')

def names(f):
    full=compact(f['name']);parts=f['name'].split();out={full}
    if len(parts)>1 and '法人' in parts[0] and len(compact(parts[-1]))>=4:out.add(compact(parts[-1]))
    return out

def address(s):
    return re.sub(r'[\s\-‐‑–—―ー−－,，.。]', '', compact(s))

def review_pdf(o,d):
    validate_document(o,d)
    f=o['facility'];new=extract(d)
    for r in new:r['name']=f['name']
    if len(d['pages'])!=1:return []
    lines=d['pages'][0]['lines'];texts=[compact(x) for x in lines];whole='\n'.join(texts)
    if any(blocked_text(x) for x in texts) or TRAIN.search(whole) or OTHER.search(whole):return []
    n=names(f);ad=address(f.get('address',''));ad=ad if len(ad)>=10 and re.search(r'\d',ad) else ''
    wp=[(i,m.group(1)) for i,t in enumerate(texts) if (m:=WORKPLACE.fullmatch(t))]
    target=[i for i,t in wp if t in n]
    contact=[i for i,t in enumerate(texts) if (m:=CONTACT.fullmatch(t)) and any(re.fullmatch(re.escape(x)+r'(?:総務部|人事部|採用担当|総務課|人事課|事務部|事務局|医師人事担当).*',m.group(1)) or m.group(1)==x for x in n)]
    contact_address=[j for i in contact for j in range(i,min(i+4,len(lines))) if ad and re.search(re.escape(ad)+r'(?!\d)',address(lines[j]))]
    # Contact identity alone cannot establish actual workplace. Require one exact workplace field plus same-page contact address.
    scope='explicit_workplace_contact_review' if len(wp)==len(target)==1 and contact_address else 'contact_identity_review' if contact_address and not wp else 'workplace_review'
    if wp and (len(wp)!=1 or len(target)!=1):return []
    # Retain application instructions as their own evidence tier; never equate them with a confirmed open vacancy.
    invites=[i for i,t in enumerate(texts) if APPLICATION.search(t) or DIRECT.fullmatch(t)]
    rows=[];seen=set()
    for r in d['candidates']+new:
        sp,em=r['specialty'],r['employment']
        if not sp or em not in ('常勤','非常勤') or len(employment(whole))!=1 or (sp,em) in seen:continue
        seen.add((sp,em));ri=r['line_index'];indices=sorted(set([ri]+[e['line_index'] for e in r.get('condition_evidence',[])]+target+contact+contact_address+invites))
        rows.append(dict(candidate_id=hashlib.sha256(json.dumps([r['candidate_id'],'v36'],ensure_ascii=False).encode()).hexdigest()[:24],parent_candidate_id=r['candidate_id'],facility_id=f['facility_id'],name=f['name'],url=d['url'],checked_at=d['checked_at'],pdf_sha256=d['pdf_sha256'],page=1,specialty=sp,employment=em,scope=scope,status='pdf_active_wording_review' if r['status']=='pdf_active_wording_review' else 'pdf_application_instruction_review' if invites else 'pdf_requirements_review',evidence=[dict(line_index=i,quote=lines[i]) for i in indices],workplace_line_indices=target,contact_line_indices=sorted(set(contact+contact_address)),application_line_indices=invites,verified_vacancy=False,auto_publish=False))
    return rows
