"""Owner-approved SG attachments for verified sport summaries."""
from dataclasses import dataclass
from datetime import datetime
import getpass
import hashlib
import time
from urllib.parse import urlsplit, unquote

import batch
import batch_ledger
import check_global as c
import cloud
import gps_reader as gps
import recovery
import remainder
import routes
from sg_compare import GetOnly

UPLOAD = 'service/gen_upload_url'
LEDGER = 'sg-gps.sqlite'
LIMIT = 6


@dataclass(repr=False)
class Plan:
    pair: str
    pilot: dict
    rows: list


def prepare(paths,pwd):
    c.require((batch_ledger.local_folder()/'sg-workouts.sqlite').is_file(),'BATCH_SCOPE')
    with c.m.classified_pair(*paths,pwd) as (db,cn,uid,sid,fp):
        c.require(not db.execute('SELECT 1 FROM checkpoints WHERE invalid>0').fetchone(),'INVALID_ROWS')
        with c.m.openzip(paths[1],pwd) as sg:
            pilot = c.source_plan(cn,sg)
        c.require((uid,sid)==(pilot['uid'],pilot['sid']),'WRONG_OWNER')
        pair = c.m.digest(fp)
        with batch_ledger.exclusive('sg-workouts.sqlite') as old:
            verified = recovery.verified(old,pair)
        rows = []
        for fields in db.execute("""SELECT sid,kind,metric,tag,ts,value FROM classified
                 WHERE status='candidate' AND kind='sport' ORDER BY ts DESC,identity"""):
            r = batch.Record(uid,*fields)
            if r.key not in verified:
                continue
            c.require(r.sid==sid and r.content==verified.pop(r.key) and not remainder.sport_issue(r)
                      and c.valid_object(r.raw)['end_time']<pilot['last'],'BATCH_SCOPE')
            if gps.reference(r):
                rows.append(r)
        c.require(not verified and 0<len(rows)<=50 and
                  len({gps.reference(r) for r in rows})==len(rows),'BATCH_SCOPE')
        return Plan(pair,pilot,rows)


class ReadTransport(gps.Transport):
    """New signature for a read that failed before a response. No cursor or ticket retries."""
    def __init__(self,reader,log):
        super().__init__(reader.session,http=reader,delay_s=.65,renew=None,max_renewals=0)
        self.reader = reader
        self.log = log
        self.left = 5

    def get_json(self,endpoint_path,data_obj=None,**kwargs):
        c.require(endpoint_path in (gps.LINK,gps.sg_workouts.READ,cloud.RAW,cloud.DAILY),'READ_ROUTE')
        for delay in (3,8,None):
            self.reader.validate_session()
            try:
                return super().get_json(endpoint_path,data_obj,**kwargs)
            except cloud.requests.RequestException as exc:
                if (type(exc) not in (cloud.requests.ReadTimeout,cloud.requests.ConnectTimeout,
                                      cloud.requests.ConnectionError) or exc.response is not None
                        or 'next_key' in (data_obj or {}) or not delay or self.left<=0):
                    raise
                self.left -= 1
                self.log.record('GPS_RECONNECT')
                print('Connection lost. Reading again in',delay,'seconds. The file will not be sent again.',flush=True)
                time.sleep(delay)


class Ticket:
    """One signed SG request, scoped to a single durable reservation."""
    def __init__(self,sg):
        self.sg = sg
        self.used = False

    def get(self,url,**kw):
        self.sg.validate_session()
        c.require(not self.used and self.sg.session.region=='sg' and
                  url==cloud.HOST+'/healthapp/'+UPLOAD,'READ_ROUTE')
        self.used = True
        reply = self.sg.http.get(url,verify=True,allow_redirects=False,**kw)
        c.require(reply.status_code==200,'READ_RESPONSE')
        return reply


def lookup(reader,ref,*,write=False):
    reader.validate_session()
    c.require(ref.file_type==gps.GPS,'SCOPE')
    path = gps.LINK
    client = reader.getter
    if write:
        c.require(reader.session.region=='sg','REGION')
        client = gps.Transport(reader.session,http=Ticket(reader),delay_s=.65,renew=None,max_renewals=0)
        path = UPLOAD
    body = dict(did=ref.sid,items=[dict(timestamp=ref.timestamp,suffix=gps.suffix(ref))])
    response = client.get_json(path,body,sign_path='/'+path,base_path='healthapp/')
    result = response.get('result')
    key = gps.server_key(ref)
    c.require(type(response.get('code')) is int and response['code']==0 and
              type(result) is dict and set(result)=={key} and type(result[key]) is dict,'READ_SHAPE')
    item = result[key]
    c.require(item.get('method')==('PUT' if write else 'GET'),'GPS_METHOD')
    c.require(gps.allowed_url(item.get('url')),'GPS_HOST')
    parsed = urlsplit(item['url'])
    c.require(parsed.path.strip('/') and parsed.query and
              all(p not in ('.','..') for p in unquote(parsed.path).split('/')),'GPS_OBJECT')
    c.require(item.get('obj_key') is None or type(item['obj_key']) is str,'READ_SHAPE')
    return item


