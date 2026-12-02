"""Protected preview of the live WebP counter. Production counting is disabled."""
import os, hashlib, threading, time, secrets, json
from datetime import datetime, timezone
from functools import lru_cache
from urllib.parse import urlsplit
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.responses import StreamingResponse
from renderer import EXPECTED
from benchmark_renderer import render_candidate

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

@app.get("/health")
def health():
    return {"status":"ok","format":"webp","mode":"protected-validation","renderer":"delta-reuse-v1","counting":False,"production_counter_mutated":False}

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
        raw=asset()
        now=datetime.now(timezone.utc)
        day=PREFIX+":day:"+now.strftime("%Y%m%d")
        month=PREFIX+":month:"+now.strftime("%Y%m")
        result=redis(["EVAL",LUA,3,day,month,PREFIX+":value"])
        if not isinstance(result,list) or len(result)!=2 or result[0]!=1:raise HTTPException(429,"Validation budget exhausted")
        value=int(result[1])
        start=time.monotonic()
        image, stats=render_candidate(raw,value)
        if len(image)>MAX_BYTES:raise RuntimeError("Rendered image exceeds limit")
        report={**stats,"renderer":"delta-reuse-v1","namespace":"isolated-validation","production_counter_mutated":False,"request_processing_seconds":time.monotonic()-request_start,"sha256":hashlib.sha256(image).hexdigest()}
        print(json.dumps(report),flush=True)
        if metrics:return report
        def stream():
            for pos in range(0,len(image),65536):yield image[pos:pos+65536]
        return StreamingResponse(stream(),media_type="image/webp",headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Validation-Counter":str(value),"X-Render-Ms":str(round((time.monotonic()-start)*1000)),"X-Verified-Frames":"853"})
    except HTTPException:raise
    except Exception:raise HTTPException(503,"Validation render failed")
    finally:LOCK.release()
