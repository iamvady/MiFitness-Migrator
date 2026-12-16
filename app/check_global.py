"""Local archive parsing for the Mi Fitness SG pilot."""
import csv, json
from datetime import datetime, timezone, timedelta
from pathlib import Path
import migrate as m

ANCHORS = ('body_momentum', 'light_sensitivity_value')
DAY = 86400
LOCAL = timezone(timedelta(hours=7))

class Stop(Exception):
    pass

def require(ok, message):
    if not ok:
        raise Stop(message)

def valid_object(v):
    def pairs(items):
        out = dict(items)
        require(len(out) == len(items), 'duplicate_json_key')
        return out
    if isinstance(v, str):
        v = json.loads(v, object_pairs_hook=pairs)
    require(isinstance(v,dict), 'bad_json')
    m.canonical(v)  # rejects non-finite floats
    return v

def stamp(t):
    require(type(t) in (str,int) and str(t).isascii() and str(t).isdigit(), 'bad_time')
    t = int(t)
    require(946684800 <= t < 4102444800, 'timestamp_units')
    return t

def day(t):
    return datetime.fromtimestamp(t,LOCAL).date()

def bounds(date):
    start=int(datetime(date.year,date.month,date.day,tzinfo=LOCAL).timestamp())
    return start,start+DAY

def read_csv(z, suffix, columns):
    import io
    members=[x for x in z.infolist() if x.filename.endswith('_'+suffix)]
    require(len(members)==1 and 0<members[0].file_size<=512*1024*1024,'unexpected_table')
    with z.open(members[0]) as f, io.TextIOWrapper(f,encoding='utf-8-sig',newline='') as t:
        table=csv.DictReader(t, strict=True)
        require(table.fieldnames and len(set(table.fieldnames))==len(table.fieldnames)
                and set(columns)<=set(table.fieldnames),'unexpected_header')
        for row in table:
            require(None not in row and None not in row.values(),'malformed_csv')
            yield row

def registry(z,model):
    rs=list(read_csv(z,'hlth_center_data_source.csv',('Uid','Sid','Model','Status')))
    require(len({r['Sid'] for r in rs})==len(rs),'ambiguous_registry')
    ids=[(r['Uid'],r['Sid']) for r in rs if r['Model']==model and r['Status']=='1']
    require(len(ids)==1 and all(ids[0]),'band_not_unique')
    return ids[0]

def health(z,uid):
    for r in read_csv(z,'hlth_center_fitness_data.csv',('Uid','Sid','Key','Time','Value','UpdateTime')):
        require(r['Uid']==uid,'different_account')
        require(r['Key'] and r['Sid'],'empty_key')
        yield r['Key'],stamp(r['Time']),r['Sid'],r['Value']

def event(key,t,sid,value):
    v=valid_object(value)
    require(v.get('time')==t and type(v.get(key)) in (int,float),'invalid_marker')
    return key,t,sid,m.digest(m.canonical(v))

def sleep_interval(t,v):
    a,b=stamp(v.get('bedtime')),stamp(v.get('wake_up_time'))
    require(a<b and b==t,'uncertain_sleep_interval')
    return a,b

