"""Staged raw point migration. No sleep, daily report, workout or route uploads."""
from collections import Counter, defaultdict
from dataclasses import dataclass
import getpass
import json
import sqlite3
import time
from contextlib import contextmanager, ExitStack
from uuid import uuid4

import batch
from batch_ledger import exclusive
import check_global as c
import cloud
from sg_compare import GetOnly

# Only scalar point families with a known numeric field. A sample must be
# independently read back before sending a group of the same family.
FIELDS = {
    'heart_rate':'bpm', 'steps':'steps', 'calories':'calories',
    'single_heart_rate':'bpm', 'resting_heart_rate':'bpm',
    'spo2':'spo2', 'single_spo2':'spo2', 'stress':'stress', 'single_stress':'stress',
    'intensity':'intensity', 'valid_stand':'valid_stand', 'vitality':'vitality',
    'training_load':'training_load',
}
CHUNK = 50
MAX_POINTS = 120000
MAX_READS = 12000


def scalar(row):
    obj = c.valid_object(row.raw)
    value = obj.get(FIELDS[row.metric])
    if type(value) not in (int,float) or value < 0:
        return False
    if row.metric == 'steps' and type(value) is not int:
        return False
    if FIELDS[row.metric] == 'bpm' and (type(value) is not int or not value):
        return False
    if type(obj.get('time')) is not int or obj['time'] != row.ts:
        return False
    if any(k in obj for k in ('start_time','end_time','startTime','endTime','items')):
        return False
    if 'timezone' in obj and (type(obj['timezone']) is not int or obj['timezone'] != 28):
        return False
    return True


@dataclass
class Points:
    pilot: dict
    pair: str
    rows: list
    total: int
    missing: int
    assigned: int
    conflicts: int
    vietnam: bool


def prepare(paths, password):
    with c.m.classified_pair(*paths,password) as (db, cn, uid, sid, fingerprint):
        c.require(not db.execute('SELECT 1 FROM checkpoints WHERE invalid>0').fetchone(),
                  'INVALID_ROWS')
        with c.m.openzip(paths[1],password) as sg:
            pilot = c.source_plan(cn,sg)
        c.require((uid,sid) == (pilot['uid'],pilot['sid']), 'WRONG_ACCOUNT')
        return collect(db,uid,sid,fingerprint,pilot)


def collect(db,uid,sid,fingerprint,pilot):
    scope = batch.pair_scope(batch.Scope(),fingerprint)
    sql = """SELECT sid,kind,metric,tag,ts,value,
              EXISTS(SELECT 1 FROM records other WHERE other.kind=a.kind AND
                     other.metric=a.metric AND other.ts=a.ts AND other.sid<>a.sid)
             FROM classified a WHERE status='candidate' ORDER BY metric,ts,identity"""
    db.execute('CREATE INDEX IF NOT EXISTS points ON records(kind,metric,ts,sid)')
    rows = []
    total = missing = assigned = conflicts = 0
    for *fields, overlap in db.execute(sql):
        total += 1
        if fields[1] != 'fitness' or fields[2] not in FIELDS:
            continue
        row = batch.Record(uid,*fields)
        if row.sid != sid or row.tag or row.ts >= pilot['last']:
            continue
        if overlap:
            conflicts += 1
            continue
        if 'timezone' not in c.valid_object(row.raw):
            if not scope.vietnam:
                missing += 1
                continue
            assigned += 1
        if scalar(row):
            rows.append(row)
    c.require(len(rows) <= MAX_POINTS,'READ_LIMIT')
    return Points(pilot,c.m.digest(fingerprint),rows,total,missing,assigned,conflicts,scope.vietnam)


def groups(rows):
    """Stable chronological batches within one metric and one Vietnam calendar day."""
    group = []
    key = None
    for row in rows:
        bucket = (row.metric,c.day(row.ts))
        if group and (bucket != key or len(group) >= CHUNK):
            yield group
            group = []
        group.append(row)
        key = bucket
    if group:
        yield group


