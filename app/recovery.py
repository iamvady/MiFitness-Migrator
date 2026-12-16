"""Owner-initiated recovery for one old point transaction. No sleep or GPS uploads."""
from collections import Counter
from dataclasses import dataclass
import getpass
from uuid import uuid4

import batch
import batch_ledger
import check_global as c
import cloud
import gps_reader
import sg_compare
import sg_metrics as points

LIMIT = 100
SIZE = 25


@dataclass
class Recovery:
    pilot: dict
    sport: list
    sleep: list
    measurements: points.Points


def verified(db,pair):
    rows = {}
    for key,content,binding,state in db.execute('SELECT id,content,pair,state FROM attempts'):
        c.require(binding==pair and state=='verified','BATCH_SCOPE')
        rows[key] = content
    return rows


def prepare(paths,pwd,sleep_db):
    with c.m.classified_pair(*paths,pwd) as (db,cn,uid,sid,fp):
        c.require(not db.execute('SELECT 1 FROM checkpoints WHERE invalid>0').fetchone(),'INVALID_ROWS')
        with c.m.openzip(paths[1],pwd) as sg:
            pilot = c.source_plan(cn,sg)
        c.require((uid,sid)==(pilot['uid'],pilot['sid']),'WRONG_OWNER')
        metrics = points.collect(db,uid,sid,fp,pilot)
        slept = verified(sleep_db,metrics.pair)
        with batch_ledger.exclusive('sg-sleep-extra.sqlite') as extra:
            slept.update(verified(extra,metrics.pair))
        with batch_ledger.exclusive('sg-workouts.sqlite') as sport_db:
            sports = verified(sport_db,metrics.pair)
        workouts,sessions = [],[]
        for fields in db.execute("""SELECT sid,kind,metric,tag,ts,value FROM classified
                 WHERE status='candidate' AND (kind='sport' OR (kind='fitness' AND metric='sleep'))
                 ORDER BY ts,identity"""):
            row = batch.Record(uid,*fields)
            c.require(row.sid==sid,'WRONG_OWNER')
            if row.kind=='sport':
                if row.key in sports:
                    c.require(sports.pop(row.key)==row.content,'BATCH_SCOPE')
                    workouts.append(row)
                continue
            if row.ts==pilot['b']:
                c.require(pilot['content']==row.content,'BATCH_SCOPE')
                continue
            key = sg_compare.identity(dict(uid=uid,sid=sid,b=row.ts))
            if key in slept:
                c.require(slept.pop(key)==row.content,'BATCH_SCOPE')
                continue
            reason,a,offset = batch.validate(row,batch.Scope(('sleep',)))
            c.require(not reason and offset==25200,'SCOPE')
            sessions.append(dict(pilot,a=a,b=row.ts,raw=row.raw,content=row.content))
        c.require(not sports and not slept and len(sessions)<=sg_compare.MAX_SESSIONS,'BATCH_SCOPE')
        return Recovery(pilot,workouts,sessions,metrics)


def sleep_review(api,sessions,log):
    counts = Counter(cloud.target(api,p) for p in sessions)
    log.record('SLEEP_REVIEW',already_present=counts['EXACT'],conflict=counts['CONFLICT'],
               daily=counts['DAILY_PRESENT'],empty=counts['EMPTY'])
    print('Sleep sessions • already present',counts['EXACT'],'• duplicates or conflicts',counts['CONFLICT'],
          '• nearby daily reports',counts['DAILY_PRESENT'],'• empty SG windows',counts['EMPTY'])
    print('Holding same-day and overlapping sessions. No sleep data will be uploaded.',flush=True)
    return len(sessions)-counts['EXACT']


def window(api,rows,controls):
    c.require(controls and rows,'BATCH_SCOPE')
    selection = sorted(rows+controls,key=lambda r:r.ts)
    first = api.check(selection)
    wide = api.check(selection,historical=True)
    for r in controls:
        c.require(first[r.key]==wide[r.key]=='exact','CONFLICT')
    return {r.key:first[r.key] if first[r.key]==wide[r.key] else 'conflict' for r in rows}


