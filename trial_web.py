"""v1.0 static web shell + separately published private dataset.
Only the shell is suitable for public hosting. Never put a preview snapshot
or service-role key in web_public. No scheduled data refresh.
"""
import argparse,base64,gzip,hashlib,io,json,os,shutil,tarfile,uuid
from pathlib import Path
from datetime import datetime,timezone
from urllib.request import urlopen
from urllib.parse import quote, urlsplit
import map_export as m
import discover

ROOT=Path(__file__).resolve().parent
BASE="https://fwhzstchvkkjhqiyyfpj.supabase.co"
MANIFEST="trial_manifest_v10"
CHUNKS="trial_chunks_v10"
MEMBERS="trial_members_v10"

def make_chunks(data,snapshot_id,size=500):
    rows=data["facilities"]; chunks=[]
    for i in range(0,len(rows),size):
        compressed=gzip.compress(json.dumps(rows[i:i+size],ensure_ascii=False,separators=(",",":"),allow_nan=False).encode(),mtime=0)
        payload=base64.b64encode(compressed).decode("ascii")
        if len(payload)>1500000: raise ValueError("snapshot chunk too large")
        chunks.append(dict(snapshot_id=snapshot_id,part=len(chunks),payload=payload))
    if not 1<=len(chunks)<=200: raise ValueError("invalid chunk count")
    return chunks

def publish(api,data=None):
    if data is None: data=m.collect(api)
    data["meta"]["version"]="5.0" if data["meta"].get("staff_data_loaded") and data["meta"].get("stations") else "1.0"
    snapshot_id=str(uuid.uuid4())
    chunks=make_chunks(data,snapshot_id)
    for c in chunks:
        api(CHUNKS,{"on_conflict":"snapshot_id,part"},[c])
    # Read back each chunk before switching the single manifest pointer.
    for c in chunks:
        r=api(CHUNKS,{"select":"part,payload","snapshot_id":"eq."+snapshot_id,"part":"eq."+str(c["part"])})
        if r!=[{"part":c["part"],"payload":c["payload"]}]: raise RuntimeError("snapshot roundtrip mismatch")
    manifest=dict(id=1,snapshot_id=snapshot_id,total_parts=len(chunks),metadata=data["meta"],published_at=datetime.now(timezone.utc).isoformat())
    api(MANIFEST,{"on_conflict":"id"},[manifest])
    if api(MANIFEST,{"select":"snapshot_id,total_parts","id":"eq.1"})!=[{"snapshot_id":snapshot_id,"total_parts":len(chunks)}]: raise RuntimeError("manifest roundtrip mismatch")
    print("TRIAL_PUBLISHED",json.dumps(dict(parts=len(chunks),encoded_bytes=sum(len(c["payload"]) for c in chunks),metadata=data["meta"]),ensure_ascii=False),flush=True)
    # Old versions remain inaccessible through RLS. Explicit admin cleanup
    # can remove old chunks after active clients have finished.

def shell(template):
    if template.count("__MEDISCOPE_DATA__")!=1: raise RuntimeError("unexpected map template")
    template=template.replace("0.9.1</span>","5.4</span>").replace("非公開プレビュー","招待制トライアル")
    template=template.replace("connect-src 'none'","connect-src "+BASE+" https://tiles.openfreemap.org; worker-src blob: 'self'").replace("img-src 'self' file: data: https://cyberjapandata.gsi.go.jp","img-src 'self' file: data: blob:")
    template=template.replace('<link rel="stylesheet" href="leaflet.css">','<link rel="stylesheet" href="leaflet.css"><link rel="stylesheet" href="maplibre-gl.css">')
    template=template.replace('<script src="leaflet.js"></script>','<script src="leaflet.js"></script><script src="maplibre-gl.js"></script><script src="leaflet-maplibre-gl.js"></script><script src="simple_map.js"></script>')
    template=template.replace("<body>","<body class=\"locked\">")
    template=template.replace("</style>", """
.locked header,.locked main,.locked .mobile-nav,.locked #detail{display:none!important}
#loginPanel{max-width:420px;margin:10vh auto;padding:30px;border:1px solid #dce5e7;border-radius:12px;background:white;box-shadow:0 6px 24px #1831390c}
#loginPanel h1{margin-bottom:14px}#loginPanel p{margin:10px 0}
#loginPanel input{width:100%;border:1px solid #bdcdd1;border-radius:6px;padding:12px;font:inherit;margin:5px 0 15px}
#loginPanel button{width:100%;min-height:48px}#logout{margin-left:6px}
@media(max-width:760px){#loginPanel{margin:8vh 16px}#loginPanel input{font-size:16px}}
</style>""")
    template=template.replace("<header>","""<section id="loginPanel" aria-label="招待制ログイン"><h1>Mediscope</h1><p class="muted">招待されたユーザー専用｜医療機関・採用情報検索</p><form id="loginForm"><label for="loginId">ログインID</label><input id="loginId" type="text" autocomplete="username" autocapitalize="none" spellcheck="false" minlength="3" maxlength="40" pattern="[A-Za-z0-9][A-Za-z0-9_\\-]{2,39}" placeholder="例：mediscope01" required><label for="loginPassword">パスワード</label><input id="loginPassword" type="password" autocomplete="current-password" required><button id="loginSubmit" class="primary" type="submit">ログイン</button></form><p id="loginMessage" class="muted" role="status" aria-live="polite">管理者が発行したIDとパスワードを入力してください。メールアドレスの登録・確認は不要です。</p></section><header>""")
    template=template.replace('<span id="snapshot" class="sub"></span>','<span id="snapshot" class="sub"></span> <button type="button" id="logout">ログアウト</button>')
    template=template.replace("__MEDISCOPE_DATA__","{}").replace('<script src="app.js"></script>','<script src="trial_config.js"></script><script src="trial_auth.js"></script>')
    return template

