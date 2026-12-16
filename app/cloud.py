"""Historical cloud pilot. One user-approved sleep session. No background sync."""
import sys, os, time, json, getpass, uuid, logging
from pathlib import Path
from urllib.parse import urlsplit
from dataclasses import replace
APP=Path(__file__).resolve().parent
sys.path[:0]=[str(APP),str(APP/'vendor')]
import check_global as c
from check_global import require, Stop
import requests, qrcode
from login_window import auth_window
from project_version import DISPLAY_NAME
from mifit.auth import qr
from mifit.transport import Transport
from mifit import crypto
from mifit.errors import NotificationRequiredError,AuthError,ApiError

HOST='https://sg.hlth.io.mi.com'
ROOT=HOST+'/app/v1/'
RAW='data/get_fitness_data_by_time'
DAILY='data/get_aggregated_fitness_data_by_time'
PUT='data/up_fitness_data'
ONE_DAY=86400

def xiaomi_url(url):
    p=urlsplit(url)
    require(p.scheme=='https' and p.netloc==p.hostname and p.hostname and
        p.hostname.endswith(('.xiaomi.com','.mi.com')) and not p.fragment,'LOGIN_DOMAIN')
    return url

class LoginHTTP:
    def __init__(self,http,cancel=None):self.http=http;self.cancel=cancel
    def get(self,url,**options):
        if self.cancel and self.cancel.is_set():raise Stop('CANCELLED')
        options['allow_redirects']=False
        return self.http.get(xiaomi_url(url),**options)

def show_qr(url,unused):
    xiaomi_url(url)
    code=qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L,border=4)
    code.add_data(url)
    code.make(fit=True)
    print('Scan the QR code with the Xiaomi Account scanner. Waiting for confirmation.',flush=True)
    code.print_ascii(out=sys.stdout,invert=True)

def login_error(e):
    if isinstance(e,Stop):return str(e)
    if isinstance(e,NotificationRequiredError):return 'XIAOMI_EXTRA_CONFIRMATION'
    if isinstance(e,ApiError) and type(e.code) is int:return 'API_'+str(e.code)
    if isinstance(e,requests.Timeout):return 'TIMEOUT'
    return type(e).__name__

def authorize(uid):
    try:
        import tkinter
    except ImportError:
        input('Open the scanner on your phone, then press Enter to generate a code: ')
        return login(uid)
    try:return auth_window(login,uid,login_error,Stop)
    except tkinter.TclError:raise Stop('TK_DISPLAY')

def login(uid,notify=None,cancel=None):
    with requests.Session() as http:
        http.trust_env=False
        session=qr.login_qr(http=LoginHTTP(http,cancel),on_qr=notify or show_qr)
    require(str(session.user_id)==uid and session.is_valid(),'WRONG_ACCOUNT')
    # Account country need not be the data region. Only query SG as selected
    # by the user, and require the original SG markers before any upload.
    return replace(session,region='sg',pass_token='',extra_cookies={})

class ReadHTTP:
    def __init__(self,http):
        self.http=http
        self.requests=0
    def get(self,url,**kw):
        require(url in (ROOT+RAW,ROOT+DAILY),'READ_ROUTE')
        require(self.requests<24,'READ_LIMIT')
        self.requests+=1
        r=self.http.get(url,allow_redirects=False,verify=True,**kw)
        require(r.status_code==200,'GET_HTTP_'+str(int(r.status_code)))
        return r

