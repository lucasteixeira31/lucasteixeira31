from pathlib import Path
import re, json, hashlib
root=Path('experiments')
parts=sorted((root/'platform-source').glob('part-*.txt'))
assert len(parts)==9
original=''.join(p.read_text(encoding='utf-8') for p in parts)
assert original.startswith('<!doctype html>') and original.endswith('</script></html>')
html=original
def replace(a,b,n=1):
    global html
    assert html.count(a)==n,(a,html.count(a),n)
    html=html.replace(a,b)
replace('const W=896,H=260,G=210;','const W=896,H=260,G=210,PLATFORM_SHIFT=84;')
replace('edge=360,width=60','edge=360+PLATFORM_SHIFT,width=60')
replace('xPick:Math.max(m.dest,244),xEnd:326','xPick:Math.max(m.dest,244+PLATFORM_SHIFT),xEnd:326+PLATFORM_SHIFT')
replace('value="274"','value="358"')
replace("$('lampX').value=274","$('lampX').value=274+PLATFORM_SHIFT")
replace('Math.floor(local2*15+1e-6)%9,-30+351*local2/3','Math.floor(local2*15*(351+PLATFORM_SHIFT)/351+1e-6)%9,-30+(351+PLATFORM_SHIFT)*local2/3')
replace('a=[1,k,P.xs[k]+(P.xs[Math.min(7,k+1)]-P.xs[k])*f,221]','a=[1,k,P.xs[k]+PLATFORM_SHIFT+(P.xs[Math.min(7,k+1)]-P.xs[k])*f,221]')
replace('P.ideaTimes.length),278,221]','P.ideaTimes.length),278+PLATFORM_SHIFT,221]')
replace('return [4,k,278,221]','return [4,k,278+PLATFORM_SHIFT,221]')
replace('x=mix(278,p.contact,f)','x=mix(278+PLATFORM_SHIFT,p.contact,f)')
replace('145*Math.min(1,Math.max(0,(u-P.ss[12])/(P.ss[38]-P.ss[12])))','(145+PLATFORM_SHIFT)*Math.min(1,Math.max(0,(u-P.ss[12])/(P.ss[38]-P.ss[12])))',2)
replace('324-ox','324+PLATFORM_SHIFT-ox',2)
replace('dx=278-ox','dx=278+PLATFORM_SHIFT-ox')
replace('(324-x)/12','(324+PLATFORM_SHIFT-x)/12')
replace('(360+pushShift())/W','(pushPlan().edge+pushShift())/W')
replace("Developer OS · Contador integrado</h1>","Developer OS · Prévia — plataforma centralizada</h1>")
replace("Prévia de continuidade:","Prévia experimental: silhueta inicial +84 px, com a entrada original à esquerda e o destino final preservado. Prévia de continuidade:")
replace("window.captureCounter=()=>","window.captureGeometry=()=>({width:W,shift:PLATFORM_SHIFT,pickup:pickupPlan(),push:pushPlan(),installedAnchor:installAnchor(6),actors:[s1state(),...states()]});window.captureCounter=()=>")
assets=lambda h: re.findall(r'data:image/png;base64,[A-Za-z0-9+/=]+',h)
assert assets(original)==assets(html) and len(assets(html))==270
target=root/'developer-os-platform-centered-editor.html'
target.write_text(html,encoding='utf-8')
print('Original embedded assets identical:',len(assets(html)),flush=True)
print('Editor assembled:',target.stat().st_size,flush=True)
