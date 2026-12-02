"""Protected preview of the live WebP counter. Production counting is disabled."""
import os, hashlib, threading, time, secrets, json
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlsplit
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from pathlib import Path
from renderer import EXPECTED, chunks, digits
from prepared_renderer import load_plan, render_prepared, require

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
ASSET_URL="https://raw.githubusercontent.com/lucasteixeira31/lucasteixeira31/37a4317102ca2972a784b391d5ad3439962c85eb/experiments/developer-os-refined-v3-once.webp"
PREFIX="developer-os:webp-validation:v1"
LOCK=threading.Lock()
MAX_BYTES=8*1024*1024
LUA="""
local d=tonumber(redis.call('GET',KEYS[1]) or '0')
local m=tonumber(redis.call('GET',KEYS[2]) or '0')
local c=tonumber(redis.call('GET',KEYS[3]) or '0')
if not d or not m or not c or c<0 or c>=999999 then return {-1,0} end
if d>=4 or m>=8 then return {0,c} end
local day=redis.call('INCR',KEYS[1])
local month=redis.call('INCR',KEYS[2])
if day==1 then redis.call('EXPIRE',KEYS[1],172800) end
if month==1 then redis.call('EXPIRE',KEYS[2],5356800) end
local next=redis.call('INCR',KEYS[3])
if next==1 then redis.call('EXPIRE',KEYS[3],604800) end
return {1,next}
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

@app.get("/health")
def health():
    try:
        plan,proof=prepared()
        return {"status":"ok","format":"webp","mode":"protected-validation","renderer":"prepared-v2","counting":False,"production_counter_mutated":False,"plan_sha256":proof["plan_sha256"],"build_verified_values":len(proof["results"]),"build_verified_frames":sum(x["verified_frames"] for x in proof["results"]),"dynamic_frames":plan[0]["dynamic_frames"]}
    except Exception:raise HTTPException(503,"Prepared plan unavailable")

@app.get("/validate-redis")
def validate_redis():
    try:
        key=PREFIX+":persistence"
        old=int(redis(["GET",key]) or 0)
        if old<0 or old>=8:raise HTTPException(429,"Validation budget exhausted")
        # Atomic capped test increment, no production counter access.
        v=redis(["EVAL","local n=tonumber(redis.call('GET',KEYS[1]) or '0'); if not n or n>=8 then return -1 end; local x=redis.call('INCR',KEYS[1]); if x==1 then redis.call('EXPIRE',KEYS[1],604800) end; return x",1,key])
        if not isinstance(v,int) or v<1:raise HTTPException(429,"Validation budget exhausted")
        read=int(redis(["GET",key]) or 0)
        if read<v:raise RuntimeError("Persistence failed")
        return {"redis":"ok","namespace":"isolated-validation","increment":v,"readback":read,"production_counter_mutated":False}
    except HTTPException:raise
    except Exception:raise HTTPException(503,"Redis validation failed")

@app.get("/validate-animation.webp")
def validate_animation(metrics: bool = False):
    if not LOCK.acquire(blocking=False):raise HTTPException(429,"Render busy")
    try:
        request_start=time.monotonic()
        plan_start=time.monotonic()
        plan,proof=prepared()
        plan_seconds=time.monotonic()-plan_start
        now=datetime.now(timezone.utc)
        day=PREFIX+":day:"+now.strftime("%Y%m%d")
        month=PREFIX+":month:"+now.strftime("%Y%m")
        redis_start=time.monotonic()
        result=redis(["EVAL",LUA,3,day,month,PREFIX+":value"])
        redis_seconds=time.monotonic()-redis_start
        if not isinstance(result,list) or len(result)!=2 or result[0]!=1:raise HTTPException(429,"Validation budget exhausted")
        value=int(result[1])
        start=time.monotonic()
        image,unique=render_prepared(plan,value)
        render_seconds=time.monotonic()-start
        verify_start=time.monotonic()
        if len(image)>MAX_BYTES:raise RuntimeError("Rendered image exceeds limit")
        expected=[]
        for entry in plan[0]["entries"]:
            if "dynamic" in entry:expected.append(bytes.fromhex(entry["duration"]))
            else:
                raw=plan[1][entry["static"]]
                if raw[:4]==b"ANMF":expected.append(raw[20:23])
        actual=[payload[12:15] for tag,payload,_ in chunks(image) if tag==b"ANMF"]
        require(len(expected)==853 and expected==actual,"Frame timing mismatch")
        verify_seconds=time.monotonic()-verify_start
        report={"value":value,"renderer":"prepared-v2","namespace":"isolated-validation","production_counter_mutated":False,"plan_load_seconds":plan_seconds,"redis_seconds":redis_seconds,"render_seconds":render_seconds,"structural_verify_seconds":verify_seconds,"request_processing_seconds":time.monotonic()-request_start,"build_verified_frames":sum(x["verified_frames"] for x in proof["results"]),"runtime_structural_frames":len(actual),"unique_encodes":unique,"bytes":len(image),"sha256":hashlib.sha256(image).hexdigest()}
        print(json.dumps(report),flush=True)
        if metrics:return report
        def stream():
            for pos in range(0,len(image),65536):yield image[pos:pos+65536]
        return StreamingResponse(stream(),media_type="image/webp",headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Validation-Counter":str(value),"X-Render-Ms":str(round((time.monotonic()-start)*1000)),"X-Structural-Frames":"853","X-Build-Verified-Frames":"4265"})
    except HTTPException:raise
    except Exception:raise HTTPException(503,"Validation render failed")
    finally:LOCK.release()
