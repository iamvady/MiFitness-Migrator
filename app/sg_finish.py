"""Recovery for previously excluded raw families. Original values remain unchanged."""
from collections import defaultdict
import getpass

import batch
from batch_ledger import exclusive
import check_global as c
import cloud
import remainder
import sg_compare
import sg_import
import sg_metrics as points
import sg_workouts as workouts


def numeric_tree(value):
    if type(value) in (int,float,bool) or value is None:
        return True
    if isinstance(value,dict):
        return all(numeric_tree(v) for v in value.values())
    if isinstance(value,list):
        return all(numeric_tree(v) for v in value)
    return False


def valid(r):
    if r.kind!='fitness' or r.tag or r.metric not in remainder.FAMILIES:
        return False
    obj = c.valid_object(r.raw)
    if not obj or not numeric_tree(obj) or remainder.unsafe(obj):
        return False
    if 'timezone' in obj and (type(obj['timezone']) is not int or obj['timezone']!=28):
        return False
    if 'time' in obj and (type(obj['time']) is not int or obj['time']!=r.ts):
        return False
    if r.metric=='valid_stand':
        a,b = obj.get('start_time'),obj.get('end_time')
        return type(a) is int and type(b) is int and a==r.ts and a<b<=a+c.DAY
    if 'start_time' in obj or 'end_time' in obj:
        return False
    if r.metric=='resting_heart_rate':
        return type(obj.get('bpm')) is int and obj['bpm']>0
    if r.metric=='intensity':
        # Some activity events consist solely of their exact epoch. Preserve that
        # marker byte for byte, never synthesize a duration or a daily report.
        if set(obj)=={'time'}:
            return True
        if 'time' not in obj:
            return False
    # These exports use the outer point timestamp. The entire original JSON,
    # including vendor-specific fields, must survive a per-family exact test.
    return any(type(v) in (int,float) and v>=0 for k,v in obj.items()
               if k not in ('time','timezone','timestamp','date'))


def selection(plan):
    intervals = [r for r in plan.points if r.metric=='valid_stand' and valid(r)]
    conflicts = set()
    last = None
    limit = 0
    for r in sorted(intervals,key=lambda v:v.ts):
        if r.ts<limit:
            conflicts.update((last,r.key))
        end = c.valid_object(r.raw)['end_time']
        if end>limit:
            limit,last = end,r.key
    rows = [r for r in plan.points if valid(r) and r.key not in conflicts
            and r.sid==plan.pilot['sid'] and r.ts<plan.pilot['last']
            and (plan.scope.vietnam or 'timezone' in c.valid_object(r.raw))]
    return points.Points(plan.pilot,plan.pair,rows,len(plan.points),0,
                         len(rows),len(conflicts),plan.scope.vietnam)


def build(group,plan,client):
    c.require(0<len(group)<=50 and len({r.key for r in group})==len(group),'SCOPE')
    data = []
    for r in group:
        c.require(r.uid==plan.pilot['uid'] and r.sid==plan.pilot['sid'] and valid(r)
                  and r.ts<plan.pilot['last'] and r.metric==group[0].metric,'SCOPE')
        item = batch.draft(r,batch.Scope(vietnam=plan.vietnam))
        c.require(item.get('zone_offset')==25200 and item['time']==r.ts and
                  c.m.digest(c.m.canonical(c.valid_object(item['value'])))==r.content,'SCOPE')
        data.append(item)
    return dict(phone_id=client,data_list=data)


