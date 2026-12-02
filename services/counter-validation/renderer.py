"""Lossless proof of numeric-only changes to the approved animated WebP.
Does not modify the source, README, Redis, or production endpoints.
"""
import hashlib
import io
import json
import struct
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import numpy as np

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "experiments/developer-os-refined-v3-once.webp"
OUT = ROOT / "counter-patch-output"
EXPECTED = "2b065fd7aa802b46f9c7ade9d41ac91d45e46276ed27ffd6a80dc794ed243864"
BLUE = (0,126,198,255)
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SIZE = (896,181)

def chunks(data):
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    assert struct.unpack_from("<I",data,4)[0]+8==len(data)
    p=12
    while p<len(data):
        tag,n=struct.unpack_from("<4sI",data,p)
        end=p+8+n+(n&1)
        assert end<=len(data)
        yield tag,data[p+8:p+8+n],data[p:end]
        p=end
    assert p==len(data)

def chunk(tag,data):
    return tag+struct.pack("<I",len(data))+data+(b"\0" if len(data)&1 else b"")

def riff(payload):
    return b"RIFF"+struct.pack("<I",len(payload)+4)+b"WEBP"+payload

def u24(n):
    return n.to_bytes(3,"little")

def rgba(im):
    a=np.array(im.convert("RGBA"))
    a[a[:,:,3]==0,:3]=0
    return a

def span(a,y):
    mask=np.all(a[y]==BLUE,axis=1)
    runs=np.flatnonzero(np.diff(np.r_[False,mask,False]))
    return [(int(x),int(z)) for x,z in zip(runs[::2],runs[1::2]) if 80<=z-x<=90 and x>=500]

def field(a):
    # Blue field is 88 px wide; its two flat stripes enclose the digits.
    # Exact color and alignment prevent accidental edits of a sprite or label.
    for x,z in span(a,80):
        if (x,z) not in span(a,105): continue
        if x+80>=SIZE[0]: continue
        rect=(x+5,85,x+81,100)
        l,t,r,b=rect
        crop=a[t:b,l:r]
        white=(crop[:,:,0]>180)&(crop[:,:,1]>180)&(crop[:,:,2]>180)&(crop[:,:,3]==255)
        if white.sum()<35: continue
        if not np.all(crop[:,:,3]==255): continue
        return rect
    return None

def digits(value):
    if not 0<=value<=999999: raise ValueError("proof supports six-digit counters only")
    label=f"{value:07,d}"
    # Original field is a compact horizontal badge, with approximately
    # 62 x 8 px lettering; match the existing bold white presentation.
    font=ImageFont.truetype(FONT,64) if Path(FONT).is_file() else ImageFont.load_default(size=64)
    box=font.getbbox(label)
    img=Image.new("L",(box[2]-box[0],box[3]-box[1]),0)
    ImageDraw.Draw(img).text((-box[0],-box[1]),label,font=font,fill=255)
    return img.resize((63,10),Image.Resampling.LANCZOS)

def patch(a,rect,mask):
    l,t,r,b=rect
    out=a.copy()
    tile=Image.new("RGBA",(r-l,b-t),BLUE)
    tile.paste((255,255,255,255),((r-l-mask.width)//2,3,(r-l-mask.width)//2+mask.width,3+mask.height),mask)
    out[t:b,l:r]=np.asarray(tile)
    return out

def replacement_frame(prev,current,ms,full=False):
    changed=np.any(prev!=current,axis=2)
    yy,xx=np.where(changed)
    if full:
        x=y=0;right,bottom=SIZE
    elif len(xx):
        x=int(xx.min())//2*2;y=int(yy.min())//2*2
        right=int(xx.max())+1;bottom=int(yy.max())+1
    else:
        x=y=0;right=bottom=1
    w,h=right-x,bottom-y
    buf=io.BytesIO()
    Image.fromarray(current[y:bottom,x:right],"RGBA").save(buf,format="WEBP",lossless=True,method=3,exact=True)
    inner=b"".join(raw for tag,data,raw in chunks(buf.getvalue()) if tag in (b"VP8L",b"VP8 ",b"ALPH"))
    assert inner and inner[:4]==b"VP8L"
    # ANMF x/y are expressed in half pixels. Flag 2 = replace, no disposal.
    return chunk(b"ANMF",u24(x//2)+u24(y//2)+u24(w-1)+u24(h-1)+u24(ms)+b"\x02"+inner)

def render_bytes(data,value):
    if hashlib.sha256(data).hexdigest()!=EXPECTED: raise ValueError("Invalid approved asset")
    src=list(chunks(data))
    old=[d for k,d,_ in src if k==b"ANMF"]
    assert len(old)==853
    mask=digits(value)
    output=[];track=[];prev=np.zeros((181,896,4),dtype=np.uint8);index=0;active=False
    with Image.open(io.BytesIO(data)) as im:
        for kind,payload,raw in src:
            if kind!=b"ANMF":
                output.append(raw);continue
            im.seek(index);original=rgba(im);rect=field(original)
            target=patch(original,rect,mask) if rect else original
            first=bool(rect) and not active
            if rect:active=True
            track.append(rect)
            ms=int.from_bytes(payload[12:15],"little")
            output.append(replacement_frame(prev,target,ms,full=first) if active else raw)
            prev=target;index+=1
    assert index==853 and sum(x is not None for x in track)==525
    assert track[-1]==(799,85,875,100) and all(track[328:])
    result=riff(b"".join(output))
    new=[d for k,d,_ in chunks(result) if k==b"ANMF"]
    assert [d[12:15] for d in old]==[d[12:15] for d in new]
    assert next(d for k,d,_ in chunks(result) if k==b"ANIM")==next(d for k,d,_ in src if k==b"ANIM")
    with Image.open(io.BytesIO(data)) as a,Image.open(io.BytesIO(result)) as b:
        assert a.n_frames==b.n_frames==853 and a.size==b.size==SIZE
        for i,rect in enumerate(track):
            a.seek(i);b.seek(i);before=rgba(a);after=rgba(b)
            expected=patch(before,rect,mask) if rect else before
            if not np.array_equal(expected,after):raise ValueError("Frame integrity failure")
    return result
