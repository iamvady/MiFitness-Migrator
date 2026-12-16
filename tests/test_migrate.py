import unittest, tempfile, pathlib, zipfile, csv, io, json, types
import migrate as m
def row(time=1700000000, val=70, sid="same", metric="heart_rate"):
    return dict(Uid="synthetic",Sid=sid,Key=metric,Time=str(time),Value=json.dumps({"bpm":val,"time":time}),UpdateTime=str(time))
def table(z, suffix, cols, data):
    f=io.StringIO();w=csv.DictWriter(f,fieldnames=cols);w.writeheader();w.writerows(data);z.writestr("export_"+suffix,f.getvalue())
def fixture(path, model, fitness):
    with zipfile.ZipFile(path,"w") as z:
        table(z,"hlth_center_data_source.csv",["Uid","Sid","Model","Status"],[dict(Uid="synthetic",Sid="same",Model=model,Status="1")])
        cols=list(row())
        table(z,m.TABLES["fitness"][0],cols,fitness)
        table(z,m.TABLES["sport"][0],cols+["Category"],[])
        table(z,m.TABLES["aggregate"][0],cols+["Tag"],[])
class Tests(unittest.TestCase):
    def test_conflict_dedup_resume(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d);a=p/"cn.zip";b=p/"sg.zip"
            fixture(a,"miwear.watch.n67cn",[row(),row(),row(1700000001),row(1700000002),row(1700000003),row(1700000003,72),row(1700000004,sid="unknown")])
            fixture(b,"miwear.watch.n67gl",[row(),row(1700000002,71)])
            args=types.SimpleNamespace(cn=a,sg=b,db=p/"db.sqlite",chunk=2,simulate=True,preview=None,preview_limit=3)
            r=m.run(args,b"")
            self.assertEqual(r["counts"]["fitness"],{"already_present":1,"candidate":1,"source_conflict":2,"target_conflict":1,"unmapped_source":1})
            self.assertEqual(r["simulation"]["new_local_batches"],1)
            self.assertEqual(m.run(args,b"")["simulation"]["reused_local_batches"],1)
            c=next(x for x in r["ingestion"] if x["region"]=="c3" and x["kind"]=="fitness")
            self.assertEqual((c["invalid"],c["exact_duplicates"]),(0,1))
            fixture(b,"miwear.watch.n67gl",[])
            with self.assertRaises(ValueError): m.run(args,b"")
    def test_interrupted_ingestion(self):
        with tempfile.TemporaryDirectory() as d:
            p=pathlib.Path(d)/"cn.zip"
            fixture(p,"miwear.watch.n67cn",[row(1700000000+i) for i in range(7)])
            db=m.db_open(None,"test")
            with m.openzip(p,b"") as z:
                with self.assertRaises(InterruptedError): m.ingest(db,z,"c3","fitness","synthetic",2,interrupt_after=3)
                m.ingest(db,z,"c3","fitness","synthetic",2)
            self.assertEqual(db.execute("SELECT count(*) FROM records").fetchone()[0],7)
            m.classify(db,"same")
            with self.assertRaises(InterruptedError):m.simulate(db,2,"fitness",stop_after=1)
            r=m.simulate(db,2,"fitness")
            self.assertEqual((r["new_local_batches"],r["reused_local_batches"]),(3,1))
            db.close()
    def test_wrong_uid_nonfinite(self):
        for r in [row(val=float("nan")),dict(row(),Uid="other"),dict(row(),Time="1700000000000")]:
            with self.assertRaises(ValueError):m.normalize(r,"fitness","","synthetic")
    def test_malformed_blocks(self):
        with tempfile.TemporaryDirectory() as d:
            a=pathlib.Path(d)/"cn.zip"; b=pathlib.Path(d)/"sg.zip"
            fixture(a,"miwear.watch.n67cn",[row(),row(1700000001,val="bad")])
            fixture(b,"miwear.watch.n67gl",[])
            args=types.SimpleNamespace(cn=a,sg=b,db=None,chunk=2,simulate=True,preview=None,preview_limit=3)
            r=m.run(args,b"")
            self.assertTrue(r["blocked_by_invalid_rows"])
            self.assertNotIn("simulation",r)
    def test_draft(self):
        v='{"timezone": 28, "items": []}'
        item=m.profile.draft("fitness","sid","sleep","",1700000000,v)
        self.assertEqual(item["value"],v)
        self.assertEqual(item["zone_offset"],25200)
        self.assertNotIn("zone_name",item)
        sport=m.profile.draft("sport","sid","football","football",1700000000,v)
        self.assertEqual(sport["category"],"football")
        self.assertEqual(sport["zone_offset"],25200)
        self.assertNotIn("zone_offset",m.profile.draft("fitness","sid","heart_rate","",1700000000,v))
    def test_reject_wrong_apkm(self):
        with tempfile.TemporaryDirectory() as d:
            f=pathlib.Path(d)/"sample.apkm"
            with zipfile.ZipFile(f,"w") as z: z.writestr("base.apk","wrong")
            with self.assertRaises(ValueError):m.profile.verify_bundle(f)
    def test_sleep_summary_held(self):
        db=m.db_open(None,"test")
        r=dict(row(metric="sleep"),Value=json.dumps({"bedtime":1699999000,"wake_up_time":1700000000}))
        db.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?)",("c3","fitness",*m.normalize(r,"fitness","","synthetic")))
        m.classify(db,"same")
        self.assertEqual(db.execute("SELECT status FROM classified").fetchone()[0],"hold_sleep_summary")
        db.close()
    def test_preview_no_transport(self):
        db=m.db_open(None,"test")
        db.execute("INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?)",("c3","fitness",*m.normalize(row(),"fitness","","synthetic")))
        m.classify(db,"same");p=m.preview(db,"fitness",1)
        self.assertIsNone(p["body"]["phone_id"])
        self.assertEqual(p["mode"],"OFFLINE_DRAFT_NOT_SENDABLE")
        db.close()
if __name__=="__main__":unittest.main()
