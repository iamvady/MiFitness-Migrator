"""Historical sleep preflight. This module has no cloud write operation."""
from dataclasses import dataclass
import os
from pathlib import Path

import batch
import check_global as c
import cloud
from mifit.transport import Transport

MAX_SESSIONS = 150
MAX_GETS = 1500


@dataclass
class Selection:
    pilot: dict
    plans: list
    total: int
    missing: int
    fingerprint: str
    assigned: int = 0


def prepare(paths, password):
    # Reconstruct the known pilot as a required positive control, never as a new upload.
    with c.m.classified_pair(*paths, password) as (db, cn, uid, sid, fingerprint):
        c.require(not db.execute('SELECT 1 FROM checkpoints WHERE invalid>0').fetchone(),
                  'INVALID_ROWS')
        with c.m.openzip(paths[1], password) as sg:
            pilot = c.source_plan(cn, sg)
        c.require((uid, sid) == (pilot['uid'], pilot['sid']), 'WRONG_OWNER')
        total = db.execute("SELECT count(*) FROM classified WHERE status='candidate'").fetchone()[0]
        scope = batch.pair_scope(batch.Scope(('sleep',)),fingerprint)
        missing = db.execute("""SELECT count(*) FROM classified WHERE status='candidate'
            AND (coalesce(json_type(value,'$.timezone'),'')<>'integer'
                 OR json_extract(value,'$.timezone') NOT BETWEEN -48 AND 56)""").fetchone()[0]
        assigned = 0
        if scope.vietnam:
            assigned = db.execute("""SELECT count(*) FROM classified WHERE status='candidate'
                AND kind='fitness' AND json_type(value,'$.timezone') IS NULL""").fetchone()[0]
            missing -= assigned
        def rows(query):
            for fields in db.execute('SELECT sid,kind,metric,tag,ts,value FROM classified '+query):
                yield batch.Record(uid,*fields)
        sleeps = list(rows("WHERE kind='fitness' AND metric='sleep'"))
        source = batch.Index(sleeps, source=True)
        target = batch.Index(batch.Record(uid,*fields) for fields in db.execute("""
            SELECT sid,kind,metric,tag,ts,value FROM records
            WHERE region='sgp2' AND metric='sleep' AND kind IN ('fitness','aggregate')"""))
        plans = []
        for row in rows("""WHERE kind='fitness' AND metric='sleep' AND status='candidate'
                           ORDER BY ts,identity"""):
            if row.ts == pilot['b'] or row.ts > pilot['last'] - 7*c.DAY:
                continue
            state, _ = batch.decide(row, source, target, scope, (0,0))
            if state != 'eligible':
                continue
            _, start, offset = batch.validate(row, scope)
            if (offset == 25200 and row.sid == sid
                    and c.valid_object(row.raw).get('timezone') == 28):
                plans.append(dict(pilot,a=start,b=row.ts,raw=row.raw,content=row.content))
        c.require(len(plans) <= MAX_SESSIONS, 'READ_LIMIT')
        return Selection(pilot, plans, total, missing, c.m.digest(fingerprint), assigned)