def location(item):
    url = urlsplit(item['url'])
    return url.hostname,unquote(url.path)


def same_object(a,b):
    if a.get('obj_name') and b.get('obj_name') and a['obj_name']!=b['obj_name']:
        return False
    return location(a)==location(b)


def absent(item):
    """An empty key alone cannot authorize overwriting a destination object."""
    c.require(not item.get('obj_key') and item.get('method')=='GET' and
              gps.allowed_url(item.get('url')),'CONFLICT')
    with cloud.requests.Session() as http:
        http.trust_env = False
        with http.get(item['url'],stream=True,timeout=(10,30),verify=True,allow_redirects=False) as reply:
            c.require(reply.status_code!=200,'CONFLICT')
            c.require(reply.status_code==404,'GPS_ABSENCE')


def put_once(sg,ticket,target,plain):
    c.require(ticket.get('method')=='PUT' and gps.allowed_url(ticket.get('url')) and
              same_object(target,ticket),'GPS_OBJECT')
    body = routes.encode_original(plain,ticket.get('obj_key'))
    c.require(len(body)<=gps.MAX_BODY and routes.decrypt(body,ticket['obj_key'])==plain,'GPS_BYTES')
    sg.validate_session()
    c.require(sg.session.region=='sg','REGION')
    with cloud.requests.Session() as http:
        http.trust_env = False
        with http.put(ticket['url'],data=body,headers={'If-None-Match':'*'},stream=True,
                      timeout=(10,45),allow_redirects=False,verify=True) as reply:
            return 200<=reply.status_code<300


def markers(api,plan):
    cloud.verify_markers(api,plan.pilot)
    c.require(cloud.target(api,plan.pilot)=='EXACT','PILOT_MISSING')


def gps_content(plain,row):
    routes.track(plain,gps.reference(row),row.ts,c.valid_object(row.raw)['end_time'])
    return hashlib.sha256(plain).hexdigest()


def verify(sg,db,row,digest,log,*,fresh=False,extra=False):
    for wait in ((2,6,12) if fresh else (0,)):
        time.sleep(wait)
        item = lookup(sg,gps.reference(row))
        if not item.get('obj_key'):
            continue
        raw = gps.download(item)
        c.require(gps_content(raw,row)==digest,'GPS_BYTES')
        c.require(sg.check(row)=='exact','CONFLICT')
        table = 'attachments' if extra else 'pilot'
        with db:
            changed = db.execute(f"""UPDATE {table} SET state='verified'
                       WHERE workout=? AND summary=? AND content=? AND state='reserved'""",
                       (row.key,row.content,digest))
            if not changed.rowcount:
                c.require(not fresh and db.execute(f"""SELECT 1 FROM {table}
                    WHERE workout=? AND summary=? AND content=? AND state='verified'""",
                    (row.key,row.content,digest)).fetchone(),'BATCH_SCOPE')
        log.record('GPS_VERIFIED',verified=1)
        print('GPS file verified against a fresh SG download. The workout still matches the original.')
        return 0
    log.record('NOT_VERIFIED',unresolved=1)
    print('Could not verify the GPS file. Keep the receipt. No automatic retry.')
    return 3


def display(row):
    print('Workout on',datetime.fromtimestamp(row.ts,c.LOCAL).strftime('%Y-%m-%d at %H:%M'),
          '• UTC+7',flush=True)


def check_readers(plan,api,cn,sg):
    for reader,region in ((api,'sg'),(cn,'cn'),(sg,'sg')):
        reader.validate_session()
        c.require(reader.session.region==region and str(reader.session.user_id)==plan.pilot['uid'],
                  'WRONG_ACCOUNT')


