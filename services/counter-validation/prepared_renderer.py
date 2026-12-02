"""Offline plan compiler and fast numeric-only WebP renderer.
The plan is generated from the SHA-256-pinned approved animation.
No Redis, network, or public README changes.
"""
import hashlib
import io
import json
import time
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image

import renderer as r
from benchmark_renderer import bounds, disjoint, render_candidate

def require(condition, message):
    if not condition:
        raise ValueError(message)

def encode_crop(crop, x, y, duration):
    h, w = crop.shape[:2]
    buf = io.BytesIO()
    Image.fromarray(crop, "RGBA").save(
        buf, format="WEBP", lossless=True, method=0, exact=True)
    inner = b"".join(raw for tag, _, raw in r.chunks(buf.getvalue())
                     if tag in (b"VP8L", b"VP8 ", b"ALPH"))
    require(inner.startswith(b"VP8L"), "Unexpected encoded format")
    return r.chunk(b"ANMF", r.u24(x//2)+r.u24(y//2)+r.u24(w-1)
                   +r.u24(h-1)+duration+b"\x02"+inner)

def intersection(a, b):
    if b is None:
        return None
    q = (max(a[0], b[0]), max(a[1], b[1]),
         min(a[2], b[2]), min(a[3], b[3]))
    return q if q[0] < q[2] and q[1] < q[3] else None

def compile_plan(data):
    require(hashlib.sha256(data).hexdigest() == r.EXPECTED, "Source hash")
    entries = []
    blobs = {}
    track = []
    prev = np.zeros((r.SIZE[1], r.SIZE[0], 4), dtype=np.uint8)
    prev_rect = None
    prev_disposal = False
    active = False
    reused = 0
    rebuilt = 0
    static_rebuilt = 0
    dynamic = 0

    def put(raw):
        key = hashlib.sha256(raw).hexdigest()
        blobs.setdefault(key, raw)
        return key

    with Image.open(io.BytesIO(data)) as im:
        for kind, payload, raw in r.chunks(data):
            if kind != b"ANMF":
                entries.append({"static": put(raw)})
                continue
            i = len(track)
            im.seek(i)
            base = r.rgba(im)
            rect = r.field(base)
            if rect:
                l,t,rr,b = rect
                base[t:b,l:rr] = r.BLUE
            first = rect is not None and not active
            active = active or rect is not None
            disposal = bool(payload[15] & 1)
            safe = (not first and not prev_disposal and not disposal
                    and rect == prev_rect and disjoint(bounds(payload), rect))
            duration = payload[12:15]
            if not active or safe:
                entries.append({"static": put(raw)})
                reused += 1
            else:
                rebuilt += 1
                if first:
                    box = (0,0,*r.SIZE)
                else:
                    changed = np.any(prev != base, axis=2)
                    # A moving numeric field must be restored in its old
                    # position and redrawn at its new position for ANY value.
                    if rect != prev_rect:
                        for area in (prev_rect, rect):
                            if area:
                                l,t,rr,b = area
                                changed[t:b,l:rr] = True
                    yy,xx = np.where(changed)
                    box = (int(xx.min())//2*2,int(yy.min())//2*2,
                           int(xx.max())+1,int(yy.max())+1) if len(xx) else (0,0,1,1)
                x,y,right,bottom = box
                crop = base[y:bottom,x:right].copy()
                overlap = intersection(box, rect)
                if overlap is None:
                    entries.append({"static": put(encode_crop(crop,x,y,duration))})
                    static_rebuilt += 1
                else:
                    entries.append({"dynamic": put(crop.tobytes()), "box": box,
                                    "rect": rect, "duration": duration.hex()})
                    dynamic += 1
            track.append(rect)
            prev = base
            prev_rect = rect
            prev_disposal = disposal
    require(len(track)==853 and sum(q is not None for q in track)==525
            and track[-1]==(799,85,875,100) and all(track[328:]), "Field track")
    require(reused+rebuilt==853 and static_rebuilt+dynamic==rebuilt, "Frame totals")
    manifest = {"schema":1,"source_sha256":r.EXPECTED,"entries":entries,
                "track":track,"reused_frames":reused,
                "static_rebuilt_frames":static_rebuilt,"dynamic_frames":dynamic}
    out = io.BytesIO()
    with zipfile.ZipFile(out,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=3) as z:
        z.writestr("manifest.json",json.dumps(manifest,separators=(",",":")))
        for key, raw in blobs.items():
            z.writestr("blobs/"+key,raw)
    return out.getvalue()

def load_plan(raw):
    # Intended for trusted build artifacts, not request-controlled uploads.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        manifest = json.loads(z.read("manifest.json"))
        require(manifest["schema"]==1 and manifest["source_sha256"]==r.EXPECTED,
                "Plan version/source mismatch")
        blobs = {}
        for e in manifest["entries"]:
            key = e.get("static",e.get("dynamic"))
            if key not in blobs:
                raw_blob = z.read("blobs/"+key)
                require(hashlib.sha256(raw_blob).hexdigest()==key,"Plan blob hash")
                blobs[key]=raw_blob
    return manifest,blobs

def render_prepared(plan,value):
    manifest,blobs = plan
    mask = r.digits(value)
    tile = r.patch(np.zeros((15,76,4),dtype=np.uint8),(0,0,76,15),mask)
    output=[]
    cache={}
    for e in manifest["entries"]:
        if "static" in e:
            output.append(blobs[e["static"]])
            continue
        x,y,right,bottom=e["box"]
        l,t,rr,b=e["rect"]
        ix,iy,ir,ib=intersection(e["box"],e["rect"])
        # Identical crop and local patch placement can reuse encoded pixels.
        key=(e["dynamic"],right-x,bottom-y,ix-x,iy-y,ir-x,ib-y,ix-l,iy-t)
        if key not in cache:
            crop=np.frombuffer(blobs[e["dynamic"]],dtype=np.uint8).reshape(
                bottom-y,right-x,4).copy()
            crop[iy-y:ib-y,ix-x:ir-x]=tile[iy-t:ib-t,ix-l:ir-l]
            encoded=encode_crop(crop,x,y,bytes.fromhex(e["duration"]))
            # Retain only inner encoded image. Frame position and timing
            # may differ even when the pixel payload is identical.
            cache[key]=encoded[8+16:8+int.from_bytes(encoded[4:8],"little")]
        inner=cache[key]
        output.append(r.chunk(b"ANMF",r.u24(x//2)+r.u24(y//2)
                     +r.u24(right-x-1)+r.u24(bottom-y-1)
                     +bytes.fromhex(e["duration"])+b"\x02"+inner))
    result=r.riff(b"".join(output))
    require(len(result)<=8*1024*1024,"Output size limit")
    require(result[:4]==b"RIFF" and result[8:12]==b"WEBP","Output format")
    return result,len(cache)

def verify(data,result,value):
    original=list(r.chunks(data))
    generated=list(r.chunks(result))
    require([p[12:15] for k,p,_ in original if k==b"ANMF"]
            ==[p[12:15] for k,p,_ in generated if k==b"ANMF"],"Durations")
    require([p for k,p,_ in original if k!=b"ANMF"]
            ==[p for k,p,_ in generated if k!=b"ANMF"],"Container metadata")
    mask=r.digits(value)
    with Image.open(io.BytesIO(data)) as a, Image.open(io.BytesIO(result)) as b:
        require(a.n_frames==b.n_frames==853 and a.size==b.size==r.SIZE
                and a.info["loop"]==b.info["loop"]==1,"Animation properties")
        for i in range(853):
            a.seek(i); b.seek(i)
            before=r.rgba(a); rect=r.field(before)
            expected=r.patch(before,rect,mask) if rect else before
            require(np.array_equal(expected,r.rgba(b)),f"Pixel mismatch frame {i}")

def main():
    root=Path(__file__).resolve().parents[2]
    data=(root/"experiments/developer-os-refined-v3-once.webp").read_bytes()
    out=Path(__file__).resolve().parent/"prepared-benchmark-output"
    out.mkdir(exist_ok=True)
    t=time.perf_counter()
    bundle=compile_plan(data)
    compile_seconds=time.perf_counter()-t
    (out/"prepared-plan.zip").write_bytes(bundle)
    t=time.perf_counter()
    plan=load_plan(bundle)
    load_seconds=time.perf_counter()-t
    meta=plan[0]
    summary={"compile_seconds":compile_seconds,"plan_load_seconds":load_seconds,
             "plan_bytes":len(bundle),"plan_sha256":hashlib.sha256(bundle).hexdigest(),
             "original_reused_frames":meta["reused_frames"],
             "static_rebuilt_frames":meta["static_rebuilt_frames"],
             "dynamic_frames":meta["dynamic_frames"]}
    print(json.dumps(summary),flush=True)
    rows=[]
    for value in (0,1,42,123456,999999):
        t=time.perf_counter()
        result,unique=render_prepared(plan,value)
        fast=time.perf_counter()-t
        t=time.perf_counter()
        verify(data,result,value)
        verification=time.perf_counter()-t
        _,baseline=render_candidate(data,value)
        row={"value":value,"hot_seconds":fast,"cold_plan_plus_render_seconds":fast+load_seconds,
             "offline_verify_seconds":verification,"v1_render_seconds":baseline["render_seconds"],
             "v1_total_seconds":baseline["total_seconds"],"bytes":len(result),
             "unique_encodes":unique,"verified_frames":853,"outside_numeric_difference":0}
        rows.append(row)
        print(json.dumps(row),flush=True)
    (out/"benchmark.json").write_text(json.dumps({"plan":summary,"results":rows},indent=2)+"\n")
    require(all(x["hot_seconds"]<x["v1_render_seconds"] for x in rows),"Hot performance gate")
    require(all(x["cold_plan_plus_render_seconds"]<x["v1_total_seconds"] for x in rows),
            "Cold performance gate")

if __name__=="__main__":
    main()