class GetOnly:
    """One explicit budget for this mode. The pilot keeps its original 24-request limit."""
    def __init__(self, session, http, uid):
        c.require(session.region == 'sg' and not session.pass_token, 'REGION')
        c.require(str(session.user_id) == uid and session.is_valid(), 'WRONG_ACCOUNT')
        self.session = session
        self.uid = uid
        self.http = http
        self.used = 0
        self.getter = Transport(session,http=self,delay_s=0.55,renew=None,max_renewals=0)

    def get(self, url, **kw):
        c.require(self.used < MAX_GETS, 'READ_LIMIT')
        self.used += 1
        # Reuse the pilot's exact HTTPS route, response and redirect checks.
        return cloud.ReadHTTP(self.http).get(url, **kw)

    def read_page(self, route, params):
        return self.getter.get_json(route,params)

    def validate_session(self):
        c.require(str(self.session.user_id) == self.uid and self.session.region == 'sg'
                  and self.session.is_valid() and not self.session.pass_token, 'WRONG_ACCOUNT')

    def rows(self, route, params, *, list_key="data_list"):
        seen = set()
        for _ in range(8):
            self.validate_session()
            payload = self.read_page(route,params)
            c.require(type(payload.get('code')) is int and payload['code'] == 0, 'READ_RESPONSE')
            result = payload.get('result')
            c.require(isinstance(result,dict) and type(result.get(list_key)) is list
                      and type(result.get('has_more')) is bool, 'READ_SHAPE')
            for row in result[list_key]:
                c.require(isinstance(row,dict) and (list_key=='sport_records' or
                          row.get('key',params['key']) == params['key'])
                          and str(row.get('uid', self.uid)) == self.uid, 'WRONG_OWNER')
                c.require(row.get('deleted') is None or row['deleted'] is False, 'TOMBSTONE')
                c.stamp(row.get('time'))
                yield row
            nxt = result.get('next_key')
            if not result['has_more']:
                c.require(nxt in (None, '', 0), 'PARTIAL_READ')
                return
            c.require(result[list_key] and type(nxt) in (int,str) and nxt
                      and nxt not in seen, 'PAGING_STALLED')
            seen.add(nxt)
            params = dict(params,next_key=nxt)
        raise c.Stop('PARTIAL_READ')

    def raw(self, key, start, end):
        for row in self.rows(cloud.RAW,dict(key=key,start_time=start-c.DAY,end_time=end,reverse=True)):
            t = c.stamp(row['time'])
            if start <= t <= end:
                sid = row.get('sid')
                c.require(type(sid) in (str,int) and sid and 'value' in row, 'READ_SHAPE')
                if key == 'sleep':
                    obj = c.valid_object(row['value'])
                    a, b = c.sleep_interval(t,obj)
                    c.require(b-a <= c.DAY, 'READ_SHAPE')
                yield key,t,str(sid),row['value']

    def daily(self, plan):
        wake = c.day(plan['b'])
        t = c.bounds(wake)[0] + 25200
        for row in self.rows(cloud.DAILY, dict(key='sleep',tag='daily_report',
                             start_time=t-2*c.DAY,end_time=t+c.DAY,reverse=True,limit=50)):
            yield 'sleep', c.stamp(row['time'])


def identity(plan):
    return c.m.digest(c.m.canonical(['sg',plan['uid'],plan['sid'],'sleep',plan['b']]))


def old_receipt(plan):
    root = Path(os.environ['LOCALAPPDATA']) if os.name=='nt' else Path.home()/'.local'/'state'
    return root/'MiFitness06'/(identity(plan)+'.lock')


def compare(selection, api, history, log):
    pilot = selection.pilot
    cloud.verify_markers(api,pilot)
    log.record('MARKERS_OK')
    c.require(cloud.target(api,pilot) == 'EXACT', 'PILOT_MISSING')
    remaining = []
    exact = conflicts = unresolved = verified = 0
    seen = set()
    for i, plan in enumerate(selection.plans,1):
        key = identity(plan)
        seen.add(key)
        state = cloud.target(api,plan)
        if key in history:
            c.require(history[key] == plan['content'], 'BATCH_SCOPE')
            if state == 'EXACT':
                verified += 1
            else:
                unresolved += 1
        elif state == 'EXACT':
            exact += 1
        elif old_receipt(plan).exists():
            unresolved += 1
        elif state == 'EMPTY':
            remaining.append(plan)
        else:
            conflicts += 1
        if i % 10 == 0:
            print('SG checks completed', i, '/', len(selection.plans),flush=True)
    c.require(history.keys() <= seen, 'BATCH_SCOPE')
    log.record('SG_READY',eligible=len(remaining),already_present=exact,conflict=conflicts,
               unresolved=unresolved,verified=verified)
    print('Pilot found on SG. Additional sessions already present',exact,'• verified again',verified,
          '• conflicts',conflicts,'• unresolved',unresolved,'• eligible',len(remaining))
    c.require(not unresolved, 'PREVIOUS_ATTEMPT')
    return remaining
