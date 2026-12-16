"""Offline Xiaomi Mi Fitness data-copy migration planner. No network code."""
import argparse, collections, csv, getpass, hashlib, io, json, pathlib, sqlite3, sys, zipfile, os
from contextlib import contextmanager, closing
VERSION = 5
TABLES = {
    "fitness": ("hlth_center_fitness_data.csv", ""),
    "sport": ("hlth_center_sport_record.csv", "Category"),
    "aggregate": ("hlth_center_aggregated_fitness_data.csv", "Tag"),
}
import global360 as profile
ENDPOINTS = profile.PATHS
KEYS = frozenset("heart_rate resting_heart_rate single_heart_rate sleep steps calories spo2 single_spo2 stress single_stress weight vitality training_load intensity valid_stand".split())
def canonical(v):
    return json.dumps(v, sort_keys=True, ensure_ascii=False, separators=(",",":"), allow_nan=False)
def digest(v):
    return hashlib.sha256(v.encode()).hexdigest()
def filehash(p):
    h=hashlib.sha256()
    with open(p,"rb") as f:
        for b in iter(lambda:f.read(1048576),b""): h.update(b)
    return h.hexdigest()
def rows(z,suffix):
    members=[i for i in z.infolist() if i.filename.endswith("_"+suffix)]
    if len(members)!=1: raise ValueError("Missing/ambiguous table: "+suffix)
    if members[0].file_size>512*1024*1024: raise ValueError("Oversize table")
    with z.open(members[0]) as f, io.TextIOWrapper(f,encoding="utf-8-sig",newline="") as t:
        table=csv.DictReader(t,strict=True)
        fields=table.fieldnames
        required={"Uid","Sid","Key","Time","Value","UpdateTime"}
        for name,tag in TABLES.values():
            if suffix==name and tag: required.add(tag)
        if suffix=="hlth_center_data_source.csv": required={"Uid","Sid","Model","Status"}
        if suffix=="hlth_center_sport_track_data.csv": required={"Uid","Did","Time"}
        if not fields or len(fields)!=len(set(fields)) or not required.issubset(fields):
            raise ValueError("Unexpected header")
        for row in table:
            if None in row or None in row.values(): raise ValueError("Malformed CSV")
            yield row
def openzip(p,pwd):
    z=zipfile.ZipFile(p); z.setpassword(pwd); return z
def sources(z):
    out={}
    for r in rows(z,"hlth_center_data_source.csv"):
        sid=r["Sid"]
        if sid in out: raise ValueError("Duplicate source registry SID")
        out[sid]=(r["Uid"],r["Model"],r["Status"])
    return out
def unique_object(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs): raise ValueError("Duplicate JSON key")
    return obj
def normalize(r,kind,tagcol,uid):
    if not all(r.get(x) for x in ("Uid","Sid","Key","Time","Value","UpdateTime")): raise ValueError("missing field")
    if r["Uid"]!=uid: raise ValueError("unexpected UID")
    if any(not r[k].isascii() or not r[k].isdigit() for k in ("Time","UpdateTime")):
        raise ValueError("Invalid timestamp")
    t=int(r["Time"]); u=int(r["UpdateTime"])
    if not 946684800<=t<4102444800 or not 946684800<=u<4102444800: raise ValueError("timestamp outside 2000-2100 seconds")
    v=json.loads(r["Value"],object_pairs_hook=unique_object,parse_constant=lambda _: (_ for _ in ()).throw(ValueError("nonfinite JSON")))
    if not isinstance(v,dict): raise ValueError("non-object Value")
    tag=r.get(tagcol,"") if tagcol else ""
    if tagcol and not tag: raise ValueError("missing category/tag")
    # Schema sanity only, not clinical validation.
    if kind=="fitness":
        expected={"heart_rate":"bpm","single_heart_rate":"bpm","resting_heart_rate":"bpm","steps":"steps","calories":"calories","spo2":"spo2","single_spo2":"spo2","stress":"stress","single_stress":"stress","weight":"weight"}
        f=expected.get(r["Key"])
        if f and (f not in v or isinstance(v[f],bool) or not isinstance(v[f],(int,float))): raise ValueError("missing numeric metric")
    if kind=="sport" and not all(isinstance(v.get(f),(int,float)) and not isinstance(v.get(f),bool) for f in ("start_time","end_time","duration")):
        raise ValueError("missing sport interval")
    if kind=="sport" and (v["end_time"]<v["start_time"] or v["duration"]<0):
        raise ValueError("invalid sport interval")
    key=canonical([kind,r["Uid"],r["Sid"],r["Key"],tag,t])
    return key,digest(canonical(v)),r["Sid"],r["Key"],tag,t,u,r["Value"]
