"""Admin-only live smoke check using a temporary synthetic ID, never a real email.
Creates one confirmed test identity via Auth Admin API; checks the existing RLS
gate and deletes the test identity in finally. No credentials printed.
"""
import json,os,secrets,uuid
from urllib.request import Request,build_opener
from urllib.error import HTTPError
from discover import NoRedirect,api

BASE="https://fwhzstchvkkjhqiyyfpj.supabase.co"
def request(path,key,token=None,body=None,method="GET"):
    headers={"apikey":key,"Content-Type":"application/json"}
    if token:headers["Authorization"]="Bearer "+token
    req=Request(BASE+path,headers=headers,data=json.dumps(body).encode() if body is not None else None,method=method)
    try:
        with build_opener(NoRedirect()).open(req,timeout=30) as res:
            raw=res.read()
            return res.status,json.loads(raw) if raw else None
    except HTTPError as e:
        e.close()
        return e.code,None

def main():
    if os.environ["SUPABASE_URL"].rstrip("/")!=BASE:raise RuntimeError("wrong project")
    admin=os.environ["SUPABASE_SERVICE_ROLE_KEY"]
    public=os.environ["SUPABASE_PUBLISHABLE_KEY"]
    admin_token=None if admin.startswith("sb_secret_") else admin
    login_id="test-"+uuid.uuid4().hex
    email=login_id+"@mediscope.invalid"
    password=secrets.token_urlsafe(36)
    user_id=None;token=None
    def get(path):
        status,result=request(path,public,token)
        if status!=200:raise RuntimeError("authenticated query failed")
        return result
    try:
        status,user=request("/auth/v1/admin/users",admin,admin_token,{"email":email,"password":password,"email_confirm":True},"POST")
        if status not in (200,201) or not isinstance(user,dict) or not user.get("id"):
            raise RuntimeError("test identity creation failed (HTTP "+str(status)+")")
        user_id=str(uuid.UUID(user["id"]))
        status,session=request("/auth/v1/token?grant_type=password",public,None,{"email":email,"password":password},"POST")
        if status!=200 or not session or not session.get("access_token"):raise RuntimeError("ID/password auth failed")
        token=session["access_token"]
        assert get("/rest/v1/trial_members_v10?select=enabled")==[],"uninvited membership"
        assert get("/rest/v1/trial_manifest_v10?select=id")==[],"uninvited manifest"
        assert get("/rest/v1/trial_chunks_v10?select=part&limit=1")==[],"uninvited payload"
        api("trial_members_v10",{"on_conflict":"user_id"},[{"user_id":user_id,"enabled":True}])
        assert get("/rest/v1/trial_members_v10?select=enabled")==[{"enabled":True}],"invited membership"
        manifests=get("/rest/v1/trial_manifest_v10?select=snapshot_id,total_parts,metadata")
        assert len(manifests)==1 and manifests[0]["metadata"]["facilities"]==25997,"active snapshot"
        parts=get("/rest/v1/trial_chunks_v10?select=part&order=part")
        assert [x["part"] for x in parts]==list(range(manifests[0]["total_parts"])),"active parts"
        api("trial_members_v10",{"on_conflict":"user_id"},[{"user_id":user_id,"enabled":False}])
        assert get("/rest/v1/trial_manifest_v10?select=id")==[],"revoked membership"
        assert get("/rest/v1/trial_chunks_v10?select=part&limit=1")==[],"revoked chunks"
        print("ID_AUTH_LIVE_PASS: temporary ID login, invite gate, 25997-facility snapshot, revocation",flush=True)
    finally:
        if user_id:
            # FK cascades membership. Explicitly deny first in case deletion fails.
            try:
                api("trial_members_v10",{"on_conflict":"user_id"},[{"user_id":user_id,"enabled":False}])
            finally:
                status,_=request("/auth/v1/admin/users/"+user_id,admin,admin_token,method="DELETE")
                if status not in (200,204):raise RuntimeError("temporary account cleanup failed; owner review required")
                print("ID_AUTH_TEMP_ACCOUNT_REMOVED",flush=True)

if __name__=="__main__":main()
