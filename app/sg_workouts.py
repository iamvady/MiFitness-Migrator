"""Independent, bounded workout summary migration. No detail or route requests."""
import json
import time
from uuid import uuid4

import check_global as c
import cloud
import remainder
from sg_compare import GetOnly

READ = 'data/get_sport_records_by_time'
WRITE = 'data/up_sport_records'
LIMIT = 500


class SportReader(GetOnly):
    def get(self,url,**kw):
        c.require(self.used < LIMIT,'READ_LIMIT')
        if url != cloud.ROOT+READ:
            return super().get(url,**kw)
        self.used += 1
        response = self.http.get(url,allow_redirects=False,verify=True,**kw)
        c.require(response.status_code==200,'READ_RESPONSE')
        return response

    def check(self,r):
        c.require(r.uid==self.uid and not remainder.sport_issue(r),'SCOPE')
        end = c.valid_object(r.raw)['end_time']
        lo = c.bounds(c.day(r.ts))[0]-c.DAY
        hi = c.bounds(c.day(end))[1]+c.DAY
        params = dict(start_time=lo-1,end_time=hi,reverse=True,limit=50)
        matches = 0
        conflict = False
        for item in self.rows(READ,params,list_key='sport_records'):
            ts = c.stamp(item['time'])
            c.require(lo-1<=ts<=hi and 'value' in item,'READ_SHAPE')
            obj = c.valid_object(item['value'])
            start,stop = obj.get('start_time'),obj.get('end_time')
            c.require(type(start) is int and type(stop) is int and start==ts
                      and start<stop<=start+c.DAY,'READ_SHAPE')
            if ts>=end or stop<=r.ts:
                continue
            sid,key,category = (item.get(k) for k in ('sid','key','category'))
            offset = item.get('zone_offset',25200)
            if (ts == r.ts and type(sid) in (str,int) and str(sid)==r.sid and
                    key==r.metric and category==r.tag and type(offset) is int and
                    offset==25200 and c.m.digest(c.m.canonical(obj))==r.content):
                matches += 1
            else:
                conflict = True
        if conflict or matches>1:
            return 'conflict'
        return 'exact' if matches else 'absent'


def body(plan,r,client):
    c.require(r.uid==plan.pilot['uid'] and r.sid==plan.pilot['sid'] and
              not remainder.sport_issue(r) and r in plan.sport,'SCOPE')
    row = c.m.profile.draft('sport',r.sid,r.metric,r.tag,r.ts,r.raw)
    c.require(row.get('zone_offset')==25200 and row['category']==r.tag and
              c.m.digest(c.m.canonical(c.valid_object(row['value'])))==r.content,'SCOPE')
    return {'phone_id':client,'sport_records':[row]}


def post_once(api,payload):
    url = cloud.ROOT+WRITE
    nonce = cloud.crypto.generate_nonce()
    data = cloud.crypto.encrypt_query_params(method='POST',path=cloud.urlsplit(url).path,
            params={'data':json.dumps(payload,ensure_ascii=False,separators=(',',':'),allow_nan=False)},
            nonce=nonce,ssecurity=api.session.ssecurity)
    response = api.http.post(url,data=data,headers=api.getter._headers(),timeout=(10,35),
                             allow_redirects=False,verify=True)
    if response.status_code!=200:
        return 'REJECTED'
    result = cloud.crypto.decrypt_response_payload(response.text,nonce,api.session.ssecurity)
    if type(result.get('code')) is not int or result['code']!=0:
        return 'REJECTED'
    return 'ACK' if result.get('result') is True else 'UNCONFIRMED'


def approval(plan,rows,sample):
    days = [c.day(r.ts) for r in rows]
    print('Singapore sgp2 • workout history • UTC+7 • from',min(days),'to',max(days))
    print('Up to',len(rows),'workouts • excluded',plan.stats['sport']['total']-len(rows),
          '• all time zones known • summaries only. GPS files are excluded.')
    print('There is no verified rollback.')
    phrase = 'WORKOUT SAMPLE 1' if sample else 'WORKOUT '+str(len(rows))
    c.require(input('Type '+phrase+' to upload to SG or press Enter to cancel: ').strip()==phrase,'CANCELLED')
    return c.m.digest(c.m.canonical(['sgp2',plan.pair,'workouts',sample,[r.key for r in rows]]))


