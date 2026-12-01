from pathlib import Path
from io import BytesIO
import json, math
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright
root=Path('experiments')
file=root/'developer-os-platform-centered-editor.html'
with sync_playwright() as p:
    browser=p.chromium.launch(headless=True,args=['--disable-dev-shm-usage'])
    page=browser.new_page(viewport={'width':1120,'height':1000},device_scale_factor=1)
    errors=[]
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.goto(file.resolve().as_uri(),wait_until='load',timeout=120000)
    page.wait_for_function('typeof window.captureGeometry==="function"')
    page.evaluate('window.captureSeek(0)')
    page.add_style_tag(content='#stage{width:896px!important;height:260px!important;border:0!important;background:transparent!important;aspect-ratio:auto!important}html,body{background:transparent!important}#floor,#wall{display:none!important}')
    geom=page.evaluate('window.captureGeometry()')
    timing=page.evaluate('window.captureState()')
    assert geom['push']['edge']==444 and geom['push']['edge']+geom['push']['dist']==660,geom
    assert abs(geom['installedAnchor'][0]-448)<=2,geom
    print('Geometry',json.dumps(geom),flush=True)
    print('Timing',json.dumps({k:v for k,v in timing.items() if k!='events'}),flush=True)
    stage=page.locator('#stage')
    def frame(t):
        page.evaluate('''async t=>{window.captureSeek(t);await Promise.all(['a1','a2','a3','lamp','counterDark','counterLit'].map(id=>{let e=document.getElementById(id);return e&&e.getAttribute('src')?e.decode().catch(()=>{}):Promise.resolve()}));renderLighting();}''',t)
        return Image.open(BytesIO(stage.screenshot(omit_background=True,animations='disabled',timeout=30000))).convert('RGBA')
    start=max(0,geom['pickup']['c']-.5)
    end=min(timing['end'],timing['light']+2.5)
    fps=12
    frames=[]
    for i in range(math.ceil((end-start)*fps)+1):
        frames.append(frame(min(end,start+i/fps)))
        if i%30==0: print('Preview frame',i,flush=True)
    assert not errors,errors
    frames[0].save(root/'developer-os-platform-installation-preview.webp',save_all=True,append_images=frames[1:],duration=83,loop=0,lossless=True,method=1)
    checks=[0,geom['pickup']['b']+.8,geom['pickup']['d'],timing['install']+.88,timing['light']+1.0,geom['push']['stop'],timing['end']]
    sheet=Image.new('RGB',(896,285*len(checks)),(13,17,23))
    draw=ImageDraw.Draw(sheet)
    for i,t in enumerate(checks):
        im=frame(t)
        draw.text((10,i*285+4),f'{t:.2f}s',fill='white')
        sheet.paste(im,(0,i*285+25),im)
    sheet.save(root/'developer-os-platform-review.png')
    assert not errors,errors
    browser.close()
(root/'developer-os-platform-validation.json').write_text(json.dumps({'geometry':geom,'timing':{k:v for k,v in timing.items() if k!='events'},'embedded_assets_preserved':270,'preview_frames':len(frames),'preview_fps':fps,'preview_start':start,'preview_end':end,'visual_approval':'pending'},indent=2))
