"""Local GPS decoding and private, self-contained route exports."""
import base64
import ctypes
from datetime import datetime, timezone
import json
import math
import os
import re
import xml.etree.ElementTree as ET

from mifit.fds.binary import parse_header
from mifit.fds.ids import GPS
from mifit.fds.layouts import LAYOUTS, decode


def b64(text):
    if not isinstance(text,str) or not re.fullmatch(r'[a-zA-Z0-9_-]+={0,2}',text):
        raise ValueError('Bad encoding')
    return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))


def decrypt(body,key_text):
    """Windows CNG AES-CBC with padding. No key or ciphertext is persisted."""
    text = body.decode('ascii').strip()
    ciphertext = b64(json.loads(text) if text.startswith('"') else text)
    key = b64(key_text)
    if len(key) not in (16,24,32) or not ciphertext or len(ciphertext)%16:
        raise ValueError('Invalid ciphertext')
    return _cbc(ciphertext,key,encrypt=False)


def encode_original(plain,key_text):
    """Encode original FDS bytes in the Global client's JSON string envelope."""
    key = b64(key_text)
    if len(key)!=16 or not isinstance(plain,bytes) or not plain:
        raise ValueError('Invalid input')
    ciphertext = _cbc(plain,key,encrypt=True)
    text = base64.urlsafe_b64encode(ciphertext).rstrip(b'=').decode('ascii')
    return json.dumps(text).encode('ascii')


def _cbc(data,key,*,encrypt):
    if os.name != 'nt':
        raise OSError('Windows required')
    bcrypt = ctypes.WinDLL('bcrypt.dll',winmode=0x800)
    ptr,word = ctypes.c_void_p,ctypes.c_ulong
    def call(name,types,*args):
        method = getattr(bcrypt,name)
        method.argtypes = types
        method.restype = ctypes.c_long
        if method(*args)!=0:
            raise ValueError('AES operation failed')
    provider,handle = ptr(),ptr()
    size = word()
    mode = ctypes.create_unicode_buffer('ChainingModeCBC')
    iv = ctypes.create_string_buffer(b'1234567887654321')
    output = ctypes.create_string_buffer(len(data)+(16 if encrypt else 0))
    secret = ctypes.create_string_buffer(key)
    try:
        call('BCryptOpenAlgorithmProvider',[ptr,ctypes.c_wchar_p,ptr,word],
             ctypes.byref(provider),'AES',None,0)
        call('BCryptSetProperty',[ptr,ctypes.c_wchar_p,ptr,word,word],
             provider,'ChainingMode',mode,ctypes.sizeof(mode),0)
        call('BCryptGenerateSymmetricKey',[ptr,ptr,ptr,word,ptr,word,word],
             provider,ctypes.byref(handle),None,0,secret,len(key),0)
        call('BCryptEncrypt' if encrypt else 'BCryptDecrypt',
             [ptr,ptr,word,ptr,ptr,word,ptr,word,ptr,word],
             handle,data,len(data),None,iv,16,output,len(output),ctypes.byref(size),1)
        return output.raw[:size.value]
    finally:
        ctypes.memset(secret,0,len(secret))
        ctypes.memset(output,0,len(output))
        if handle.value:
            bcrypt.BCryptDestroyKey(handle)
        if provider.value:
            bcrypt.BCryptCloseAlgorithmProvider(provider,0)


def track(plain,ref,start,end):
    header = parse_header(plain,GPS)
    if (header.timestamp,header.timezone,header.proto_type,header.mode)!=(
            ref.timestamp,ref.tz15,ref.proto,0):
        raise ValueError('Wrong workout')
    layout = LAYOUTS.get((ref.proto,GPS,header.version))
    if not layout or not header.validity:
        raise ValueError('Unknown layout')
    result = decode(plain,header,layout)
    if result.trailing_bytes:
        raise ValueError('Truncated track')
    segments = []
    prev = None
    for p in result.raw['gpsPoints']:
        t,lat,lon = (p.get(k) for k in ('time','latitude','longitude'))
        if (type(t) is not int or not start<=t<=end or (prev is not None and t<prev)
                or type(lat) is not float or type(lon) is not float
                or not -90<=lat<=90 or not -180<=lon<=180 or (lat==0 and lon==0)):
            raise ValueError('Invalid point')
        if prev is None or t-prev>60:
            segments.append([])
        segments[-1].append((t,lat,lon))
        prev = t
    if not any(len(s)>=2 for s in segments):
        raise ValueError('No continuous GPS')
    return segments