class SG:
    def __init__(self,session,http):
        require(session.region=='sg' and not session.pass_token,'REGION')
        self.session=session
        self.http=http
        self.getter=Transport(session,http=ReadHTTP(http),delay_s=0.55,renew=None,max_renewals=0)
        self.sent=False
    def rows(self,route,params):
        require(route in (RAW,DAILY),'READ_ROUTE')
        seen=set()
        for page in range(8):
            resp=self.getter.get_json(route,params)
            require(type(resp.get('code')) is int and resp['code']==0,'READ_RESPONSE')
            result=resp.get('result')
            require(isinstance(result,dict) and type(result.get('data_list')) is list,'READ_SHAPE')
            for r in result['data_list']:
                require(isinstance(r,dict) and r.get('key',params['key'])==params['key'],'READ_ROW')
                require(str(r.get('uid',self.session.user_id))==str(self.session.user_id),'WRONG_OWNER')
                require(r.get('deleted') in (None,False),'TOMBSTONE')
                yield r
            more=result.get('has_more',False)
            require(type(more) is bool,'PAGING_SHAPE')
            if not more:
                require('has_more' in result or not result.get('next_key'),'PAGING_UNCLEAR')
                return
            nxt=result.get('next_key')
            require(type(nxt) in (str,int) and nxt and nxt not in seen,'PAGING_STALLED')
            seen.add(nxt)
            params=dict(params,next_key=nxt)
        raise Stop('PARTIAL_READ')
    def raw(self,key,start,end):
        for row in self.rows(RAW,dict(key=key,start_time=start-ONE_DAY,end_time=end,reverse=True)):
            t=c.stamp(row.get('time'))
            if start<=t<=end:
                sid=row.get('sid')
                require(type(sid) in (str,int) and sid and 'value' in row,'RAW_SHAPE')
                yield key,t,str(sid),row['value']
    def daily(self,plan):
        from datetime import datetime, timezone
        d=c.day(plan['b'])
        t=int(datetime(d.year,d.month,d.day,tzinfo=timezone.utc).timestamp())
        for row in self.rows(DAILY,dict(key='sleep',tag='daily_report',start_time=t-2*ONE_DAY,
                                          end_time=t+ONE_DAY,reverse=True,limit=50)):
            yield 'sleep',c.stamp(row.get('time'))
    def post_one(self,body):
        require(not self.sent,'REPEAT_BLOCKED')
        self.sent=True
        require(type(body.get('data_list')) is list and len(body['data_list'])==1 and
                body['data_list'][0]['key']=='sleep' and 'deleted' not in body['data_list'][0],
                'SCOPE')
        nonce=crypto.generate_nonce()
        data=json.dumps(body,ensure_ascii=False,separators=(',',':'),allow_nan=False)
        params=crypto.encrypt_query_params(method='POST',path=urlsplit(ROOT+PUT).path,
            params={'data':data},nonce=nonce,ssecurity=self.session.ssecurity)
        response=self.http.post(ROOT+PUT,data=params,headers=self.getter._headers(),
             timeout=(10,35),allow_redirects=False,verify=True)
        if response.status_code!=200:return 'HTTP_'+str(int(response.status_code))
        res=crypto.decrypt_response_payload(response.text,nonce,self.session.ssecurity)
        code=res.get('code')
        if type(code) is not int:return 'BAD_ACK'
        if code!=0:return 'API_'+str(code)
        return 'ACK' if res.get('result') is True else 'UNCONFIRMED'

def target(api,p):
    # Include the entire UTC+7 wake day and adjacent days, across every SID.
    start=c.bounds(c.day(p['a']))[0]-ONE_DAY
    end=c.bounds(c.day(p['b']))[1]+ONE_DAY
    records=list(api.raw('sleep',start,end))
    conflicts=exact=0
    for _,ts,sid,raw in records:
        obj=c.valid_object(raw)
        a,b=c.sleep_interval(ts,obj)
        if b==p['b'] and sid==p['sid'] and c.m.digest(c.m.canonical(obj))==p['content']:
            exact+=1
        elif (a<p['b'] and b>p['a']) or c.day(b)==c.day(p['b']):conflicts+=1
    if conflicts or exact>1:return 'CONFLICT'
    if exact:return 'EXACT'
    if list(api.daily(p)):return 'DAILY_PRESENT'
    return 'EMPTY'

def verify_markers(api,p):
    minimum=min(x[1] for x in p['markers'])
    rows=[row for k in c.ANCHORS for row in api.raw(k,minimum,p['last']+1)]
    require(c.compare(p,rows)['status']!='INCONCLUSIVE_MARKERS','SG_MARKERS')

def make_body(p,client_id):
    row=c.m.profile.draft('fitness',p['sid'],'sleep','',p['b'],p['raw'])
    obj=c.valid_object(row['value'])
    require(c.sleep_interval(row['time'],obj)==(p['a'],p['b']) and row.get('zone_offset')==25200
            and c.m.digest(c.m.canonical(obj))==p['content'] and obj.get('items'),'BAD_SOURCE')
    return {'phone_id':client_id,'data_list':[row]}