def npm_assets(out, package, version, files, license_name):
    # Exact release; verify the tarball against npm's published integrity.
    registry="https://registry.npmjs.org/"
    with urlopen(registry+quote(package,safe="")+"/"+version,timeout=35) as response:
        meta=json.load(response)
    if meta.get("name")!=package or meta.get("version")!=version: raise RuntimeError("unexpected package release")
    tar_url=meta["dist"]["tarball"]
    if urlsplit(tar_url).scheme!="https" or urlsplit(tar_url).netloc!="registry.npmjs.org": raise RuntimeError("unexpected npm origin")
    with urlopen(tar_url,timeout=60) as response: raw=response.read(40000001)
    if len(raw)>40000000: raise RuntimeError("oversized npm tarball")
    expected=meta["dist"]["integrity"]
    digest="sha512-"+base64.b64encode(hashlib.sha512(raw).digest()).decode()
    if expected!=digest: raise RuntimeError("npm integrity mismatch")
    with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as tar:
        for candidates,target in files:
            names=set(tar.getnames())
            member=next((p for p in candidates if p in names),None)
            if not member: raise RuntimeError("required npm asset missing "+target)
            info=tar.getmember(member)
            if not info.isfile() or info.size>20000000: raise RuntimeError("invalid npm asset "+target)
            (out/target).write_bytes(tar.extractfile(info).read())
        names=set(tar.getnames())
        member=next((p for p in ("package/LICENSE","package/LICENSE.txt","package/LICENSE.md","package/license","package/license.txt") if p in names),None)
        if not member: raise RuntimeError("npm license missing "+package)
        (out/license_name).write_bytes(tar.extractfile(member).read())

def build_vector_assets(out):
    npm_assets(out,"maplibre-gl","5.24.1",[
        (["package/dist/maplibre-gl.js"],"maplibre-gl.js"),
        (["package/dist/maplibre-gl.css"],"maplibre-gl.css")
    ],"MAPLIBRE-LICENSE.txt")
    npm_assets(out,"@maplibre/maplibre-gl-leaflet","0.1.3",[
        (["package/leaflet-maplibre-gl.js","package/dist/leaflet-maplibre-gl.js"],"leaflet-maplibre-gl.js")
    ],"LEAFLET-MAPLIBRE-LICENSE.txt")

def pin_release_assets(out,html):
    # Each changed file has a distinct browser cache key. In particular the
    # dynamically loaded app must be the exact code verified with this HTML.
    app_raw=(out/"app.js").read_bytes()
    app_digest=hashlib.sha256(app_raw).digest()
    auth_path=out/"trial_auth.js"
    auth=auth_path.read_text(encoding="utf-8")
    assert 'APP_URL="app.js", APP_INTEGRITY=""' in auth
    auth=auth.replace('APP_URL="app.js", APP_INTEGRITY=""',
        'APP_URL="app.js?rev='+app_digest.hex()+'", APP_INTEGRITY="sha256-'+base64.b64encode(app_digest).decode("ascii")+'"')
    auth_path.write_text(auth,encoding="utf-8")
    for name in ("trial_auth.js","trial_config.js","leaflet.js","leaflet.css","maplibre-gl.js","maplibre-gl.css","leaflet-maplibre-gl.js","simple_map.js"):
        digest=hashlib.sha256((out/name).read_bytes()).hexdigest()
        html=html.replace('"'+name+'"','"'+name+'?rev='+digest+'"')
    return html

def build_shell(out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    if any(out.iterdir()): raise RuntimeError("web shell output must be empty")
    for name,digest in m.ASSETS.items():
        with urlopen("https://unpkg.com/leaflet@1.9.4/dist/"+name,timeout=35) as response: raw=response.read(1000000)
        if base64.b64encode(hashlib.sha256(raw).digest()).decode()!=digest: raise RuntimeError("dependency integrity mismatch")
        (out/name).write_bytes(raw)
    with urlopen("https://unpkg.com/leaflet@1.9.4/LICENSE",timeout=30) as response: (out/"LEAFLET-LICENSE.txt").write_bytes(response.read(100000))
    build_vector_assets(out)
    html=shell((ROOT/"map_ui/index.html").read_text(encoding="utf-8"))
    for src in ("map_ui/app.js","web_trial/trial_config.js","web_trial/trial_auth.js","web_trial/simple_map.js"):
        shutil.copyfile(ROOT/src,out/Path(src).name)
    html=pin_release_assets(out,html)
    (out/"index.html").write_text(html,encoding="utf-8")
    (out/"_headers").write_text("/*\n  X-Robots-Tag: noindex, nofollow\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: no-referrer\n  X-Frame-Options: DENY\n  Cache-Control: no-store\n",encoding="utf-8")
    (out/"robots.txt").write_text("User-agent: *\nDisallow: /\n",encoding="utf-8")
    # Only named static files. No serialized data, env files, or credentials.
    if "__MEDISCOPE_DATA__" in html or '<script id="data" type="application/json">{}</script>' not in html: raise RuntimeError("public shell contains unexpected dataset")
    print("TRIAL_SHELL_READY",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--publish",action="store_true");p.add_argument("--output",default="web_public");a=p.parse_args()
    if a.publish:
        if os.environ.get("ROLLOUT_FREE_CONFIRMED")!="yes":p.error("confirm remaining free allowance")
        publish(discover.api)
    else: build_shell(a.output)