def gpx(segments):
    root = ET.Element('gpx',xmlns='http://www.topografix.com/GPX/1/1',
                      version='1.1',creator='Mi Fitness Migrator')
    track_element = ET.SubElement(root,'trk')
    for points in segments:
        seg = ET.SubElement(track_element,'trkseg')
        for t,lat,lon in points:
            node = ET.SubElement(seg,'trkpt',lat=f'{lat:.9f}',lon=f'{lon:.9f}')
            ET.SubElement(node,'time').text = datetime.fromtimestamp(t,timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    return ET.tostring(root,encoding='utf-8',xml_declaration=True)


def project(segments):
    """Local geographic projection, north up. No tile or geocoding service."""
    _,lat0,lon0 = segments[0][0]
    ratio = math.cos(math.radians(lat0))
    flat = [[(((lon-lon0+180)%360-180)*ratio,lat0-lat) for _,lat,lon in seg]
            for seg in segments]
    xs,ys = zip(*(xy for segment in flat for xy in segment))
    x0,y0 = (min(xs)+max(xs))/2,(min(ys)+max(ys))/2
    scale = min(820/max(max(xs)-min(xs),1e-8),500/max(max(ys)-min(ys),1e-8))
    return [[(round((x-x0)*scale+450,2),round((y-y0)*scale+290,2)) for x,y in seg]
            for seg in flat]


def export(folder,routes):
    """Write a new folder only after validation, never overwrite an earlier export."""
    folder.mkdir(mode=0o700,parents=True,exist_ok=False)
    buttons = []
    tracks = []
    for number,(day,segments) in enumerate(routes,1):
        name = f'route-{number:02}.gpx'
        with (folder/name).open('xb') as f:
            f.write(gpx(segments))
        buttons.append(f'<option value="{number-1}">Workout {number:02} · {day:%Y-%m-%d}</option>')
        tracks.append(project(segments))
    html = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'none'; base-uri 'none'">
<title>Mi Fitness routes</title>
<style>
body{background:#101b23;color:#ebf5fa;max-width:980px;margin:3vh auto;padding:0 4vw;font:16px system-ui}
h1{font-size:clamp(24px,4vw,38px);margin-bottom:12px}p{color:#b5cbd6;line-height:1.6}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:20px 0}select,a,button{font:inherit;color:inherit;background:#223745;border-radius:10px;border:1px solid #3e5460;padding:9px 14px;cursor:pointer}
a{color:#5be0cc;text-decoration:none}svg{display:block;width:100%;background:#142733;border:1px solid #33505a;border-radius:16px;touch-action:none;cursor:grab}
small{letter-spacing:.14em;color:#65daca}b{color:#59dbc7}strong{color:#ffc460}
</style><small>MI FITNESS  /  OFFLINE GPS</small><h1>Workout routes</h1>
<nav><select id="list" aria-label="Workout">OPTIONS</select><a id="file" download>Download GPX</a>
<button id="plus" aria-label="Zoom in">＋</button><button id="minus" aria-label="Zoom out">−</button>
<button id="reset">Fit to view</button></nav>
<svg id="view" viewBox="0 0 900 580" role="img" aria-label="GPS route diagram"></svg>
<p><b>● Start</b>　<strong>■ Finish</strong>　↑ North　·　Drag to pan and scroll to zoom.</p>
<p>This offline diagram plots the original GPS points without a street map. Gaps longer than one minute separate route segments. Keep this page and the GPX files private.</p>
<script>
const tracks=TRACKS, view=document.getElementById('view'),list=document.getElementById('list')
let scale=1,x=0,y=0,drag
function refresh(){view.setAttribute('viewBox',[x,y,900/scale,580/scale].join(' '))}
function zoom(v){let s=Math.min(30,Math.max(1,scale*v));x+=450*(1/scale-1/s);y+=290*(1/scale-1/s);scale=s;refresh()}
function fit(){scale=1;x=y=0;refresh()}
function select(){
 let t=tracks[+list.value],a=t[0][0],b=t.at(-1).at(-1)
 document.getElementById('file').href='route-'+String(+list.value+1).padStart(2,'0')+'.gpx'
 view.innerHTML=t.map(p=>'<polyline fill="none" stroke="#5be0cc" stroke-linejoin="round" stroke-width="3" vector-effect="non-scaling-stroke" points="'+p.map(q=>q.join(',')).join(' ')+'"/>').join('')+
 '<circle cx="'+a[0]+'" cy="'+a[1]+'" r="8" stroke="#102029" stroke-width="3" fill="#59dbc7"/><rect x="'+(b[0]-5)+'" y="'+(b[1]-5)+'" width="10" height="10" fill="#ffc460"/>'
 fit()
}
list.onchange=select
document.getElementById('plus').onclick=()=>zoom(1.5)
document.getElementById('minus').onclick=()=>zoom(1/1.5)
document.getElementById('reset').onclick=fit
view.onwheel=e=>{e.preventDefault();zoom(e.deltaY<0?1.2:1/1.2)}
view.onpointerdown=e=>{view.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,x,y]}
view.onpointermove=e=>{if(drag){let r=900/(scale*view.clientWidth);x=drag[2]+(drag[0]-e.clientX)*r;y=drag[3]+(drag[1]-e.clientY)*r;refresh()}}
view.onlostpointercapture=()=>drag=null
select()</script></html>""".replace('OPTIONS',''.join(buttons)).replace('TRACKS',json.dumps(tracks,allow_nan=False))
    with (folder/'index.html').open('x',encoding='utf-8') as f:
        f.write(html)