def execute(plan,api,cn,sg,db,log,*,review):
    check_readers(plan,api,cn,sg)
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS pilot(
            slot INTEGER PRIMARY KEY CHECK(slot=1),pair TEXT NOT NULL,workout TEXT NOT NULL,
            summary TEXT NOT NULL,content TEXT NOT NULL,approval TEXT NOT NULL,state TEXT NOT NULL)""")
    prior = db.execute("SELECT pair,workout,summary,content FROM pilot WHERE slot=1").fetchone()
    markers(api,plan)
    log.record('MARKERS_OK')
    if prior:
        pair,key,summary,digest = prior
        row = next((r for r in plan.rows if r.key==key),None)
        c.require(pair==plan.pair and row and row.content==summary,'BATCH_SCOPE')
        print('A GPS receipt already exists. Checking SG in read-only mode.')
        display(row)
        return verify(sg,db,row,digest,log)
    for row in plan.rows:
        c.require((row.uid,row.sid)==(plan.pilot['uid'],plan.pilot['sid']),'WRONG_OWNER')
        ref = gps.reference(row)
        if cn.check(row)!='exact':
            continue
        log.record('GPS_SOURCE')
        source = lookup(cn,ref)
        if not source.get('obj_key'):
            continue
        if sg.check(row)!='exact':
            continue
        log.record('GPS_TARGET')
        target = lookup(sg,ref)
        if target.get('obj_key'):
            continue
        c.require(location(source)!=location(target),'GPS_OBJECT')
        absent(target)
        log.record('GPS_MISSING')
        plain = gps.download(source)
        digest = gps_content(plain,row)
        log.record('GPS_READY',eligible=1)
        display(row)
        if review:
            print('SG has no file for this workout. Review only. No upload.')
            return 0
        print('China c3 → Singapore sgp2 • one original GPS file with locations and timestamps.')
        print('The workout summary will stay unchanged. Excluding',len(plan.rows)-1,'other workouts and all measurements.')
        print('There is no verified rollback. Proceed only if you agree to store GPS data in the cloud.')
        log.record('GPS_PROMPT',eligible=1)
        c.require(input('Type GPS 1 to upload this file or press Enter to cancel: ').strip()=='GPS 1','CANCELLED')
        markers(api,plan)
        c.require(cn.check(row)=='exact' and sg.check(row)=='exact','CONFLICT')
        check = lookup(sg,ref)
        c.require(same_object(target,check),'GPS_OBJECT')
        absent(check)
        approval = c.m.digest(c.m.canonical(['gps1',plan.pair,'sgp2',row.key,row.content,digest]))
        with db:
            db.execute("INSERT INTO pilot VALUES(1,?,?,?,?,?,'reserved')",
                       (plan.pair,row.key,row.content,digest,approval))
        return transmit(sg,db,row,digest,check,plain,log,extra=False)
    log.record('GPS_READY',eligible=0)
    print('No eligible route found. No file was sent.')
    return 3


def transmit(sg,db,row,digest,check,plain,log,*,extra):
    ref = gps.reference(row)
    log.record('RESERVED',reserved=1)
    ticket = lookup(sg,ref,write=True)
    log.record('GPS_TICKET')
    try:
        ok = put_once(sg,ticket,check,plain)
    except (cloud.requests.RequestException,OSError,TimeoutError):
        ok = False
    log.record('GPS_SENT' if ok else 'GPS_UNCERTAIN')
    result = verify(sg,db,row,digest,log,fresh=True,extra=extra)
    if extra and not ok and result==0:
        raise c.Stop('PREVIOUS_ATTEMPT')
    return result


def receipts(plan,db,sg,log):
    """Keep the original single-slot receipt intact. Reconcile every attempted file first."""
    pilot = db.execute("SELECT pair,workout,summary,content,state FROM pilot WHERE slot=1").fetchone()
    c.require(pilot and pilot[-1]=='verified','PILOT_MISSING')
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS attachments(
            workout TEXT PRIMARY KEY, pair TEXT NOT NULL, summary TEXT NOT NULL,
            content TEXT NOT NULL, approval TEXT NOT NULL, state TEXT NOT NULL)""")
    previous = db.execute('SELECT pair,workout,summary,content,state FROM attachments').fetchall()
    c.require(len(previous)<=LIMIT,'BATCH_SCOPE')
    by_key = {r.key:r for r in plan.rows}
    seen = set()
    for pair,key,summary,digest,state in [pilot,*previous]:
        row = by_key.get(key)
        c.require(row and pair==plan.pair and row.content==summary and key not in seen
                  and state in ('verified','reserved'),'BATCH_SCOPE')
        is_pilot = key==pilot[1]
        c.require(verify(sg,db,row,digest,log,extra=not is_pilot)==0,'PREVIOUS_ATTEMPT')
        seen.add(key)
    return seen


@dataclass(repr=False)
class Attachment:
    row: batch.Record
    digest: str
    plain: bytes
    target: dict