class PointReader(GetOnly):
    reconnects = 0

    def read_page(self, route, params):
        # A fresh signed GET only, before any page or response was obtained.
        # Never replay a POST, a cursor request, a TLS failure or a server rejection.
        for delay in (3,12,30,None):
            c.require(self.session.region=='sg' and self.session.is_valid()
                      and str(self.session.user_id)==self.uid,'WRONG_ACCOUNT')
            try:
                return super().read_page(route,params)
            except cloud.requests.ConnectionError as error:
                if (type(error) is not cloud.requests.ConnectionError or
                        error.response is not None or 'next_key' in params or
                        delay is None or self.reconnects >= 12):
                    raise
                self.reconnects += 1
                print('Lost connection while reading SG. Waiting',delay,'seconds before reading again. No uploads will be repeated.',flush=True)
                time.sleep(delay)

    def get(self,url,**kw):
        c.require(self.used < MAX_READS,'READ_LIMIT')
        self.used += 1
        return cloud.ReadHTTP(self.http).get(url,**kw)

    def check(self, group, *, historical=False):
        first, last = group[0],group[-1]
        # Read beyond both boundaries even for a single point. Evaluate only requested
        # identities after the entire response has passed pagination and account checks.
        start, end = c.bounds(c.day(first.ts))
        c.require(c.day(last.ts)==c.day(first.ts),'SCOPE')
        params = dict(key=first.metric,start_time=start-c.DAY,end_time=end,reverse=True)
        if historical:
            params['end_time'] += c.DAY
        else:
            params['limit'] = 500
        index = defaultdict(list)
        for r in self.rows(cloud.RAW,params):
            t = c.stamp(r.get('time'))
            sid = r.get('sid')
            c.require(type(sid) in (str,int) and sid and 'value' in r
                      and params['start_time'] <= t <= params['end_time'],'READ_SHAPE')
            obj = c.valid_object(r['value'])
            c.require(type(obj.get('time')) is int and obj['time']==t,'READ_SHAPE')
            offset = r.get('zone_offset',25200)
            index[t].append((str(sid),c.m.digest(c.m.canonical(obj)),
                             type(offset) is int and offset == 25200))
        states = {}
        for row in group:
            matches = index[row.ts]
            if not matches:
                state = 'absent'
            elif matches == [(row.sid,row.content,True)]:
                state = 'exact'
            else:
                state = 'conflict'
            states[row.key] = state
        return states


def payload(group, plan, client):
    pilot = plan.pilot
    c.require(all('timezone' in c.valid_object(r.raw) or plan.vietnam for r in group),'SCOPE')
    c.require(0 < len(group) <= CHUNK and len({r.key for r in group})==len(group),'SCOPE')
    data = []
    for r in group:
        c.require(r.uid == pilot['uid'] and r.sid == pilot['sid'] and r.kind=='fitness'
                  and not r.tag and r.metric == group[0].metric and r.metric in FIELDS
                  and r.ts < pilot['last'] and scalar(r),'SCOPE')
        item = batch.draft(r,batch.Scope(vietnam=plan.vietnam))
        c.require(item['time']==r.ts and item.get('zone_offset')==25200 and
                  c.m.digest(c.m.canonical(c.valid_object(item['value'])))==r.content,'SCOPE')
        data.append(item)
    return dict(phone_id=client,data_list=data)


def post(api,body):
    """One request, no retry or redirects. Never log the body or acknowledgement."""
    nonce = cloud.crypto.generate_nonce()
    url = cloud.ROOT+cloud.PUT
    params = cloud.crypto.encrypt_query_params(method='POST',path=cloud.urlsplit(url).path,
             params={"data":json.dumps(body,ensure_ascii=False,separators=(',',':'),allow_nan=False)},
             nonce=nonce,ssecurity=api.session.ssecurity)
    response = api.http.post(url,data=params,headers=api.getter._headers(),timeout=(10,35),
                             allow_redirects=False,verify=True)
    if response.status_code != 200:
        return {401:'AUTH',403:'AUTH',413:'SIZE',429:'RATE'}.get(response.status_code,'HTTP')
    result = cloud.crypto.decrypt_response_payload(response.text,nonce,api.session.ssecurity)
    if type(result.get('code')) is not int or result['code'] != 0:
        return 'API'
    return 'ACK' if result.get('result') is True else 'UNCONFIRMED'


