"""Detect unmistakable server error bodies returned as ordinary HTML.
Not a denial, not evidence of recruitment absence, and not a retry policy.
"""
import re,unicodedata
FATAL=re.compile(r"^(?:\s|[\ufeff])*Fatal error:\s*Uncaught (?:Error|Exception|TypeError|ParseError)\b",re.I)
WP_CRITICAL=re.compile(r"^(?:\s|[\ufeff])*(?:There has been a critical error on this website\.|このサイトで重大なエラーが発生しました。)",re.I)
def error_kind(text):
    s=unicodedata.normalize("NFKC",str(text or "")).strip()
    if FATAL.search(s) and re.search(r"Stack trace:|thrown in",s,re.I):return "upstream_application_error"
    if WP_CRITICAL.search(s) and len(s)<2000:return "upstream_application_error"
    return None
def diagnostics(observation):
    roots=[]
    for r in observation.get("roots",[]):
        result=r.get("result",{}); reason=result.get("reason","")
        leads=result.get("manual_leads",[])
        problems=[{"url":x.get("url"),"reason":x.get("reason")} for x in leads if x.get("reason")=="upstream_application_error"]
        if reason=="upstream_application_error" and not problems:
            problems=[{"url":r.get("root_url"),"reason":reason}]
        if problems:roots.append({"root_url":r.get("root_url"),"status":"unknown_upstream_error","affected_urls":problems})
    return {"facility_id":observation["facility"]["facility_id"],"upstream_error_roots":roots,"absence_proven":False}
