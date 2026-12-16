"""Local classification of unreserved candidates. Only fixed counters leave memory."""
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
import getpass
import sqlite3

import batch
import batch_ledger
import check_global as c

FAMILIES = ('intensity','valid_stand','resting_heart_rate','vitality','training_load')
FIELDS = ('time','start_time','end_time','timestamp','date','bpm','value','duration','type',
          'intensity','valid_stand','resting_heart_rate','vitality','training_load',
          'level','score','stand','minutes','items','load','total','status','active_time',
          'start','end','hour','day','count','valid','heart_rate','state','is_valid',
          'points','data','light','moderate','high','low','medium','heavy','current',
          'light_intensity','moderate_intensity','high_intensity','mode','target',
          'is_stand','is_valid_stand','time_zone','timezone','is_completed','minute',
          'resting_hr','daily','increase','amount','daily_score','weekly_score')
SPORT_FIELDS = ('has_url','has_coordinates','has_route','bad_interval','bad_duration',
                'bad_offset','overlap','eligible','total')
SLEEP_FIELDS = ('duplicate_day','overlap','invalid','recent','eligible','total')


@dataclass
class Plan:
    pilot: dict
    pair: str
    sport: list
    sleep: list
    points: list
    scope: batch.Scope
    stats: dict


def previous(name, pair):
    path = batch_ledger.local_folder()/name
    c.require(path.is_file() and not path.is_symlink(),'BATCH_SCOPE')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True,timeout=0)) as db:
        rows = {}
        for key,digest,binding in db.execute('SELECT id,content,pair FROM attempts'):
            c.require(pair == binding,'BATCH_SCOPE')
            rows[key] = digest
        return rows


def unsafe(obj):
    """Never send embedded locations or links with a summary."""
    if isinstance(obj,dict):
        for key,val in obj.items():
            if val is None or val in ('',[],{}):
                continue
            key = key.lower()
            if key in ('lat','lng','lon','latitude','longitude','coordinates','start_latitude',
                       'start_longitude','end_latitude','end_longitude','location'):
                return 'has_coordinates'
            if key in ('gps','route','track','track_points','route_points','gps_points'):
                return 'has_route'
            issue = unsafe(val)
            if issue:
                return issue
    elif isinstance(obj,list):
        for v in obj:
            issue = unsafe(v)
            if issue:
                return issue
    elif isinstance(obj,str) and '://' in obj:
        return 'has_url'
    return None


def sport_issue(r):
    obj = c.valid_object(r.raw)
    start,end,duration = (obj.get(k) for k in ('start_time','end_time','duration'))
    if (r.kind!='sport' or not r.tag or not r.metric or type(start) is not int
            or type(end) is not int or start != r.ts or not start < end <= start+c.DAY):
        return 'bad_interval'
    if type(duration) not in (int,float) or not 0 < duration <= end-start+1:
        return 'bad_duration'
    if type(obj.get('timezone')) is not int or obj['timezone'] != 28:
        return 'bad_offset'
    return unsafe(obj)


def select_sports(records, pilot, counts):
    chosen = []
    for r, status in records:
        if status!='candidate':
            continue
        counts['total'] += 1
        issue = sport_issue(r)
        end = c.valid_object(r.raw)['end_time']
        if not issue and (r.sid != pilot['sid'] or end>=pilot['last']):
            issue = 'bad_interval'
        if not issue and any(s is not r and s.ts < end and
                             c.valid_object(s.raw)['end_time'] > r.ts for s,_ in records):
            issue = 'overlap'
        counts[issue or 'eligible'] += 1
        if not issue:
            chosen.append(r)
    return chosen