def receipts(db,plan):
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS attempts (
            id TEXT PRIMARY KEY, content TEXT, pair TEXT, approval TEXT, tx TEXT,
            sample INTEGER, state TEXT)""")
    by_id = {r.key:r for r in plan.rows}
    history = {}
    for key,digest,pair,sample,state in db.execute('SELECT id,content,pair,sample,state FROM attempts'):
        c.require(pair==plan.pair and key in by_id and by_id[key].content==digest,'BATCH_SCOPE')
        history[key] = (sample,state)
    return history


def checked(db,group,states):
    with db:
        db.executemany("UPDATE attempts SET state='verified' WHERE id=? AND content=?",
                       ((r.key,r.content) for r in group if states[r.key]=='exact'))


def send(api,db,plan,group,approval,sample,log,client,builder=payload):
    c.require(str(api.session.user_id)==plan.pilot['uid'] and api.session.is_valid()
              and api.session.region=='sg' and not api.session.pass_token,'WRONG_ACCOUNT')
    c.require(api.used+24 <= MAX_READS and (not sample or len(group)==1),'READ_LIMIT')
    body = builder(group,plan,client)
    tx = uuid4().hex
    with db:
        db.executemany("INSERT INTO attempts VALUES(?,?,?,?,?,?,'reserved')",
                       ((r.key,r.content,plan.pair,approval,tx,int(sample)) for r in group))
    transmit(api,db,group,log,body)


def transmit(api,db,group,log,body):
    """Submit once after durable reservation. Only repeat GET requests."""
    log.record('RESERVED',reserved=len(group))
    try:
        ack = post(api,body)
    except Exception:
        ack = 'UNCERTAIN'
    log.record({'ACK':'POST_ACK','UNCONFIRMED':'POST_UNCONFIRMED'}.get(ack,'POST_OTHER'))
    if ack not in ('ACK','UNCONFIRMED','UNCERTAIN'):
        reason = {'SIZE':'BODY_SIZE','AUTH':'AUTH','RATE':'RATE_LIMIT',
                  'API':'API_REJECTED','HTTP':'HTTP_REJECTED'}.get(ack,'OTHER')
        log.record('REQUEST_STOP',reason=reason)
        raise c.Stop('PREVIOUS_ATTEMPT')
    for wait in (2,6,12):
        time.sleep(wait)
        states = api.check(group)
        checked(db,group,states)
        if 'absent' not in states.values() or 'conflict' in states.values():
            break
    exact = sum(s=='exact' for s in states.values())
    if exact:
        log.record('VERIFIED_RAW',verified=exact)
    if exact != len(group) or ack == 'UNCERTAIN':
        raise c.Stop('PREVIOUS_ATTEMPT')


def approve(plan,rows,sample):
    counts = Counter(r.metric for r in rows)
    print('Singapore sgp2 • measurements • UTC+7 • from',c.day(min(r.ts for r in rows)),
          'to',c.day(max(r.ts for r in rows)))
    for name,n in sorted(counts.items()):
        print(name,n)
    print('Up to',len(rows),'records • excluded',plan.total-len(rows),
          '• unknown time zones',plan.missing,'• no verified rollback.')
    if sample:
        print('One sample per type. Each must match a fresh SG read before batch uploads can start.')
    phrase = ('SAMPLE ' if sample else 'IMPORT ')+str(len(rows))
    c.require(input('Type '+phrase+' to upload to SG or press Enter to cancel: ').strip()==phrase,'CANCELLED')
    return c.m.digest(c.m.canonical([plan.pair,'sgp2',25200,sample,[r.key for r in rows]]))


def review_receipts(api,db,plan,log):
    previous = receipts(db,plan)
    cloud.verify_markers(api,plan.pilot)
    log.record('MARKERS_OK')
    c.require(cloud.target(api,plan.pilot)=='EXACT','PILOT_MISSING')
    ready = set()
    pending = 0
    # Pending reservations always take precedence, including partial success.
    review = [r for r in plan.rows if r.key in previous and
              (previous[r.key][0] or previous[r.key][1]!='verified')]
    for group in groups(review):
        states = api.check(group)
        if 'absent' in states.values():
            # A wider GET may locate a late record. Never turn a mismatch into success.
            wide = api.check(group,historical=True)
            states = {k: wide[k] if v=='absent' or v==wide[k] else 'conflict'
                      for k,v in states.items()}
        checked(db,group,states)
        counts = Counter(states.values())
        log.record('RECONCILED',verified=counts['exact'],unresolved=counts['absent'],
                   conflict=counts['conflict'])
        print('Receipt checks • exact matches',counts['exact'],'• missing',counts['absent'],
              '• conflicts',counts['conflict'],flush=True)
        for r in group:
            sample, old = previous[r.key]
            if states[r.key] != 'exact':
                c.require(not sample and old == 'reserved','PREVIOUS_ATTEMPT')
                pending += 1
            elif sample:
                ready.add(r.metric)
    return previous, ready, pending


def execute(api,db,plan,log, *, isolate=False, builder=payload):
    previous, ready, pending = review_receipts(api,db,plan,log)
    if pending:
        log.record('HELD',unresolved=pending)
        print('Holding',pending,'unresolved records. They will not be sent again.')
        c.require(isolate,'PREVIOUS_ATTEMPT')
        # Only new, independently qualified points may be proposed in the new scope.
        c.require(all(r.metric in ready for r in plan.rows if r.key not in previous),
                  'PREVIOUS_ATTEMPT')
    samples = {}
    for group in groups([r for r in plan.rows if r.key not in previous]):
        metric = group[0].metric
        if metric not in ready and metric not in samples:
            states = api.check(group)
            sample = next((r for r in group if states[r.key]=='absent'),None)
            if sample is not None:
                samples[metric] = sample
    client = uuid4().hex
    if samples:
        log.record('SAMPLE_PROMPT',eligible=len(samples))
        approved = approve(plan,list(samples.values()),True)
        for r in samples.values():
            cloud.verify_markers(api,plan.pilot)
            c.require(api.check([r])[r.key]=='absent','CONFLICT')
            send(api,db,plan,[r],approved,True,log,client,builder)
            ready.add(r.metric)
            print('Sample verified on SG',r.metric,'• date',c.day(r.ts),flush=True)
    previous = receipts(db,plan)
    remaining = [r for r in plan.rows if r.metric in ready and r.key not in previous]
    if not remaining:
        return 3 if pending else 0
    print('Samples verified on SG. Check them in the app before continuing.')
    print('Each batch will be checked just before upload. Existing and conflicting records will be skipped.')
    log.record('BULK_PROMPT',eligible=len(remaining))
    approved = approve(plan,remaining,False)
    verified = present = conflicts = 0
    for i,group in enumerate(groups(remaining)):
        if i % 20 == 0:
            cloud.verify_markers(api,plan.pilot)
        states = api.check(group)
        present += sum(x=='exact' for x in states.values())
        conflicts += sum(x=='conflict' for x in states.values())
        fresh = [r for r in group if states[r.key]=='absent']
        if fresh:
            send(api,db,plan,fresh,approved,False,log,client,builder)
            verified += len(fresh)
        print('Newly verified',verified,'• already present',present,'• held',conflicts,flush=True)
    log.record('FINISH',verified=verified,already_present=present,conflict=conflicts,unresolved=pending)
    return 3 if pending else 0


@contextmanager
def sleep_guard():
    # Only wait for the local writer lock. Never repeat a cloud operation.
    with ExitStack() as stack:
        for seconds in range(0,1800,5):
            try:
                db = stack.enter_context(exclusive('sg-sleep.sqlite'))
            except sqlite3.OperationalError as error:
                if 'locked' not in str(error):
                    raise
                if seconds == 0:
                    print('Waiting for the sleep import to finish...',flush=True)
                time.sleep(5)
            else:
                break
        else:
            raise c.Stop('READ_LIMIT')
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempts'").fetchone():
            c.require(not db.execute("SELECT 1 FROM attempts WHERE state<>'verified'").fetchone(),
                      'PREVIOUS_ATTEMPT')
        yield


def main(paths,log, *, isolate=False, review=False):
    password = getpass.getpass('Password for both original ZIPs: ').encode()
    print('Checking all records offline...',flush=True)
    plan = prepare(paths,password)
    del password
    print('Candidates',plan.total,'• assigned UTC+7',plan.assigned,'• source conflicts',plan.conflicts,
          '• ready for comparison',len(plan.rows))
    log.record('ZIP_READY',candidates=plan.total,assigned_offsets=plan.assigned,
               missing_offsets=plan.missing,eligible=len(plan.rows),conflict=plan.conflicts)
    if not plan.rows:
        return 0
    with sleep_guard(), exclusive('sg-points.sqlite') as db:
        print('Signing in to check SG. No records have been uploaded.',flush=True)
        receipts(db,plan)
        log.record('AUTH_START')
        session = cloud.authorize(plan.pilot['uid'])
        log.record('AUTH_OK')
        with cloud.requests.Session() as http:
            http.trust_env = False
            try:
                reader = PointReader(session,http,plan.pilot['uid'])
                if review:
                    _, _, pending = review_receipts(reader,db,plan,log)
                    print('SG review complete. Unresolved',pending,'• no uploads to SG.')
                    return 3 if pending else 0
                result = execute(reader,db,plan,log,isolate=isolate)
            except (Exception,KeyboardInterrupt):
                pending = db.execute("SELECT count(*) FROM attempts WHERE state='reserved'").fetchone()[0]
                if pending:
                    log.record('NOT_VERIFIED',unresolved=pending)
                    print('Unverified',pending,'records. No automatic retries.')
                raise
            print('RESULT METRICS_OK' if result==0 else 'RESULT METRICS_HELD')
            return result
