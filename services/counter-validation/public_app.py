"""Public image-only service. Deploy this module as app.py, not the validation app."""
import os, hashlib, threading, time, json
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlsplit
from pathlib import Path
import httpx
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse, RedirectResponse, JSONResponse
from renderer import EXPECTED, chunks, digits
from prepared_renderer import load_plan, render_prepared, require

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
ASSET_URL="https://raw.githubusercontent.com/lucasteixeira31/lucasteixeira31/37a4317102ca2972a784b391d5ad3439962c85eb/experiments/developer-os-refined-v3-once.webp"
MAX_BYTES=8*1024*1024
LOCK=threading.Lock()
DAY_LIMIT=30
MONTH_LIMIT=900
BUDGET="developer-os:webp-public:v1"
LUA="""
local d=tonumber(redis.call('GET',KEYS[1]) or '0')
local m=tonumber(redis.call('GET',KEYS[2]) or '0')
local c=tonumber(redis.call('GET',KEYS[3]) or '0')
if not d or not m or not c or d<0 or m<0 or c<0 or c>=999999 then return {-1,0} end
if d>=tonumber(ARGV[1]) or m>=tonumber(ARGV[2]) then return {0,c} end
local day=redis.call('INCR',KEYS[1])
local month=redis.call('INCR',KEYS[2])
if day==1 then redis.call('EXPIRE',KEYS[1],172800) end
if month==1 then redis.call('EXPIRE',KEYS[2],5356800) end
return {1,redis.call('INCR',KEYS[3])}
"""

def redis(command):
    url=os.environ.get("UPSTASH_REDIS_REST_URL","").rstrip("/")
    token=os.environ.get("UPSTASH_REDIS_REST_TOKEN","")
    p=urlsplit(url)
    if p.scheme!="https" or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ("","/") or not token:
        raise RuntimeError("Redis configuration missing")
    response=httpx.post(url,json=command,headers={"Authorization":"Bearer "+token},timeout=5,follow_redirects=False)
    response.raise_for_status()
    body=response.json()
    if "error" in body or "result" not in body:raise RuntimeError("Redis command failed")
    return body["result"]

@lru_cache(maxsize=1)
def asset():
    with httpx.stream("GET",ASSET_URL,timeout=15,follow_redirects=False) as r:
        r.raise_for_status()
        data=bytearray()
        for part in r.iter_bytes():
            data.extend(part)
            if len(data)>MAX_BYTES:raise RuntimeError("Source exceeds limit")
    raw=bytes(data)
    if hashlib.sha256(raw).hexdigest()!=EXPECTED:raise RuntimeError("Source hash mismatch")
    return raw

@lru_cache(maxsize=1)
def prepared():
    root=Path(__file__).resolve().parent
    raw=(root/"prepared-plan.zip").read_bytes()
    proof=json.loads((root/"prepared-proof.json").read_text())
    require(proof["schema"]==1 and proof["source_sha256"]==EXPECTED,"Invalid proof")
    require(len(raw)==proof["plan_bytes"] and hashlib.sha256(raw).hexdigest()==proof["plan_sha256"],"Plan integrity")
    require([x["value"] for x in proof["results"]]==[0,1,42,123456,999999],"Missing build tests")
    for x in proof["results"]:
        require(x["verified_frames"]==853 and hashlib.sha256(digits(x["value"]).tobytes()).hexdigest()==x["digit_mask_sha256"],"Font or proof mismatch")
    plan=load_plan(raw)
    require(plan[0]["dynamic_frames"]==181 and plan[0]["reused_frames"]==514 and plan[0]["static_rebuilt_frames"]==158,"Plan counts")
    return plan,proof


def fallback():
    # A redirect avoids transferring another 6 MB from the function after
    # the quota is exhausted. The approved source is immutable on GitHub.
    return RedirectResponse(ASSET_URL,status_code=307,headers={
        "Cache-Control":"public, max-age=60",
        "Vercel-CDN-Cache-Control":"public, s-maxage=300",
        "X-Content-Type-Options":"nosniff"})

@app.get("/health")
def health():
    try:
        plan,proof=prepared()
        return {"status":"ok","renderer":"prepared-v2","mode":"public-image",
                "counting":os.environ.get("VERCEL_ENV")=="production",
                "build_verified_frames":4265,"day_limit":DAY_LIMIT,"month_limit":MONTH_LIMIT}
    except Exception:
        return JSONResponse({"status":"unavailable"},status_code=503)

@app.get("/animation.webp")
def animation(request: Request):
    # Preview deployments never mutate the existing counter.
    if os.environ.get("VERCEL_ENV")!="production":
        return fallback()
    # Ignore query variants and prevent unbounded parallel work per instance.
    if request.url.query or not LOCK.acquire(blocking=False):
        return fallback()
    try:
        start=time.monotonic()
        plan,proof=prepared()
        counter=os.environ.get("COUNTER_KEY","")
        require(counter=="developer-os:preview:requests:v1","Unexpected persistent counter key")
        now=datetime.now(timezone.utc)
        result=redis(["EVAL",LUA,3,BUDGET+":day:"+now.strftime("%Y%m%d"),
                      BUDGET+":month:"+now.strftime("%Y%m"),counter,DAY_LIMIT,MONTH_LIMIT])
        if not isinstance(result,list) or len(result)!=2 or result[0]!=1:
            return fallback()
        value=int(result[1])
        image,unique=render_prepared(plan,value)
        expected=[]
        for entry in plan[0]["entries"]:
            if "dynamic" in entry:expected.append(bytes.fromhex(entry["duration"]))
            else:
                raw=plan[1][entry["static"]]
                if raw[:4]==b"ANMF":expected.append(raw[20:23])
        actual=[payload[12:15] for tag,payload,_ in chunks(image) if tag==b"ANMF"]
        require(len(expected)==853 and expected==actual and len(image)<=MAX_BYTES,"Output integrity")
        elapsed=round((time.monotonic()-start)*1000)
        print(json.dumps({"mode":"public-image","value":value,"bytes":len(image),
                          "processing_ms":elapsed,"frames":len(actual)}),flush=True)
        def stream():
            for pos in range(0,len(image),65536):yield image[pos:pos+65536]
        return StreamingResponse(stream(),media_type="image/webp",headers={
            "Cache-Control":"no-store, no-cache, max-age=0, must-revalidate",
            "CDN-Cache-Control":"no-store",
            "Vercel-CDN-Cache-Control":"no-store",
            "X-Content-Type-Options":"nosniff",
            "X-Render-Ms":str(elapsed),"X-Structural-Frames":"853",
            "X-Animation-Counter":str(value)})
    except Exception:
        return fallback()
    finally:
        LOCK.release()