def db_open(path, fingerprint):
    if path:
        p=pathlib.Path(path)
        if p.exists() and not p.is_file(): raise ValueError("DB path not file")
        if not p.exists():
            fd=os.open(p,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600); os.close(fd)
        db=sqlite3.connect(p)
    else: db=sqlite3.connect(":memory:")
    try:
        initialize(db,fingerprint)
    except BaseException:
        db.close()
        raise
    return db
def initialize(db,fingerprint):
    db.execute("PRAGMA temp_store=MEMORY")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY,v TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS records(region TEXT, kind TEXT, identity TEXT, content TEXT,
      sid TEXT, metric TEXT, tag TEXT, ts INTEGER, updated INTEGER, value TEXT,
      PRIMARY KEY(region,identity,content));
    CREATE INDEX IF NOT EXISTS rec_identity ON records(identity,region);
    CREATE TABLE IF NOT EXISTS checkpoints(region TEXT,kind TEXT,next_row INTEGER,invalid INTEGER,duplicates INTEGER,
      PRIMARY KEY(region,kind));
    CREATE TABLE IF NOT EXISTS batches(batch_id TEXT PRIMARY KEY, count INTEGER, state TEXT);
    """)
    old=db.execute("SELECT v FROM meta WHERE k='fingerprint'").fetchone()
    if old and old[0]!=fingerprint: raise ValueError("Checkpoint belongs to different inputs/config. Use new DB.")
    db.execute("INSERT OR IGNORE INTO meta VALUES('fingerprint',?)",(fingerprint,)); db.commit()
def ingest(db,z,region,kind,uid,chunk,interrupt_after=None):
    suffix,tagcol=TABLES[kind]
    cp=db.execute("SELECT next_row,invalid,duplicates FROM checkpoints WHERE region=? AND kind=?",(region,kind)).fetchone()
    start,invalid,dups=cp or (0,0,0)
    n=start
    for i,r in enumerate(rows(z,suffix)):
        if i<start: continue
        n=i+1
        try:
            record=normalize(r,kind,tagcol,uid)
        except (ValueError,TypeError,KeyError,OverflowError):
            invalid+=1
        else:
            cur=db.execute("INSERT OR IGNORE INTO records VALUES(?,?,?,?,?,?,?,?,?,?)",(region,kind,*record))
            if cur.rowcount==0: dups+=1
        if n%chunk==0 or (interrupt_after is not None and n>=interrupt_after):
            db.execute("INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?,?)",(region,kind,n,invalid,dups));db.commit()
            if interrupt_after is not None and n>=interrupt_after: raise InterruptedError("simulated interruption")
    db.execute("INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?,?)",(region,kind,n,invalid,dups));db.commit()
def classify(db,eligible):
    # Natural identity is a conservative conflict key, not a proven Xiaomi upsert key.
    db.execute("DROP TABLE IF EXISTS temp.classified")
    db.execute("""CREATE TEMP TABLE classified AS
      WITH counts AS (SELECT identity,
        SUM(region='c3') AS nc,SUM(region='sgp2') AS ng FROM records GROUP BY identity)
      SELECT a.*, CASE
      WHEN a.sid<>? THEN 'unmapped_source'
      WHEN c.nc>1 THEN 'source_conflict'
      WHEN c.ng>0 AND EXISTS (SELECT 1 FROM records b WHERE b.region='sgp2' AND b.identity=a.identity AND b.content<>a.content) THEN 'target_conflict'
      WHEN c.ng>0 THEN 'already_present'
      WHEN a.kind='aggregate' THEN 'hold_aggregate'
      WHEN a.kind='fitness' AND a.metric='sleep' AND COALESCE(json_type(a.value,'$.items'),'missing')<>'array' THEN 'hold_sleep_summary'
      WHEN a.kind='fitness' AND a.metric NOT IN (%s) THEN 'hold_metric'
      ELSE 'candidate' END AS status
      FROM records a JOIN counts c USING(identity) WHERE a.region='c3'""" % ",".join("?" for _ in KEYS),(eligible,*sorted(KEYS)))
    db.execute("CREATE INDEX temp.class_status ON classified(status,kind,ts)")
def summary(db):
    result={"mode":"offline dry-run","cloud_requests":0,"counts":{},"candidate_metrics":{},"ingestion":[]}
    for kind,status,n in db.execute("SELECT kind,status,count(*) FROM classified GROUP BY kind,status"):
        result["counts"].setdefault(kind,{})[status]=n
    for metric,n in db.execute("SELECT metric,count(*) FROM classified WHERE status='candidate' GROUP BY metric"):
        result["candidate_metrics"][metric]=n
    for region,kind,n,invalid,dups in db.execute("SELECT * FROM checkpoints ORDER BY region,kind"):
        result["ingestion"].append(dict(region=region,kind=kind,rows=n,invalid=invalid,exact_duplicates=dups))
    result["warnings"]=["Target ZIP is a snapshot, not live cloud state.","Candidate means locally eligible, not a verified request or permission to write.","Aggregate, sleep without segment arrays and non-allowlisted metrics are held; legacy tables and GPX references are not migrated.","Natural key is a local conflict heuristic; unknown records are not overwritten.","Source identity and value content are private; database is plaintext."]
    return result
def preview(db,kind,limit):
    # Local inspection only: no actual HTTP request, no phone ID, no assumed timezone.
    path,field=ENDPOINTS[kind]
    items=[]
    for sid,metric,tag,t,v in db.execute("SELECT sid,metric,tag,ts,value FROM classified WHERE status='candidate' AND kind=? ORDER BY ts,identity LIMIT ?",(kind,limit)):
        item=profile.draft(kind,sid,metric,tag,t,v)
        items.append(item)
    return {"mode":"OFFLINE_DRAFT_NOT_SENDABLE","method":"POST","path":path,"body":{"phone_id":None,field:items},"missing_evidence":["Global host and auth","real phone_id","zone name and offsets absent from export","server defaults and optional metadata","server acceptance/idempotency"]}
def simulate(db,chunk,kind=None,stop_after=None):
    # Partition by endpoint; never mix sport and fitness in the same batch.
    if kind is None:
        parts={k:simulate(db,chunk,k,stop_after) for k in ("fitness","sport")}
        return {"rows":sum(x["rows"] for x in parts.values()),"new_local_batches":sum(x["new_local_batches"] for x in parts.values()),"reused_local_batches":sum(x["reused_local_batches"] for x in parts.values()),"by_kind":parts,"chunk":chunk,"cloud_requests":0}
    # Persist only local batch hashes and simulated acknowledgment; never mark sent.
    cursor=db.execute("SELECT identity,content FROM classified WHERE status='candidate' AND (? IS NULL OR kind=?) ORDER BY identity,content",(kind,kind))
    count=0; new=0; reused=0
    while True:
        batch=cursor.fetchmany(chunk)
        if not batch: break
        bid=digest(canonical([VERSION,kind,chunk,batch]))
        c=db.execute("INSERT OR IGNORE INTO batches VALUES(?,?,'simulated')",(bid,len(batch)))
        count+=len(batch);new+=c.rowcount;reused+=1-c.rowcount;db.commit()
        if stop_after is not None and new>=stop_after: raise InterruptedError("simulated batch interruption")
    return {"rows":count,"new_local_batches":new,"reused_local_batches":reused,"chunk":chunk,"kind":kind,"cloud_requests":0}
@contextmanager
def classified_pair(cn_path,sg_path,pwd,chunk=1000,db_path=None):
    fp=canonical([VERSION,filehash(cn_path),filehash(sg_path)])
    with openzip(cn_path,pwd) as cn,openzip(sg_path,pwd) as sg:
        def active(archive,model):
            matches=[(uid,sid) for sid,(uid,name,status) in sources(archive).items()
                     if name==model and status=="1"]
            if len(matches)!=1 or not all(matches[0]):
                raise ValueError("Expected one active band")
            return matches[0]
        uid,sid=active(cn,"miwear.watch.n67cn")
        if active(sg,"miwear.watch.n67gl")!=(uid,sid):
            raise ValueError("Mismatched archive owners or sources")
        with closing(db_open(db_path,fp)) as db:
            for region,z in (("sgp2",sg),("c3",cn)):
                for kind in TABLES: ingest(db,z,region,kind,uid,chunk)
            classify(db,sid)
            yield db,cn,uid,sid,fp

def run(args,pwd):
    if args.chunk<1 or args.chunk>10000: raise ValueError("chunk must be 1..10000")
    if args.preview_limit<1 or args.preview_limit>100: raise ValueError("preview limit must be 1..100")
    bundle = getattr(args,"apkm",None)
    verified = profile.verify_bundle(bundle) if bundle else None
    with classified_pair(args.cn,args.sg,pwd,args.chunk,args.db) as (db,cn,_,_,_):
        result=summary(db)
        result["base_check"]=verified
        result["track_index"]=profile.compare_tracks(cn,rows)
        result["global_draft_audit"]=profile.audit(db)
        result["blocked_by_invalid_rows"]=any(x["invalid"] for x in result["ingestion"])
        if result["blocked_by_invalid_rows"] and (args.preview or args.simulate):
            result["warnings"].append("Malformed rows in input. Preview and simulation blocked.")
            return result
        result["source_match"]="same UID + same SID + n67cn -> n67gl + active"
        if args.simulate: result["simulation"]=simulate(db,args.chunk)
        if args.preview:
            # Explicit local file only, refuses overwrite, user knows it's sensitive.
            data=preview(db,args.preview_kind,args.preview_limit)
            fd=os.open(args.preview,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
            with os.fdopen(fd,"w",encoding="utf-8") as f: json.dump(data,f,ensure_ascii=False,indent=2)
            result["preview_written"]=True
        return result
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cn",required=True);p.add_argument("--sg",required=True)
    p.add_argument("--apkm",help="Optional strict check against the analyzed Global base APK")
    p.add_argument("--dry-run",action="store_true",help="Default and only mode: no network")
    p.add_argument("--db",help="Optional private local SQLite checkpoint; omit for in-memory run")
    p.add_argument("--chunk",type=int,default=1000)
    p.add_argument("--simulate",action="store_true",help="Local simulated batching (use --db for resume)")
    p.add_argument("--preview",help="Optional local draft path, contains health data, no overwrite")
    p.add_argument("--preview-kind",choices=["fitness","sport"],default="fitness")
    p.add_argument("--preview-limit",type=int,default=3)
    args=p.parse_args()
    pwd=getpass.getpass("ZIP password (not Xiaomi account password): ").encode()
    try: print(json.dumps(run(args,pwd),ensure_ascii=False,indent=2))
    except (ValueError, RuntimeError, OSError, zipfile.BadZipFile, sqlite3.Error) as e:
        # Avoid emitting values from malformed user data or paths.
        print("Failed: "+type(e).__name__+". Check ZIP password, schema and checkpoint path.",file=sys.stderr);return 1
    return 0
if __name__=="__main__": sys.exit(main())
