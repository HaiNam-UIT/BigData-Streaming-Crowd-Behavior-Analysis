"""Private local app for manual Plaza review. All persistent writes stay in this run."""
import argparse
import base64
from datetime import date, datetime
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from contextlib import closing
from pathlib import Path
import re
import secrets
import sqlite3
import sys
import tempfile
import threading
import unicodedata
from urllib.parse import urlsplit
from urllib.request import urlopen
import webbrowser
import zipfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
import yaml
from evaluation.manual_forecast import grid, CAMS, KEY, person_ticks, META
from evaluation.manual_alerts import FIELDS
from evaluation.human_review import write, identify
from spatial.plaza import Camera, load_config, on_grid

from annotation.review_video import settings_for_review
MOVIES = ROOT / 'data/own_data/plaza_01/session_001/processed'
MODES = ('forecast', 'alerts')
LABELS = ('yes', 'no', 'uncertain')
VERSION = '1.0'
N = len(CAMS) * (60 + 35)
LOCK = threading.RLock()
ASSETS = {'': 'index.html', 'app.js': 'app.js', 'style.css': 'style.css'}
MEDIA = {}
CAL = {}
SLOTS = {}

def check(condition, reason='Dữ liệu chưa hợp lệ.'):
    if not condition:
        raise ValueError(reason)

def load_settings():
    cfg = settings_for_review()
    geo = yaml.safe_load((ROOT / 'configs/geometry.yaml').read_text('utf8'))
    videos = yaml.safe_load((ROOT / 'producer/video_sources.yaml').read_text('utf8'))
    calibration = load_config()['cameras']
    check(sorted(cfg) == list(CAMS))
    for cam in CAMS:
        c = cfg[cam]
        check(c['windows'] == list(grid([cam])))
        line, = [v for v in geo['lines'] if v['camera_id']==cam and v['line_type']=='flow']
        src, = [v for v in videos['cameras'] if v['camera_id']==cam]
        path = MOVIES / c['video']
        check(path.is_file() and path == ROOT/src['file'] and path.parent == MOVIES)
        check(src['zone_id']==c['zone'] and c['line']==line and c['area']>0)
        check(base64.b64decode(c['mask']).startswith(b'\x89PNG'))
        MEDIA[cam] = path
        CAL[cam] = Camera(calibration[cam])
        for mode in MODES:
            for i, w in enumerate(c['windows']):
                if mode == 'forecast' or w['start_tick'] >= 17400:
                    SLOTS[f'{mode}/{cam}/{i}'] = w
    check(len(SLOTS) == N)
    return cfg

def circle(cam, u, v):
    camera = CAL[cam]
    xy = camera.to_ground([[float(u), float(v)]])
    check(on_grid(xy)[0], 'Chọn mặt đất trong khu vực đã hiệu chuẩn.')
    a = np.linspace(0, 2*np.pi, 145)
    ring = camera.to_image(xy + 1.5 * np.column_stack([np.cos(a), np.sin(a)]))
    return [[round(float(x), 2), round(float(y), 2)] if np.isfinite([x,y]).all() else None for x,y in ring]

def text_name(value):
    check(isinstance(value,str))
    name = unicodedata.normalize('NFC',' '.join(value.split()))
    check(1<=len(name)<=60 and name[0].isalnum() and all(c.isalnum() or c in ' -_.' for c in name),
          'Nhập tên người ghi, bắt đầu bằng chữ hoặc số.')
    check(not re.search(r'\b(ai|codex|chatgpt|dot-ai)\b|^automated_model_',name,re.I), 'Cần tên người đếm.')
    return name

def forecast(row):
    steps = row['steps']
    hits = row['hits']
    check(isinstance(steps,dict) and len(steps)<=100 and isinstance(hits,list) and len(hits)<=1000)
    check(all(re.fullmatch(r'0|[1-9]\d?',t) and type(n) is int and 0<=n<=999 for t,n in steps.items()))
    check(all(type(v) is list and len(v)==2 and type(v[0]) is int and 0<=v[0]<100 and v[1] in ('F','R') for v in hits))
    check(not steps or '0' in steps,'Cần số người đầu đoạn.')
    entry = ', '.join(f'{t}:{steps[t]}' for t in sorted(steps,key=int))
    result = dict(steps=steps,hits=hits,entry=entry,person_ticks=person_ticks(entry) if entry else None,
                  forward=sum(h[1]=='F' for h in hits),reverse=sum(h[1]=='R' for h in hits))
    return result

def dependencies(rows, cam, i):
    # Only the reviewer's seven confirmed hand counts can supply an alert comparison.
    fs = [rows.get(f'forecast/{cam}/{k}', {}) for k in range(i-6, i+1)]
    if not all(r.get('done') for r in fs):
        return ''
    return json.dumps([[r[k] for k in ('person_ticks','forward','reverse')] for r in fs],separators=(',',':'))