class ExtraReader(points.PointReader):
    def check(self,group,*,historical=False):
        first = group[0]
        c.require(all(valid(r) and r.metric==first.metric and c.day(r.ts)==c.day(first.ts)
                      for r in group),'SCOPE')
        start,end = c.bounds(c.day(first.ts))
        params = dict(key=first.metric,start_time=start-c.DAY,end_time=end+c.DAY,
                      reverse=True,limit=500)
        if historical:
            params.pop('limit')
            params['start_time'] -= c.DAY
        found = defaultdict(list)
        for item in self.rows(cloud.RAW,params):
            ts = c.stamp(item['time'])
            sid = item.get('sid')
            c.require(type(sid) in (int,str) and sid and 'value' in item and
                      params['start_time']<=ts<=params['end_time'],'READ_SHAPE')
            obj = c.valid_object(item['value'])
            stop = ts+1
            if first.metric=='valid_stand':
                stop = obj.get('end_time')
                c.require(obj.get('start_time')==ts and type(stop) is int and
                          ts<stop<=ts+c.DAY,'READ_SHAPE')
            offset = item.get('zone_offset',25200)
            digest = c.m.digest(c.m.canonical(obj))
            for r in group:
                limit = c.valid_object(r.raw)['end_time'] if r.metric=='valid_stand' else r.ts+1
                if ts < limit and stop > r.ts:
                    found[r.key].append(ts==r.ts and str(sid)==r.sid and digest==r.content
                                        and type(offset) is int and offset==25200)
        return {r.key:('exact' if found[r.key]==[True] else
                       'conflict' if found[r.key] else 'absent') for r in group}


def sleep_phase(plan,api,log,review):
    with exclusive('sg-sleep-extra.sqlite') as db:
        selected = sg_compare.Selection(plan.pilot,plan.sleep,plan.stats['sleep']['total'],0,plan.pair)
        history = sg_import.history(db,selected)
        remaining = sg_compare.compare(selected,api,history,log)
        if history:
            with db:
                db.execute("UPDATE attempts SET state='verified'")
        if remaining and not review:
            log.record('SLEEP_PROMPT',eligible=len(remaining))
            c.require(sg_import.transfer(remaining,selected,api,db,log)==0,'PREVIOUS_ATTEMPT')
        log.record('SLEEP_DONE')


def main(paths,log,*,review=False,part='all'):
    while True:
        pwd = getpass.getpass('Password for both original ZIPs (Enter to cancel): ').encode()
        c.require(bool(pwd),'CANCELLED')
        print('Checking archives and excluding records with receipts...',flush=True)
        try:
            plan = remainder.prepare(paths,pwd)
            break
        except RuntimeError as error:
            if not str(error).startswith('Bad password for file'):
                raise
            print('Incorrect ZIP password. Check your keyboard layout and Caps Lock.')
        finally:
            del pwd
    extra = selection(plan)
    print('To compare • workouts',len(plan.sport),'• sleep sessions',len(plan.sleep),
          '• measurements',len(extra.rows))
    log.record('ZIP_READY',sport=len(plan.sport),fitness=len(extra.rows),
               eligible=len(plan.sleep),policy_held=len(plan.points)-len(extra.rows))
    if review:
        print('Read-only SG comparison. No data will be uploaded.')
    with points.sleep_guard(), cloud.requests.Session() as http:
        http.trust_env = False
        log.record('AUTH_START')
        session = cloud.authorize(plan.pilot['uid'])
        log.record('AUTH_OK')
        uid = plan.pilot['uid']
        if part in ('all','sport'):
            with exclusive('sg-workouts.sqlite') as db:
                reader = workouts.SportReader(session,http,uid)
                if review:
                    workouts.scan(plan,reader,db,log)
                else:
                    workouts.migrate(plan,reader,db,log)
        if part in ('all','sleep'):
            sleep_phase(plan,sg_compare.GetOnly(session,http,uid),log,review)
        if part in ('all','extra') and extra.rows:
            with exclusive('sg-extra.sqlite') as db:
                reader = ExtraReader(session,http,uid)
                if review:
                    _,_,pending = points.review_receipts(reader,db,extra,log)
                    c.require(not pending,'PREVIOUS_ATTEMPT')
                else:
                    points.execute(reader,db,extra,log,builder=build)
    print('RESULT REVIEW_OK' if review else 'RESULT FINISH_OK')
    return 0