def collect(plan,cn,sg,seen,log):
    ready = []
    present = conflicts = 0
    for row in plan.rows:
        if row.key in seen:
            continue
        c.require((row.uid,row.sid)==(plan.pilot['uid'],plan.pilot['sid']),'WRONG_OWNER')
        ref = gps.reference(row)
        if cn.check(row)!='exact':
            conflicts += 1
            continue
        log.record('GPS_SOURCE')
        source = lookup(cn,ref)
        if not source.get('obj_key'):
            continue
        if sg.check(row)!='exact':
            conflicts += 1
            continue
        log.record('GPS_TARGET')
        target = lookup(sg,ref)
        c.require(location(source)!=location(target),'GPS_OBJECT')
        plain = gps.download(source)
        digest = gps_content(plain,row)
        if target.get('obj_key'):
            if gps_content(gps.download(target),row)==digest:
                present += 1
            else:
                conflicts += 1
            continue
        absent(target)
        log.record('GPS_MISSING')
        ready.append(Attachment(row,digest,plain,target))
        c.require(len(seen)-1+len(ready)<=LIMIT,'BATCH_SCOPE')
    c.require(len({location(a.target) for a in ready})==len(ready),'GPS_OBJECT')
    log.record('GPS_READY',eligible=len(ready),already_present=present,conflict=conflicts)
    return ready,present,conflicts


def approve(plan,ready,log):
    print('China c3 → Singapore sgp2 • original GPS files with locations and timestamps • UTC+7')
    for item in ready:
        display(item.row)
    print('Up to',len(ready),'routes • excluded',len(plan.rows)-len(ready),
          'workouts • all time zones known.')
    print('Workouts, existing routes and measurements will stay unchanged. There is no verified rollback.')
    phrase = 'GPS '+str(len(ready))
    log.record('GPS_PROMPT',eligible=len(ready))
    c.require(input('Type '+phrase+' to approve these files or press Enter to cancel: ').strip()==phrase,'CANCELLED')
    return c.m.digest(c.m.canonical(['routes',plan.pair,'sgp2',25200,
        [(a.row.key,a.row.content,a.digest) for a in ready]]))


def execute_batch(plan,api,cn,sg,db,log,*,review):
    check_readers(plan,api,cn,sg)
    markers(api,plan)
    log.record('MARKERS_OK')
    seen = receipts(plan,db,sg,log)
    print('Rechecked',len(seen),'routes with receipts.',flush=True)
    if len(seen)==LIMIT+1:
        log.record('FINISH',already_present=len(seen),verified=0)
        return 0
    ready,present,conflicts = collect(plan,cn,sg,seen,log)
    print('Ready to upload',len(ready),'• already present',present+len(seen),'• held',conflicts,flush=True)
    if review or not ready:
        return 3 if conflicts else 0
    approval = approve(plan,ready,log)
    verified = 0
    for item in ready:
        row = item.row
        markers(api,plan)
        c.require(cn.check(row)=='exact' and sg.check(row)=='exact','CONFLICT')
        check = lookup(sg,gps.reference(row))
        c.require(same_object(item.target,check),'GPS_OBJECT')
        if check.get('obj_key'):
            c.require(gps_content(gps.download(check),row)==item.digest,'CONFLICT')
            present += 1
            continue
        absent(check)
        with db:
            db.execute("""INSERT INTO attachments(workout,pair,summary,content,approval,state)
                          VALUES(?,?,?,?,?,'reserved')""",
                       (row.key,plan.pair,row.content,item.digest,approval))
        if transmit(sg,db,row,item.digest,check,item.plain,log,extra=True):
            return 3
        verified += 1
        print('Newly verified',verified,'• total',verified+present+len(seen),flush=True)
    log.record('FINISH',verified=verified,already_present=present+len(seen),conflict=conflicts)
    return 3 if conflicts else 0


def main(paths,log,*,review=False,multiple=False):
    if multiple:
        c.require((batch_ledger.local_folder()/LEDGER).is_file(),'PILOT_MISSING')
    while True:
        pwd = getpass.getpass('GPS • Password for both original ZIPs (Enter to cancel): ').encode()
        c.require(bool(pwd),'CANCELLED')
        print('Checking ZIPs and workout receipts...',flush=True)
        try:
            plan = prepare(paths,pwd)
            break
        except RuntimeError as exc:
            if not str(exc).startswith('Bad password for file'):
                raise
            print('Incorrect ZIP password. Check your keyboard layout and Caps Lock.')
        finally:
            del pwd
    log.record('ZIP_READY',sport=len(plan.rows))
    with batch_ledger.exclusive(LEDGER) as db, cloud.requests.Session() as sg_http, \
            cloud.requests.Session() as cn_http:
        sg_http.trust_env = cn_http.trust_env = False
        uid = plan.pilot['uid']
        log.record('AUTH_START')
        session = cloud.authorize(uid)
        log.record('AUTH_OK')
        sg = gps.SingaporeReader(session,sg_http,uid)
        cn = gps.ChinaReader(cloud.replace(session,region='cn'),cn_http,uid)
        api = GetOnly(session,sg_http,uid)
        for reader in (api,cn,sg):
            reader.getter = ReadTransport(reader,log)
        run = execute_batch if multiple else execute
        return run(plan,api,cn,sg,db,log,review=review)