def normalize(rows, key, doc, name):
    check(key in SLOTS and type(doc) is dict and type(doc['done']) is bool)
    mode,cam,i = key.split('/')
    notes = doc.get('notes','')
    check(isinstance(notes,str) and len(notes)<=1800 and '\x00' not in notes)
    row = dict(**SLOTS[key],reviewer=name,date_yyyy_mm_dd=date.today().isoformat(),
               guideline_version=VERSION,notes=notes, done=doc['done'])
    if mode=='forecast':
        row.update(forecast(doc))
        check(not row['done'] or row['entry'],'Hãy ghi số người ở khung 0.')
    else:
        for f in FIELDS:
            check(doc[f] in LABELS or (doc[f]=='' and not row['done']),'Chọn đủ ba loại sự kiện.')
            row[f]=doc[f]
        row['source'] = dependencies(rows,cam,int(i))
    return row

def apply_record(rows,key,record):
    rows[key] = record
    changed = {key: record}
    mode, cam, idx = key.split('/')
    if mode=='forecast':
        for i in range(max(25,int(idx)), min(60,int(idx)+7)):
            other = f'alerts/{cam}/{i}'
            alert = rows.get(other)
            if alert and alert['done'] and alert.get('source')!=dependencies(rows,cam,i):
                alert.update(done=False, recheck=True)
                changed[other]=alert
    return changed