def pending(db,plan):
    c.require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attempts'").fetchone(),
              'BATCH_SCOPE')
    history = points.receipts(db,plan)
    # A later validator may accept extra families with their own distinct ledger.
    c.require(history and db.execute('''SELECT 1 FROM attempts GROUP BY tx
              HAVING COUNT(*)=? AND SUM(sample)=0''',(LIMIT,)).fetchone(),'BATCH_SCOPE')
    reserved = [r for r in plan.rows if history.get(r.key)==(0,'reserved')]
    txs = db.execute("""SELECT DISTINCT tx FROM attempts WHERE state='reserved'""").fetchall()
    c.require(len(reserved)==sum(state!='verified' for _,state in history.values())
              and len(reserved)<=LIMIT and len(txs)<=1,'BATCH_SCOPE')
    if not reserved:
        return [],[],set()
    tx = txs[0][0]
    c.require(db.execute('SELECT count(*),sum(sample) FROM attempts WHERE tx=?',(tx,)).fetchone()
              ==(LIMIT,0),'BATCH_SCOPE')
    first = reserved[0]
    def same_day(r):
        return r.metric==first.metric and c.day(r.ts)==c.day(first.ts)
    c.require(all(map(same_day,reserved)),'BATCH_SCOPE')
    controls = [r for r in plan.rows if same_day(r) and history.get(r.key,(0,None))[1]=='verified']
    c.require(controls and any(history.get(r.key)==(1,'verified') and r.metric==first.metric
                               for r in plan.rows),'BATCH_SCOPE')
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS manual (
            id TEXT PRIMARY KEY, content TEXT, pair TEXT, original_tx TEXT, approval TEXT, tx TEXT)""")
    held = set()
    for key,digest,pair,original in db.execute('SELECT id,content,pair,original_tx FROM manual'):
        c.require(pair==plan.pair and tx==original and (digest,original)==db.execute(
            'SELECT content,tx FROM attempts WHERE id=?',(key,)).fetchone(),'BATCH_SCOPE')
        held.add(key)
    return reserved,controls[::max(1,len(controls)//4)][:5],held


def manual(api,db,plan,group,approval,log,client):
    api.validate_session()
    c.require(0<len(group)<=SIZE and api.used+24<=points.MAX_READS,'READ_LIMIT')
    body = points.payload(group,plan,client)
    tx = uuid4().hex
    with db:
        for r in group:
            change = db.execute("""INSERT INTO manual
                SELECT id,content,pair,tx,?,? FROM attempts
                WHERE id=? AND content=? AND pair=? AND state='reserved' AND sample=0
                AND NOT EXISTS (SELECT 1 FROM manual WHERE id=?)""",
                (approval,tx,r.key,r.content,plan.pair,r.key))
            c.require(change.rowcount==1,'PREVIOUS_ATTEMPT')
    points.transmit(api,db,group,log,body)


def reconcile(api,db,plan,log,*,review):
    cloud.verify_markers(api,plan.pilot)
    c.require(cloud.target(api,plan.pilot)=='EXACT','PILOT_MISSING')
    rows,controls,held = pending(db,plan)
    if not rows:
        return 0
    states = window(api,rows,controls)
    points.checked(db,rows,states)
    candidates = [r for r in rows if states[r.key]=='absent' and r.key not in held]
    counts = Counter(states.values())
    log.record('RECONCILED',verified=counts['exact'],conflict=counts['conflict'],
               unresolved=counts['absent'],eligible=len(candidates))
    print('Two SG reads • already present',counts['exact'],'• conflicts',counts['conflict'],
          '• missing',counts['absent'],'• eligible for new approval',len(candidates),flush=True)
    remaining = len(rows)-counts['exact']
    if review or not candidates:
        return remaining
    print('Singapore sgp2 •',rows[0].metric,'• date',c.day(rows[0].ts),'• UTC+7')
    print('Up to',len(candidates),'records • maximum batch size',SIZE,'• excluded',
          plan.total-len(candidates),'• all time zones known.')
    print('The previous request is unresolved. A new upload may create duplicates. There is no verified rollback.')
    print('Keep all receipts. No sleep sessions, workouts or GPS files will be uploaded.')
    phrase = 'RECOVER '+str(len(candidates))
    log.record('MANUAL_PROMPT',eligible=len(candidates))
    c.require(input('Type '+phrase+' to approve these batches or press Enter to cancel: ').strip()==phrase,'CANCELLED')
    approval = c.m.digest(c.m.canonical(['manual','sgp2',plan.pair,25200,SIZE,
                                       [(r.key,r.content) for r in candidates]]))
    client = uuid4().hex
    for i in range(0,len(candidates),SIZE):
        group = candidates[i:i+SIZE]
        cloud.verify_markers(api,plan.pilot)
        states = window(api,group,controls)
        points.checked(db,group,states)
        c.require('conflict' not in states.values(),'CONFLICT')
        missing = [r for r in group if states[r.key]=='absent']
        if missing:
            manual(api,db,plan,missing,approval,log,client)
        remaining -= len(group)
        print('Verified',i+len(group),'/',len(candidates),flush=True)
    return remaining


def main(root,paths,log,*,review=False):
    for name in ('sg-sleep','sg-sleep-extra','sg-points','sg-workouts'):
        c.require((batch_ledger.local_folder()/(name+'.sqlite')).is_file(),'BATCH_SCOPE')
    with batch_ledger.exclusive('sg-sleep.sqlite') as sleep_db, batch_ledger.exclusive('sg-points.sqlite') as db:
        while True:
            pwd = getpass.getpass('RECOVERY • Password for both ZIPs (Enter to cancel): ').encode()
            c.require(bool(pwd),'CANCELLED')
            print('Checking the archives offline and matching receipts...',flush=True)
            try:
                plan = prepare(paths,pwd,sleep_db)
                break
            except RuntimeError as error:
                if not str(error).startswith('Bad password for file'):
                    raise
                print('Incorrect ZIP password. Check your keyboard layout and Caps Lock.')
            finally:
                del pwd
        rows,_,_ = pending(db,plan.measurements)
        log.record('ZIP_READY',sport=len(plan.sport),fitness=len(rows),policy_held=len(plan.sleep))
        uid = plan.pilot['uid']
        log.record('AUTH_START')
        session = cloud.authorize(uid)
        log.record('AUTH_OK')
        with cloud.requests.Session() as http:
            http.trust_env = False
            api = points.PointReader(session,http,uid)
            cloud.verify_markers(api,plan.pilot)
            c.require(cloud.target(api,plan.pilot)=='EXACT','PILOT_MISSING')
            log.record('MARKERS_OK')
            try:
                gps_reader.recover(plan,session,root,log,inspect=review)
            except Exception as exc:
                if isinstance(exc,c.Stop) and str(exc) in ('WRONG_ACCOUNT','WRONG_OWNER','REGION'):
                    raise
                log.record('GPS_STOP',reason=str(exc) if isinstance(exc,c.Stop) else type(exc).__name__)
                print('Could not read GPS data from China. Continuing with separate Singapore checks.')
            sleep = sleep_review(api,plan.sleep,log)
            unresolved = reconcile(api,db,plan.measurements,log,review=review)
            log.record('FINISH',unresolved=unresolved,policy_held=sleep)
            print('Remaining • measurements',unresolved,'• sleep sessions',sleep)
            return 3 if unresolved or sleep else 0