def save_one(plan,r,api,db,log,approved,client,sample):
    cloud.verify_markers(api,plan.pilot)
    state = api.check(r)
    if state=='exact':
        log.record('ALREADY_PRESENT')
        return False
    c.require(state=='absent','CONFLICT')
    c.require(api.used+24<=LIMIT,'READ_LIMIT')
    c.require(api.session.region=='sg' and api.session.is_valid() and not api.session.pass_token
              and str(api.session.user_id)==r.uid,'WRONG_ACCOUNT')
    payload = body(plan,r,client)
    with db:
        db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,?,'reserved')",
                   (r.key,r.content,plan.pair,approved,uuid4().hex,int(sample)))
    log.record('RESERVED',reserved=1)
    try:
        ack = post_once(api,payload)
    except Exception:
        ack = 'UNCERTAIN'
    log.record({'ACK':'POST_ACK','UNCONFIRMED':'POST_UNCONFIRMED'}.get(ack,'POST_OTHER'))
    c.require(ack!='REJECTED','PREVIOUS_ATTEMPT')
    for delay in (2,6,12):
        time.sleep(delay)
        state = api.check(r)
        if state!='absent':
            break
    if state!='exact':
        log.record('NOT_VERIFIED',unresolved=1)
        raise c.Stop('PREVIOUS_ATTEMPT')
    with db:
        db.execute("UPDATE attempts SET state='verified' WHERE id=?",(r.key,))
    log.record('VERIFIED_RAW',verified=1)
    c.require(ack!='UNCERTAIN','PREVIOUS_ATTEMPT')
    return True


def scan(plan,api,db,log):
    c.require(len(plan.sport)<=50,'READ_LIMIT')
    cloud.verify_markers(api,plan.pilot)
    c.require(cloud.target(api,plan.pilot)=='EXACT','PILOT_MISSING')
    log.record('MARKERS_OK')
    with db:
        db.execute("""CREATE TABLE IF NOT EXISTS attempts(
            id TEXT PRIMARY KEY,content TEXT,pair TEXT,approval TEXT,tx TEXT,
            sample INTEGER,state TEXT)""")
    previous = {key:(digest,pair,sample) for key,digest,pair,sample in
                db.execute('SELECT id,content,pair,sample FROM attempts')}
    pending = []
    qualified = False
    conflicts = exact = 0
    for r in sorted(plan.sport,key=lambda x:x.ts,reverse=True):
        state = api.check(r)
        if r.key in previous:
            digest,pair,sample = previous.pop(r.key)
            c.require((digest,pair)==(r.content,plan.pair),'BATCH_SCOPE')
            c.require(state=='exact','PREVIOUS_ATTEMPT')
            with db:
                db.execute("UPDATE attempts SET state='verified' WHERE id=?",(r.key,))
            qualified |= bool(sample)
        if state=='exact':
            exact += 1
        elif state=='conflict':
            conflicts += 1
        else:
            pending.append(r)
    c.require(not previous,'BATCH_SCOPE')
    log.record('SPORT_READY',eligible=len(pending),already_present=exact,conflict=conflicts)
    print('Workout history • already present',exact,'• conflicts',conflicts,
          '• eligible for upload',len(pending),flush=True)
    return pending,qualified


def migrate(plan,api,db,log):
    pending,qualified = scan(plan,api,db,log)
    client = uuid4().hex
    if pending and not qualified:
        sample = pending.pop(0)
        log.record('SAMPLE_PROMPT',eligible=1)
        approved = approval(plan,[sample],True)
        c.require(save_one(plan,sample,api,db,log,approved,client,True),'CONFLICT')
        log.record('SPORT_SAMPLE',verified=1)
        print('Sample workout verified on SG. Check the app history for',c.day(sample.ts))
    if pending:
        log.record('BULK_PROMPT',eligible=len(pending))
        approved = approval(plan,pending,False)
        for i,r in enumerate(pending,1):
            save_one(plan,r,api,db,log,approved,client,False)
            print('Workouts checked',i,'/',len(pending),flush=True)
    log.record('SPORT_DONE')
