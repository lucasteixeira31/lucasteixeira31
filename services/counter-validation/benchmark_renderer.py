"""Offline candidate: reuse safe ANMF blocks, retaining full pixel verification.
No network calls, Redis operations or public README changes.
"""
import hashlib
import io
import json
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image

import renderer as r

def bounds(payload):
    x = 2 * int.from_bytes(payload[0:3], "little")
    y = 2 * int.from_bytes(payload[3:6], "little")
    w = 1 + int.from_bytes(payload[6:9], "little")
    h = 1 + int.from_bytes(payload[9:12], "little")
    return x, y, x+w, y+h

def disjoint(a, b):
    return b is None or a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]

def encode(prev, current, ms, full=False):
    if full:
        x=y=0; right,bottom=r.SIZE
    else:
        yy,xx=np.where(np.any(prev!=current,axis=2))
        if len(xx):
            x=int(xx.min())//2*2; y=int(yy.min())//2*2
            right=int(xx.max())+1; bottom=int(yy.max())+1
        else:
            x=y=0; right=bottom=1
    buf=io.BytesIO()
    Image.fromarray(current[y:bottom,x:right],"RGBA").save(
        buf,format="WEBP",lossless=True,method=0,exact=True)
    inner=b"".join(raw for tag,_,raw in r.chunks(buf.getvalue()) if tag in (b"VP8L",b"VP8 ",b"ALPH"))
    assert inner.startswith(b"VP8L")
    return r.chunk(b"ANMF",r.u24(x//2)+r.u24(y//2)+r.u24(right-x-1)+r.u24(bottom-y-1)+r.u24(ms)+b"\x02"+inner)

def render_candidate(data,value):
    start=time.perf_counter()
    if hashlib.sha256(data).hexdigest()!=r.EXPECTED:
        raise ValueError("Invalid approved asset")
    src=list(r.chunks(data))
    old=[p for k,p,_ in src if k==b"ANMF"]
    assert len(old)==853
    mask=r.digits(value)
    output=[]; track=[]; prev=np.zeros((181,896,4),dtype=np.uint8)
    previous_rect=None; previous_disposal=False; active=False
    reused=0; rebuilt=0; reused_after=0
    with Image.open(io.BytesIO(data)) as im:
        for kind,payload,raw in src:
            if kind!=b"ANMF":
                output.append(raw); continue
            i=len(track)
            im.seek(i); original=r.rgba(im); rect=r.field(original)
            target=r.patch(original,rect,mask) if rect else original
            first=rect is not None and not active
            active=active or rect is not None
            disposal=bool(payload[15]&1)
            # Reusing an original delta is safe only when neither its
            # disposal nor the prior original disposal can alter the
            # canvas, and its update rectangle misses the stable digits.
            safe=(not first and not previous_disposal and not disposal
                  and rect==previous_rect and disjoint(bounds(payload),rect))
            if not active or safe:
                output.append(raw); reused+=1
                if active: reused_after+=1
            else:
                output.append(encode(prev,target,int.from_bytes(payload[12:15],"little"),full=first))
                rebuilt+=1
            track.append(rect); prev=target
            previous_rect=rect; previous_disposal=disposal
    assert len(track)==853 and sum(x is not None for x in track)==525
    assert track[-1]==(799,85,875,100) and all(track[328:])
    result=r.riff(b"".join(output))
    render_s=time.perf_counter()-start
    new=list(r.chunks(result))
    assert [p[12:15] for k,p,_ in new if k==b"ANMF"]==[p[12:15] for p in old]
    assert next(p for k,p,_ in new if k==b"ANIM")==next(p for k,p,_ in src if k==b"ANIM")
    with Image.open(io.BytesIO(data)) as a, Image.open(io.BytesIO(result)) as b:
        assert a.n_frames==b.n_frames==853 and a.size==b.size==r.SIZE
        assert a.info["loop"]==b.info["loop"]==1
        for i,rect in enumerate(track):
            a.seek(i); b.seek(i)
            before=r.rgba(a); after=r.rgba(b)
            expected=r.patch(before,rect,mask) if rect else before
            if not np.array_equal(expected,after):
                raise ValueError(f"Frame integrity failure at {i}")
    return result,{"value":value,"render_seconds":render_s,
                   "verify_seconds":time.perf_counter()-start-render_s,
                   "total_seconds":time.perf_counter()-start,
                   "reused_frames":reused,"reused_after_first_patch":reused_after,
                   "rebuilt_frames":rebuilt,"verified_frames":853,
                   "outside_numeric_difference":0,"bytes":len(result)}

def main():
    root=Path(__file__).resolve().parents[2]
    data=(root/"experiments/developer-os-refined-v3-once.webp").read_bytes()
    report=[]
    for value in (1,123456,999999):
        start=time.perf_counter()
        reference=r.render_bytes(data,value)
        baseline=time.perf_counter()-start
        result,stats=render_candidate(data,value)
        stats.update(baseline_seconds=baseline,baseline_bytes=len(reference),
                     speedup=baseline/stats["total_seconds"])
        report.append(stats)
        print(json.dumps(stats),flush=True)
    out=root/"counter-optimization-output"
    out.mkdir(exist_ok=True)
    (out/"benchmark.json").write_text(json.dumps(report,indent=2)+"\n")
    # A candidate that is slower or exceeds the existing source budget
    # must not be promoted. Retain evidence even if the gate fails.
    if not all(x["speedup"]>1 and x["bytes"]<=8*1024*1024 for x in report):
        raise SystemExit("Performance/size gate failed")
if __name__=="__main__":
    main()
