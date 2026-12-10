"""Rerank already observed HTML links; no new URL or authority."""
import re
from urllib.parse import urlsplit,unquote
from python_core_v33 import compact,role,employment
RECRUIT=re.compile(r'採用|求人|募集|recruit|career|saiyo|kyujin|employment',re.I)
PROFILE=re.compile(r'医師紹介|医師一覧|スタッフ紹介|担当医表|医師インタビュー|インタビューを見る|の詳細へ|(?:^|/)(?:about/doctor|doctor/profile|doctor/intro|doctor/interview|staff/doctor|doctor-list)(?:/|$)',re.I)
LOW=re.compile(r'福利厚生|教育体制|病院見学|職場見学|看護体験|院内案内|お知らせ|(?:^|/)(?:message|welfare|tour|education|interview|news)(?:/|\.|$)',re.I)
def rerank(edges):
 out=[]
 for e in edges:
  label=compact(e.get('link_label'));p=unquote(urlsplit(e['url']).path);text=label+' '+p
  x=dict(e);explicit=bool(RECRUIT.search(label) and role(label)) or bool(role(label) and employment(label) and RECRUIT.search(p))
  if not explicit and (PROFILE.search(text) or LOW.search(text)):
   x['score']=min(e['score'],1);x['v34_rank_reason']='background_demoted'
  elif explicit and e['score']>=65:
   x['score']=max(e['score'],110);x['v34_rank_reason']='explicit_physician_job'
  else:x['v34_rank_reason']='unchanged'
  out.append(x)
 return sorted(out,key=lambda e:(-e['score'],e['url'],e.get('link_label','')))