def make_export(folder, name, rows):
    # Never turn an untouched or unconfirmed sample into a zero or a negative.
    confirmed = {k:v for k,v in rows.items() if v['done']}
    check(confirmed,'Chưa có đoạn nào được xác nhận để xuất.')
    identify(list(confirmed.values()))
    tag = 'Day_du' if len(confirmed)==N else 'Ban_nhap'
    folder.mkdir(parents=True,exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d_%H%M%S_%f')
    title = f'{tag}_{stamp}'
    target = folder/title
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        staging = Path(temp)/title
        staging.mkdir()
        for mode in MODES:
            extra = ['person_ticks','forward','reverse','entry'] if mode=='forecast' else FIELDS
            fields = KEY + extra + META
            for cam in CAMS:
                batch=[]
                for k,window in SLOTS.items():
                    if not k.startswith(f'{mode}/{cam}/'):
                        continue
                    row = confirmed.get(k,window)
                    if k in confirmed:
                        tested=normalize(rows,k,row,name)
                        check(all(tested[t]==row[t] for t in KEY+extra))
                        if mode=='alerts' and row.get('source'):
                            check(row['source']==tested['source'],'Có đoạn cần xác nhận lại.')
                    item={f:row.get(f,'') for f in fields}
                    if item['notes'].lstrip().startswith(('=','+','-','@')):
                        item['notes']="'"+item['notes']
                    batch.append(item)
                check(len(batch)==(60 if mode=='forecast' else 35))
                write(staging/f'{mode}_{cam}.csv',batch,fields)
        staging.rename(target)
    return target, len(confirmed)

class Conflict(Exception):
    pass

class Store:
    def __init__(self, root):
        self.root=root.resolve()
        self.root.mkdir(exist_ok=True)
        self.db=self.root/'tien_do.sqlite'
        meta=self.root/'review.json'
        self.review=json.loads(meta.read_bytes()) if meta.is_file() else None
        with closing(self.connect()) as con, con:
            con.execute('CREATE TABLE IF NOT EXISTS users (uid TEXT PRIMARY KEY, name TEXT, rev INTEGER, last TEXT, nonce TEXT)')
            con.execute('CREATE TABLE IF NOT EXISTS labels (uid TEXT, slot TEXT, doc TEXT, PRIMARY KEY(uid,slot))')
    def connect(self):
        return sqlite3.connect(self.db,timeout=8)
    def request(self, action, body):
        supplied=text_name(body['name'])
        uid=hashlib.sha256(supplied.casefold().encode()).hexdigest()
        if self.review:
            check(self.review['uid']==uid,'Nhập đúng tên người ghi phiên gốc.')
        with LOCK, closing(self.connect()) as con, con:
            con.execute('BEGIN IMMEDIATE')
            user=con.execute('SELECT name,rev,last,nonce FROM users WHERE uid=?',(uid,)).fetchone()
            name,rev,last,nonce=user or (supplied,0,'forecast/CAM01/0','')
            rows={k:json.loads(v) for k,v in con.execute('SELECT slot,doc FROM labels WHERE uid=?',(uid,))}
            if action=='load':
                return dict(name=name,rev=rev,last=last,rows=rows,review=self.review['issues'] if self.review else None)
            check(type(body['rev']) is int)
            if action=='save' and nonce and body['nonce']==nonce and rev==body['rev']+1:
                return dict(rev=rev,changed=rows)
            if body['rev']!=rev:
                raise Conflict()
            if action=='export':
                dst,n=make_export(self.root/'CSV'/uid[:12],name,rows)
                return dict(path=str(dst),count=n,link='zip/'+uid[:12]+'/'+dst.name)
            check(action=='save')
            key=body['key']
            check(isinstance(key,str) and key in SLOTS and re.fullmatch(r'[a-f0-9-]{16,50}',body['nonce']))
            row=normalize(rows,key,body['row'],name)
            changed=apply_record(rows,key,row)
            for k,r in changed.items():
                con.execute('INSERT OR REPLACE INTO labels VALUES(?,?,?)',(uid,k,json.dumps(r,ensure_ascii=False)))
            con.execute('INSERT OR REPLACE INTO users VALUES(?,?,?,?,?)',(uid,name,rev+1,key,body['nonce']))
            return dict(rev=rev+1,changed=changed)

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def route(self):
        path=urlsplit(self.path).path
        if self.headers.get('Host')!=self.server.host or not path.startswith(self.server.prefix):
            return None
        return path[len(self.server.prefix):]

    def headers_for(self,n,mime,status=200):
        self.send_response(status)
        self.send_header('Content-Type',mime)
        self.send_header('Content-Length',str(n))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
    def send(self,data,mime='application/json',status=200):
        if not isinstance(data,bytes):
            data=json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        self.headers_for(len(data),mime,status)
        if mime=='application/zip':
            self.send_header('Content-Disposition','attachment; filename="Plaza_33_34.zip"')
        self.end_headers()
        if self.command!='HEAD':
            self.wfile.write(data)

    def video(self,cam):
        path=MEDIA[cam]
        n=path.stat().st_size
        hdr=self.headers.get('Range')
        lo,hi=0,n-1
        if hdr:
            match=re.fullmatch(r'bytes=(\d{0,16})-(\d{0,16})',hdr)
            if not match or not any(match.groups()):
                return self.send({},status=416)
            a,b=match.groups()
            if a:
                lo=int(a)
                if b:hi=min(int(b),hi)
            else:
                lo=max(0,n-int(b))
            if lo>hi:
                self.headers_for(0,'video/mp4',416)
                self.send_header('Content-Range',f'bytes */{n}')
                self.end_headers()
                return
        left=hi-lo+1
        self.headers_for(left,'video/mp4',206 if hdr else 200)
        self.send_header('Accept-Ranges','bytes')
        if hdr:self.send_header('Content-Range',f'bytes {lo}-{hi}/{n}')
        self.end_headers()
        if self.command=='HEAD':return
        with path.open('rb') as f:
            f.seek(lo)
            while left:
                chunk=f.read(min(256*1024,left))
                if not chunk:break
                self.wfile.write(chunk)
                left-=len(chunk)
    def do_GET(self):
        r=self.route()
        try:
            if r in ASSETS:
                path=HERE/ASSETS[r]
                typ={'.js':'text/javascript','.css':'text/css','.html':'text/html'}[path.suffix]
                return self.send(path.read_bytes(),typ+'; charset=utf-8')
            if r=='config':return self.send(self.server.cfg)
            if r=='health':return self.send({'app':'plaza33-34','run':HERE.name})
            if r and re.fullmatch(r'video/CAM0[1-7]',r):return self.video(r[6:])
            if r and re.fullmatch(r'zip/[a-f0-9]{12}/(Day_du|Ban_nhap)_\d{8}_\d{6}_\d{6}',r):
                folder=self.server.store.root/'CSV'/r[4:]
                files=sorted(folder.glob('*.csv'))
                if len(files)==14:
                    buf=io.BytesIO()
                    with zipfile.ZipFile(buf,'w',compression=zipfile.ZIP_DEFLATED) as z:
                        for p in files:z.write(p,p.name)
                    return self.send(buf.getvalue(),'application/zip')
            self.send({},status=404)
        except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):
            pass
    do_HEAD=do_GET
    def do_POST(self):
        r=self.route()
        if (r not in ('save','load','circle','export') or
            self.headers.get('Origin')!='http://'+self.server.host or
            self.headers.get_content_type()!='application/json'):
            return self.send({},status=403)
        try:
            size=int(self.headers.get('Content-Length','0'))
            check(0<size<=65536)
            body=json.loads(self.rfile.read(size))
            if r=='circle':
                return self.send({'ring':circle(body['cam'],body['x'],body['y'])})
            self.send(self.server.store.request(r,body))
        except Conflict:
            self.send({'error':'Tiến độ đã đổi ở cửa sổ khác. Kiểm tra cửa sổ đó trước khi tải lại.'},status=409)
        except (ValueError,KeyError,TypeError,OverflowError) as e:
            self.send({'error':str(e) if type(e) is ValueError else 'Kiểm tra dữ liệu vừa nhập.'},status=400)
        except (OSError,sqlite3.Error):
            self.send({'error':'Chưa ghi được vào ổ đĩa. Kiểm tra dung lượng, giữ trang và thử lại.'},status=503)