def source_plan(cn,sg):
    uid,sid=registry(cn,'miwear.watch.n67cn')
    require(registry(sg,'miwear.watch.n67gl')==(uid,sid),'wrong_target')
    markers=set()
    for k,t,s,v in health(sg,uid):
        if k in ANCHORS and s==sid:
            marker=event(k,t,s,v)
            require(marker not in markers,'duplicate_marker')
            markers.add(marker)
    require(bool(markers),'no_sg_markers')
    last=max(r[1] for r in markers)
    markers={r for r in markers if last-r[1]<DAY and day(r[1])==day(last)}
    keys={(k,t) for k,t,_,_ in markers}
    require(len(keys)==len(markers),'ambiguous_markers')
    collisions=set()
    sleeps=[]
    for k,t,s,v in health(cn,uid):
        if (k,t) in keys:
            collisions.add((k,t))
        if k=='sleep' and s==sid:
            obj=valid_object(v)
            a,b=sleep_interval(t,obj)
            sleeps.append((a,b,obj,v))
    markers={r for r in markers if r[:2] not in collisions}
    require(all(sum(r[0]==k for r in markers)>=3 for k in ANCHORS),'markers_not_distinct')
    # Prefer the latest complete, isolated, segment-backed record well before the transition.
    for a,b,obj,raw in sorted(sleeps,key=lambda x:x[1],reverse=True):
        if b>last-7*DAY or obj.get('is_uncomplete',False) is not False: continue
        if obj.get('timezone')!=28 or not isinstance(obj.get('items'),list) or not obj['items']: continue
        if b-a>DAY or sum(day(e)==day(b) or (s<b and e>a) for s,e,_,_ in sleeps)!=1: continue
        return dict(uid=uid,sid=sid,markers=markers,last=last,a=a,b=b,raw=raw,content=m.digest(m.canonical(obj)))
    raise Stop('no_isolated_sleep')

def compare(plan, data, aggregates=None):
    found=set()
    last=plan['last']
    dates=(day(plan['a']),day(plan['b']))
    first,end=bounds(dates[0])[0],bounds(dates[-1])[1]
    seen_times={(k,t) for k,t,_,_ in plan['markers']}
    matches=overlap=ambiguous=0
    newer=False
    for k,t,s,v in data:
        if t>last and s==plan['sid'] and k in ('heart_rate','steps','sleep'):
            newer=True
        if (k,t) in seen_times:
            e=event(k,t,s,v)
            if e in plan['markers'] and e not in found: found.add(e)
            else: ambiguous+=1
        if k!='sleep': continue
        obj=valid_object(v)
        a,b=sleep_interval(t,obj)
        if t==plan['b'] and s==plan['sid'] and plan['content']==m.digest(m.canonical(obj)):
            matches+=1
        elif (a<plan['b'] and b>plan['a']) or day(b)==dates[-1]:
            overlap+=1
    agg_count=None
    if aggregates is not None:
        agg_count=sum(1 for k,t in aggregates if k=='sleep' and first-DAY<=t<end+DAY)
    if ambiguous or found!=plan['markers']: state='INCONCLUSIVE_MARKERS'
    elif overlap or matches>1: state='REVIEW_OVERLAP'
    elif matches==1: state='ALREADY_PRESENT'
    elif agg_count: state='REVIEW_AGGREGATES'
    elif not newer: state='STALE_OR_INCOMPLETE'
    elif agg_count is None: state='RAW_NOT_SEEN_AGGREGATES_UNCHECKED'
    else: state='NOT_SEEN_IN_SNAPSHOT'
    return {'status':state, 'anchor_matches':len(found),'anchor_expected':len(plan['markers']),
            'newer_band_data':newer,'exact_sleep_matches':matches,'overlap_or_same_day':overlap,
            'nearby_aggregate_rows':agg_count,'write_enabled':False}

def snapshot(plan,z):
    require(registry(z,'miwear.watch.n67gl')==(plan['uid'],plan['sid']),'wrong_target')
    def aggregates():
        for r in read_csv(z,'hlth_center_aggregated_fitness_data.csv',('Uid','Key','Time')):
            require(r['Uid']==plan['uid'],'different_account')
            yield r['Key'],stamp(r['Time'])
    return compare(plan,health(z,plan['uid']),aggregates())

def inspect_pair(cn,sg,pw,sgpw=None):
    with m.openzip(cn,pw) as c, m.openzip(sg,pw if sgpw is None else sgpw) as g:
        return source_plan(c,g)

def single_zip(root,pattern,exclude=None):
    choices=[p for p in root.glob(pattern) if not exclude or p.resolve()!=exclude.resolve()]
    require(len(choices)==1,'select_zip_paths')
    return choices[0]

