"""Read-only Xiaomi FDS access. Never use links from export CSVs."""
from datetime import datetime
import re
import time
from urllib.parse import urlsplit

import check_global as c
import cloud
from mifit.fds.ids import FileRef, GPS, suffix, server_key
from mifit.transport import Transport
import routes
import sg_workouts

LINK = 'service/gen_download_url'
CN_ROOT = 'https://hlth.io.mi.com/'
MAX_BODY = 16*1024*1024


class ChinaReader(sg_workouts.SportReader):
    """Only CN workout summaries and the signed file lookup, never an upload."""
    region = "cn"
    root = CN_ROOT

    def __init__(self,session,http,uid):
        self.session = session
        self.http = http
        self.uid = uid
        self.used = 0
        self.validate_session()
        self.getter = Transport(session,http=self,delay_s=.65,renew=None,max_renewals=0)

    def validate_session(self):
        c.require(self.session.region==self.region and not self.session.pass_token,'REGION')
        c.require(self.session.is_valid() and str(self.session.user_id)==self.uid,'WRONG_ACCOUNT')

    def get(self,url,**kw):
        self.validate_session()
        c.require(url in (self.root+'app/v1/'+sg_workouts.READ,self.root+'healthapp/'+LINK),'READ_ROUTE')
        c.require(self.used<230,'READ_LIMIT')
        self.used += 1
        reply = self.http.get(url,allow_redirects=False,verify=True,**kw)
        c.require(reply.status_code==200,'READ_RESPONSE')
        return reply


class SingaporeReader(ChinaReader):
    """Independently check which attachments SG can already resolve."""
    region = 'sg'
    root = cloud.HOST+'/'


def reference(row):
    obj = c.valid_object(row.raw)
    if type(obj.get('time')) is not int or type(obj.get('proto_type')) is not int:
        return None
    if not 0 <= obj['proto_type'] <= 31 or obj.get('timezone')!=28:
        return None
    return FileRef(row.sid,c.stamp(obj['time']),obj['timezone'],obj['proto_type'],GPS)


def links(reader,refs):
    if not refs:
        return {}
    c.require(0<len(refs)<=50 and len({r.sid for r in refs})==1 and
              len({server_key(r) for r in refs})==len(refs),'BATCH_SCOPE')
    answer = {}
    for i in range(0,len(refs),7):
        part = refs[i:i+7]
        data = dict(did=part[0].sid,items=[dict(timestamp=r.timestamp,suffix=suffix(r)) for r in part])
        response = reader.getter.get_json(LINK,data,sign_path='/'+LINK,base_path='healthapp/')
        result = response.get('result')
        c.require(type(response.get('code')) is int and response['code']==0
                  and type(result) is dict,'READ_SHAPE')
        for r in part:
            item = result.get(server_key(r))
            if isinstance(item,dict) and type(item.get('obj_key')) is str and item['obj_key']:
                answer[r] = item
    return answer


def allowed_url(url):
    if type(url) is not str or not url.isascii() or any(ord(k)<33 or ord(k)==127 for k in url):
        return False
    try:
        u = urlsplit(url)
        return (u.scheme=='https' and u.netloc==u.hostname and not u.fragment and
                '\\' not in url and len(u.netloc)<=253 and
                bool(re.fullmatch(r'(?:[a-z0-9-]{1,63}\.)+fds\.api\.xiaomi\.com',u.netloc)))
    except ValueError:
        return False


def download(item):
    url = item.get('url')
    c.require(allowed_url(url) and item.get('method')=='GET','READ_ROUTE')
    time.sleep(.6)
    with cloud.requests.Session() as http:
        http.trust_env = False
        with http.get(url,stream=True,timeout=(10,30),allow_redirects=False,verify=True) as reply:
            c.require(reply.status_code==200 and
                      int(reply.headers.get('Content-Length',0))<=MAX_BODY,'READ_RESPONSE')
            data = bytearray()
            for chunk in reply.iter_content(65536):
                c.require(len(data)+len(chunk)<=MAX_BODY,'READ_LIMIT')
                data.extend(chunk)
    return routes.decrypt(bytes(data),item['obj_key'])


def recover(plan,session,root,log,*,inspect=False):
    uid = plan.pilot['uid']
    c.require(str(session.user_id)==uid and session.region=='sg','WRONG_ACCOUNT')
    refs = {}
    c.require(len(plan.sport)<=50,'READ_LIMIT')
    for row in plan.sport:
        c.require(row.uid==uid and row.sid==plan.pilot['sid'],'WRONG_OWNER')
        ref = reference(row)
        if ref:
            c.require(ref not in refs,'BATCH_SCOPE')
            refs[ref] = row
    log.record('GPS_PLAN',sport=len(plan.sport),references=len(refs))
    print('Workouts with GPS lookup information',len(refs),'/',len(plan.sport),flush=True)
    if not refs:
        return
    with cloud.requests.Session() as http:
        http.trust_env = False
        china = ChinaReader(cloud.replace(session,region='cn'),http,uid)
        valid = [ref for ref,row in refs.items() if china.check(row)=='exact']
        log.record('CN_READY',verified=len(valid),conflict=len(refs)-len(valid))
        if not valid:
            return
        files = links(china,valid)
    log.record('GPS_AVAILABLE',available=len(files))
    print('GPS files with keys found in China',len(files),flush=True)
    if inspect:
        return
    decoded = []
    failed = blocked = invalid = 0
    for ref,item in files.items():
        row = refs[ref]
        end = c.valid_object(row.raw)['end_time']
        if not allowed_url(item.get('url')) or item.get('method')!='GET':
            blocked += 1
            continue
        try:
            plain = download(item)
        except (ValueError,KeyError,TypeError,c.Stop,OSError):
            failed += 1
            continue
        try:
            segments = routes.track(plain,ref,row.ts,end)
        except (ValueError,KeyError,TypeError):
            invalid += 1
        else:
            decoded.append((c.day(row.ts),segments))
    if decoded:
        folder = root/'data'/'routes'/datetime.now().strftime('%Y%m%d-%H%M%S')
        routes.export(folder,sorted(decoded,key=lambda pair:pair[0]))
        print('Open the private route viewer at',folder.relative_to(root)/'index.html')
    log.record('GPS_DONE',exported=len(decoded),blocked=blocked,download_failed=failed,invalid_gps=invalid)
    failed += blocked+invalid
    print('GPX files exported',len(decoded),'• unreadable files',failed,flush=True)

    with cloud.requests.Session() as http:
        http.trust_env = False
        sg = SingaporeReader(session,http,uid)
        found = links(sg,valid)
        log.record('GPS_SG',references=len(valid),available=len(found))
        print('SG returned file keys for',len(found),'workouts. No GPS data was uploaded.',flush=True)