def session_path(name):
    root = (ROOT / "artifacts/runs").resolve()
    check(re.fullmatch(r"[a-zA-Z0-9_-]{1,80}",name), "Invalid session name")
    path = root / ("manual_" + name)
    check(path.resolve()==path)
    return path


def prepare_review(source, folder, reviewer):
    """Only reset disputed fields in a new copy of one reviewer's records."""
    from evaluation.rescore_manual import load_grid, audit, read, write as csv_write
    uid=hashlib.sha256(reviewer.casefold().encode()).hexdigest()
    check((source/'tien_do.sqlite').is_file() and not folder.exists())
    with closing(sqlite3.connect((source/'tien_do.sqlite').as_uri()+'?mode=ro',uri=True)) as con:
        rows={k:json.loads(v) for k,v in con.execute('SELECT slot,doc FROM labels WHERE uid=?',(uid,))}
    check(len(rows)==N and all(d['done'] for d in rows.values()),'Complete all windows first')
    with tempfile.TemporaryDirectory(dir=folder.parent) as tmpdir:
        tmp=Path(tmpdir)
        snapshot,_=make_export(tmp,reviewer,rows)
        snapshot.rename(tmp/'labels')
        config=settings_for_review()
        csv_write(tmp/'cameras.csv',[dict(camera_id=c,area_m2=config[c]['area'],
                  frame_offset=config[c]['windows'][0]['start_frame']-14900) for c in CAMS])
        audit(*load_grid(tmp),tmp)
        issues={}
        for item in read(tmp/'34_consistency.csv'):
            if not item['review']:
                continue
            k='alerts/'+item['camera_id']+'/'+str(int(item['task33_slot'])-1)
            issues[k]={field:rows[k][field] for field in item['review'].split('|')}
            for field in issues[k]:
                rows[k][field]=''
            rows[k].update(recheck=True,done=False)
        check(issues,'No consistency flags to review')
        dst=tmp/'review'
        store=Store(dst)
        with closing(store.connect()) as con, con:
            con.execute('INSERT INTO users VALUES(?,?,?,?,?)',(uid,reviewer,0,next(iter(issues)),''))
            con.executemany('INSERT INTO labels VALUES(?,?,?)',[(uid,k,json.dumps(row)) for k,row in rows.items()])
        (dst/'review.json').write_text(json.dumps(dict(uid=uid,issues=issues)),encoding='utf8')
        dst.rename(folder)


def run():
    ap=argparse.ArgumentParser()
    ap.add_argument('--open',action='store_true')
    ap.add_argument('--session', required=True, help='New or existing directory name under artifacts/runs')
    ap.add_argument('--port', type=int, default=8750)
    ap.add_argument('--review-from', help='Seed a fresh review from one completed session')
    ap.add_argument('--reviewer', help='Only this reviewer can open their review')
    opt=ap.parse_args()
    folder=session_path(opt.session)
    check(1024<=opt.port<=65535)
    if opt.review_from:
        check(opt.reviewer and not folder.exists(), 'Use --reviewer and a new session.')
        prepare_review(session_path(opt.review_from),folder,text_name(opt.reviewer))
    if folder.exists():
        check((folder/'session.txt').exists() or (folder/'review.json').exists(),
              'Target already exists and is not a review session.')
    folder.mkdir(exist_ok=True,parents=True)
    token=folder/'session.txt'
    if not token.exists():
        with token.open('x',encoding='ascii') as f:f.write(secrets.token_hex(16))
    secret=token.read_text('ascii').strip()
    check(re.fullmatch('[0-9a-f]{32}',secret))
    ip='127.0.0.1'
    port=opt.port
    host=f'{ip}:{port}'
    prefix=f'/{secret}/'
    url='http://'+host+prefix
    try:
        srv=ThreadingHTTPServer((ip,port),Handler)
    except OSError:
        with urlopen(url+'health',timeout=3) as f:
            check(json.load(f)=={'app':'plaza33-34','run':HERE.name})
        if opt.open:webbrowser.open(url)
        return
    srv.prefix,srv.host=prefix,host
    srv.cfg=load_settings()
    srv.store=Store(folder)
    print(url,flush=True)
    if opt.open:webbrowser.open(url)
    try:srv.serve_forever()
    except KeyboardInterrupt:pass
    finally:srv.server_close()

if __name__=='__main__':
    run()
