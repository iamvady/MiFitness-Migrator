"""Offline evidence and draft validation for the examined 3.60.0i Play build."""
import hashlib, io, json, zipfile

BASE_SHA256 = "9c9ef140540a2d0a61d1972eadeafa7fece1a8cf3f810d4da090658b33f9de05"
PATHS = {
    "fitness": ("/app/v1/data/up_fitness_data", "data_list"),
    "sport": ("/app/v1/data/up_sport_records", "sport_records"),
    "aggregate": ("/app/v1/data/up_aggregated_fitness_data", "data_list"),
}
def verify_bundle(path):
    with zipfile.ZipFile(path) as archive:
        if archive.namelist().count("base.apk") != 1:
            raise ValueError("APKM must have one base.apk")
        if archive.getinfo("base.apk").file_size != 142403764:
            raise ValueError("Different base APK")
        base = archive.read("base.apk")
    if hashlib.sha256(base).hexdigest() != BASE_SHA256:
        raise ValueError("Base APK differs from analyzed build")
    with zipfile.ZipFile(io.BytesIO(base)) as apk:
        mapping = json.loads(apk.read("assets/region.json"))
        dex = apk.read("classes9.dex")
        if mapping.get("VN") != "sg" or not all(p.split("/app/v1/")[1].encode() in dex for p,_ in PATHS.values()):
            raise ValueError("Unexpected region or interface")
    return {"base_sha256": BASE_SHA256, "country": "VN", "region": "sg",
            "matches_examined_base": True, "running_device_verified": False}

def offset(kind, key, obj):
    if kind == "sport" or (kind == "fitness" and key == "sleep"):
        q = obj.get("timezone")
        if type(q) is int and -48 <= q <= 56:
            return q * 900
    return None

def draft(kind, sid, key, category, time, value):
    if kind not in ("fitness", "sport") or not isinstance(value, str):
        raise ValueError("Unexpected draft type")
    obj = json.loads(value)
    if not isinstance(obj,dict) or not key or not sid or type(time) is not int:
        raise ValueError("Incomplete draft")
    item = dict(sid=sid, key=key, time=time, value=value)
    if kind == "sport":
        if not category: raise ValueError("Missing sport category")
        item["category"] = category
    seconds = offset(kind, key, obj)
    if seconds is not None:
        item["zone_offset"] = seconds
    return item

def audit(db):
    stats = {}
    query = """SELECT kind,sid,metric,tag,ts,value FROM classified
               WHERE status='candidate' ORDER BY kind,ts,identity"""
    for kind,sid,key,cat,t,v in db.execute(query):
        item = draft(kind,sid,key,cat,t,v)
        field = PATHS[kind][1]
        # Synthetic envelope round-trip only, no device identifier or network.
        decoded = json.loads(json.dumps({field:[item]},allow_nan=False))[field][0]
        if decoded != item or decoded["value"] != v:
            raise ValueError("Draft round-trip failed")
        group = stats.setdefault(kind, {"round_trip":0,"offset_inferred":0,"offset_unknown":0})
        group["round_trip"] += 1
        group["offset_inferred" if "zone_offset" in item else "offset_unknown"] += 1
    return {"profile":"3.60.0i Play, line 1 (static)","by_kind":stats,
            "ready_for_cloud":False,"cloud_requests":0,
            "unverified":["device runtime","phone_id","zone_name","current target contents",
                          "backfill policy","UI visibility and aggregate generation"]}

def compare_tracks(z, rows):
    from collections import Counter
    sports = {}
    for r in rows(z,"hlth_center_sport_record.csv"):
        sports.setdefault((r["Uid"],r["Sid"],r["Time"]),[]).append(r["Key"])
    counts = Counter()
    if not any(n.endswith("_hlth_center_sport_track_data.csv") for n in z.namelist()):
        return {"table_present":False}
    for r in rows(z,"hlth_center_sport_track_data.csv"):
        match = sports.get((r["Uid"],r["Did"],r["Time"]),[])
        counts[match[0] if len(match)==1 else "unmatched_or_ambiguous"] += 1
    return {"table_present":True,"matches":dict(counts),"downloaded":0}