def remember(path):
    # Reserve before POST. Never delete on failure, timeout or interruption.
    try:
        with path.open('x',encoding='ascii') as f:
            f.write('ATTEMPT_RESERVED\n')
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError:
        raise Stop('PREVIOUS_ATTEMPT') from None

def run_once(api,p,folder,log=None):
    def note(event):
        if log is not None:log.record(event)
    identifier=c.m.digest(c.m.canonical(['sg',p['uid'],p['sid'],'sleep',p['b']]))
    receipt=folder/(identifier+'.lock')
    verify_markers(api,p)
    note('MARKERS_OK')
    before=target(api,p)
    if before=='EXACT':
        note('ALREADY_PRESENT')
        return 'ALREADY_PRESENT'
    require(before=='EMPTY',before)
    require(not receipt.exists(),'PREVIOUS_ATTEMPT')
    # A new local client has its own identifier, never copy a handset's OAID.
    body=make_body(p,uuid.uuid4().hex)
    remember(receipt)
    note("RESERVED")
    try:
        ack=api.post_one(body)
    except Exception:
        ack='UNCERTAIN'
    note({'ACK':'POST_ACK','UNCONFIRMED':'POST_UNCONFIRMED'}.get(ack,'POST_OTHER'))
    print('Upload response',ack,'• Checking SG. The upload will not be repeated.',flush=True)
    state='UNREADABLE'
    for wait in (2,6,12):
        time.sleep(wait)
        try:state=target(api,p)
        except Exception:break
        if state!='EMPTY':break
    status='VERIFIED_RAW' if state=='EXACT' else 'NOT_VERIFIED_'+state
    note('VERIFIED_RAW' if state=='EXACT' else 'NOT_VERIFIED')
    return status+' '+ack

def local_state():
    root=Path(os.environ['LOCALAPPDATA']) if os.name=='nt' else Path.home()/'.local'/'state'
    path=root/'MiFitness06'
    path.mkdir(parents=True,exist_ok=True,mode=0o700)
    return path

def main(paths,log):
    logging.disable(logging.CRITICAL)
    stage='ZIP'
    print(f'{DISPLAY_NAME}  •  LIVE UPLOAD OF ONE SLEEP SESSION TO XIAOMI SG')
    try:
        require(sys.stdin.isatty() and sys.stdout.isatty(),'LOCAL_CONSOLE')
        cn,sg=paths
        pw=getpass.getpass('Original ZIP password (never enter your Xiaomi password): ').encode()
        print('Reading both ZIPs. Open the Xiaomi Account scanner while you wait for the QR code.',flush=True)
        p=c.inspect_pair(cn,sg,pw)
        with c.m.openzip(sg,pw) as archive:
            check=c.snapshot(p,archive)
            require(check['status'] in ('STALE_OR_INCOMPLETE','NOT_SEEN_IN_SNAPSHOT'),'ZIP_CONFLICT')
        del pw
        log.record("ZIP_READY")
        folder=local_state()
        print('Wake date in Vietnam',c.day(p['b']).strftime('%Y-%m-%d'))
        print('This is a third-party tool. Sign in only if you agree to send this sample to Xiaomi SG.')
        print('After QR confirmation, the tool checks your account and SG records.')
        print('If the session is missing and the checks pass, one sleep session will be uploaded automatically. There is no verified rollback.')
        print('Close the window before scanning to cancel. Never share your QR code or password.')
        stage='QR'
        log.record('AUTH_START')
        session=authorize(p['uid'])
        log.record('AUTH_OK')
        stage='SG'
        with requests.Session() as http:
            http.trust_env=False
            print('Checking SG markers and the sleep session...',flush=True)
            result=run_once(SG(session,http),p,folder,log)
        print('RESULT',result)
        return 0 if result.startswith(('ALREADY_PRESENT','VERIFIED_RAW')) else 3
    except Stop as e: reason=str(e)
    except NotificationRequiredError:reason='XIAOMI_EXTRA_CONFIRMATION'
    except AuthError:reason='AUTH'
    except ApiError as e:reason='API_'+(str(e.code) if type(getattr(e,'code',None)) is int else 'ERROR')
    except (KeyboardInterrupt,EOFError):reason='INTERRUPTED'
    except Exception as e:reason=type(e).__name__
    log.record('STOP',stage=stage,reason=reason)
    print('RESULT STOP',stage,reason)
    return 2
if __name__=='__main__':sys.exit('Use run.py from the project root.')