def select_sleep(records,pilot,sent,counts):
    chosen = []
    for r, status in records:
        if status!='candidate' or r.ts==pilot['b']:
            continue
        key = c.m.digest(c.m.canonical(['sg',r.uid,r.sid,'sleep',r.ts]))
        if key in sent:
            c.require(sent[key]==r.content,'BATCH_SCOPE')
            continue
        counts['total'] += 1
        reason, start, offset = batch.validate(r,batch.Scope(('sleep',)))
        if reason or offset!=25200:
            issue = 'invalid'
        elif r.ts>=pilot['last']:
            issue = 'recent'
        elif any(s is not r and s.ts>start and c.valid_object(s.raw)['bedtime']<r.ts
                 for s,_ in records):
            issue = 'overlap'
        elif any(s is not r and c.day(s.ts)==c.day(r.ts) for s,_ in records):
            issue = 'duplicate_day'
        else:
            issue = 'eligible'
            chosen.append(dict(pilot,a=start,b=r.ts,raw=r.raw,content=r.content))
        counts[issue] += 1
    return chosen


def shapes(rows):
    counts = Counter()
    for r in rows:
        obj = c.valid_object(r.raw)
        counts['total'] += 1
        counts['matching_time'] += int(obj.get('time')==r.ts)
        counts['matching_start'] += int(obj.get('start_time')==r.ts)
        counts['matching_end'] += int(obj.get('end_time')==r.ts)
        for field in FIELDS:
            if field in obj:
                counts['field_'+field] += 1
                if type(obj[field]) in (int,float):
                    counts['numeric_'+field] += 1
    return counts


def prepare(paths,pwd):
    with c.m.classified_pair(*paths,pwd) as (db,cn,uid,sid,fp):
        c.require(not db.execute('SELECT 1 FROM checkpoints WHERE invalid>0').fetchone(),'INVALID_ROWS')
        with c.m.openzip(paths[1],pwd) as sg:
            pilot = c.source_plan(cn,sg)
        c.require((uid,sid)==(pilot['uid'],pilot['sid']),'WRONG_OWNER')
        pair = c.m.digest(fp)
        scope = batch.pair_scope(batch.Scope(),fp)
        sent = previous('sg-points.sqlite',pair)
        slept = previous('sg-sleep.sqlite',pair)
        stats = {'sport':Counter(),'sleep':Counter()}
        sports, sleeps, points = [], [], []
        for *fields,status in db.execute("""SELECT sid,kind,metric,tag,ts,value,status FROM classified
                  WHERE status='candidate' OR kind='sport' OR (kind='fitness' AND metric='sleep')
                  ORDER BY metric,ts,identity"""):
            r = batch.Record(uid,*fields)
            if r.kind=='sport':
                sports.append((r,status))
            elif r.metric=='sleep':
                sleeps.append((r,status))
            elif r.key in sent:
                c.require(sent[r.key]==r.content,'BATCH_SCOPE')
            else:
                points.append(r)
        for *fields, in db.execute("""SELECT sid,kind,metric,tag,ts,value FROM records
                                      WHERE region='sgp2' AND (kind='sport' OR
                                      (kind='fitness' AND metric='sleep'))"""):
            r = batch.Record(uid,*fields)
            (sports if r.kind=='sport' else sleeps).append((r,'target'))
        workouts = select_sports(sports,pilot,stats['sport'])
        sessions = select_sleep(sleeps,pilot,slept,stats['sleep'])
        for metric in FAMILIES:
            stats[metric] = shapes([r for r in points if r.metric==metric])
        return Plan(pilot,pair,workouts,sessions,points,scope,stats)


def preview(paths,log):
    pwd = getpass.getpass('Password for both original ZIPs: ').encode()
    print('Running offline checks. No sign-in or uploads.',flush=True)
    plan = prepare(paths,pwd)
    for family,counts in plan.stats.items():
        log.record('SHAPE_'+family.upper(),**counts)
    print('Workouts ready for comparison',len(plan.sport),'• sleep sessions',len(plan.sleep),
          '• measurements to classify',len(plan.points))
    print('RESULT REVIEW_OK CLOUD=0')
    return 0
