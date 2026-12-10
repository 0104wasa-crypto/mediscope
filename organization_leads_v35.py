"""Organization-level navigation review index; never authorizes a request.
Only reviewed organization records + exact legal-entity prefixes. Do not infer
that the facility is in the portal, nor that a vacancy belongs to it.
"""
import re,unicodedata
from urllib.parse import urlsplit

def norm(s):return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(s or ''))).strip()
def legal_match(name,aliases):
 name=norm(name)
 return any(name.startswith(norm(a)+' ') for a in aliases if norm(a).startswith(('医療法人','社会医療法人','一般社団法人','公益財団法人','医療法人社団','医療法人財団')))
def valid_https(u):
 try:
  p=urlsplit(u);return p.scheme=='https' and bool(p.hostname) and not p.username and not p.password and p.port in (None,443) and not p.query and not p.fragment
 except ValueError:return False
def leads(facilities,registry):
 out=[]
 for r in registry:
  if not all(valid_https(r.get(k,'')) for k in ('organization_source','portal_root','membership_directory')) or not r.get('source_link_label') or not r.get('review_date'):continue
  for f in facilities:
   if not legal_match(f['name'],r['legal_name_aliases']):continue
   out.append({'organization_id':r['organization_id'],'facility_id':f['facility_id'],'facility_name':f['name'],'master_url':f['website'],'organization_source':r['organization_source'],'portal_root':r['portal_root'],'membership_directory':r['membership_directory'],'source_link_label':r['source_link_label'],'review_date':r['review_date'],'next_checks':['current robots and usage policy','explicit facility identity in portal (name and phone or address)','fresh actual observed facility/job links','job-level recruitment status and literal conditions'],'authorized_for_fetch':False,'verified_vacancy':False,'auto_publish':False})
 return out
