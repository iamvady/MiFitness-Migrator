"""Per-family approval, a fake encrypted transport and independent raw read-back."""
import json
from dataclasses import replace
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import batch
import batch_ledger
import cloud
import sg_metrics as x
import test_cloud as t
from test_batch import metric, record, sleep, T
from test_migrate import fixture, row


class Server(t.Fake):
    partial = False
    fault = False
    bad_offset = False

    def get(self,url,**options):
        query,key = self.decode('GET',url,options)
        rows = []
        for name,ts,sid,value in self.rows:
            if (name==query['key'] and query['start_time']<=ts<=query['end_time']
                    and url==cloud.ROOT+cloud.RAW):
                rows.append(dict(key=name,time=ts,sid=sid,value=json.dumps(value),
                                 zone_offset=0 if self.bad_offset else 25200))
        return self.response(key,dict(code=0,result=dict(has_more=False,data_list=rows)))

    def post(self,url,**options):
        assert url == cloud.ROOT+cloud.PUT
        self.posts += 1
        body,key = self.decode('POST',url,options)
        group = body['data_list']
        assert 1 <= len(group) <= x.CHUNK and len({r['key'] for r in group})==1
        for r in group:
            assert r['key'] in x.FIELDS and r['zone_offset']==25200
            self.rows.append((r['key'],r['time'],r['sid'],json.loads(r['value'])))
            if self.partial:
                break
        if self.fault:
            raise TimeoutError('private')
        return self.response(key,dict(code=0,result=None))


class TestMetrics(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for p in [patch.object(batch_ledger,'local_folder',return_value=self.root),patch('time.sleep')]:
            p.start()
            self.addCleanup(p.stop)
        self.paths = [self.root/'cn.zip',self.root/'sg.zip']
        markers = [dict(row(T+i,metric=k), Value=json.dumps({'time':T+i,k:1}))
                   for k in t.c.ANCHORS for i in range(4)]
        pilot = sleep(T-10*t.c.DAY)
        self.points = [metric(T-500+i,q=None) for i in range(3)]
        fixture(self.paths[0],'miwear.watch.n67cn',[pilot]+self.points)
        fixture(self.paths[1],'miwear.watch.n67gl',markers)
        batch.confirm_vietnam(self.paths)
        self.plan = x.prepare(self.paths,b'')
        rows = [(r['Key'],int(r['Time']),r['Sid'],json.loads(r['Value'])) for r in markers+[pilot]]
        self.fake = Server(self.plan.pilot,rows)
        session = cloud.replace(t.session(),user_id='synthetic')
        self.api = x.PointReader(session,self.fake,'synthetic')
        self.log = Mock()

    def execute(self,*answers):
        with batch_ledger.exclusive('test.sqlite') as db, patch('builtins.input',side_effect=answers):
            return x.execute(self.api,db,self.plan,self.log)

    def test_exact_sample_then_batch_then_restart(self):
        self.assertEqual(self.execute('SAMPLE 1','IMPORT 2'),0)
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.fake.posts,2)

    def test_partial_crash_reconcile_no_retry(self):
        self.fake.partial = True
        with self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1','IMPORT 2')
        with self.assertRaises(t.c.Stop):
            self.execute()
        self.assertEqual(self.fake.posts,2)
        r = self.plan.rows[-1]
        self.fake.rows.append((r.metric,r.ts,r.sid,json.loads(r.raw)))
        self.assertEqual(self.execute(),0)
        self.assertEqual(self.fake.posts,2)

    def test_timeout_after_success_does_not_continue(self):
        self.fake.fault = True
        with self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1','IMPORT 2')
        self.assertEqual(self.fake.posts,1)
        self.fake.fault = False
        self.execute('IMPORT 2')
        self.assertEqual(self.fake.posts,2)

    def test_wrong_account_and_shape(self):
        for r in [record(sleep()),replace(self.plan.rows[0],uid='unknown'),
                  replace(self.plan.rows[0],sid='other')]:
            with self.assertRaises(t.c.Stop):
                x.payload([r],self.plan,'test')
        with self.assertRaises(t.c.Stop):
            x.payload(self.plan.rows,replace(self.plan,vietnam=False),'test')
        self.assertFalse(self.fake.posts)

    def test_conflicting_offset_stops_after_sample(self):
        self.fake.bad_offset = True
        with self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1')
        self.assertEqual(self.fake.posts,1)

    def test_cancel_bulk_after_qualification(self):
        with self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1','')
        self.assertEqual(self.fake.posts,1)
        self.assertEqual(self.execute('IMPORT 2'),0)
        self.assertEqual(self.fake.posts,2)

    def test_multiple_families_no_duplicate(self):
        other = record(metric(T-100,'steps',q=None))
        self.plan.rows.append(other)
        self.fake.rows.append(('heart_rate',self.plan.rows[-2].ts,'other',json.loads(self.plan.rows[-2].raw)))
        self.assertEqual(self.execute('SAMPLE 2','IMPORT 2'),0)
        self.assertEqual(self.fake.posts,3)
        self.assertEqual(sum(k=='heart_rate' for k,_,_,_ in self.fake.rows),3)

    def test_limits_and_buckets(self):
        boundary = t.c.bounds(t.c.day(T))[0]
        rows = [record(metric(boundary-1+i)) for i in range(102)]
        self.assertEqual([len(g) for g in x.groups(rows)],[1,50,50,1])
        self.api.used = x.MAX_READS
        with self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1')
        self.assertEqual(self.fake.posts,0)

    def test_sleep_reservation_blocks_metrics(self):
        with batch_ledger.exclusive('sg-sleep.sqlite') as db, db:
            db.execute('CREATE TABLE attempts(state TEXT)')
            db.execute("INSERT INTO attempts VALUES('reserved')")
        with self.assertRaises(t.c.Stop), x.sleep_guard():
            self.fail('unresolved sleep reservation')

    def test_reconcile_wide_get_with_no_replay(self):
        first = self.plan.rows[0]
        with batch_ledger.exclusive('test.sqlite') as db, db:
            x.receipts(db,self.plan)
            db.execute("INSERT INTO attempts VALUES(?,?,?,?,?,1,'reserved')",
                       (first.key,first.content,self.plan.pair,'sample','tx'))
        self.fake.rows.append((first.metric,first.ts,first.sid,json.loads(first.raw)))
        check = self.api.check
        def delayed(group, *, historical=False):
            if not historical:
                return {first.key:'absent'}
            return check(group,historical=True)
        with patch.object(self.api,'check',side_effect=delayed), self.assertRaises(t.c.Stop):
            self.execute('')
        self.log.record.assert_any_call('RECONCILED',verified=1,unresolved=0,conflict=0)
        self.assertEqual(self.fake.posts,0)

    def test_incomplete_reconciliation_never_submits(self):
        self.fake.partial = True
        with self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1','IMPORT 2')
        posts = self.fake.posts
        with self.assertRaises(t.c.Stop):
            self.execute()
        self.log.record.assert_any_call('RECONCILED',verified=1,unresolved=1,conflict=0)
        self.assertEqual(self.fake.posts,posts)

    def test_rejected_group_is_not_repeated(self):
        original = x.post
        def reject(api,body):
            if len(body['data_list'])>1:
                return 'SIZE'
            return original(api,body)
        with patch.object(x,'post',side_effect=reject), self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1','IMPORT 2')
        self.log.record.assert_any_call('REQUEST_STOP',reason='BODY_SIZE')
        with batch_ledger.exclusive('test.sqlite') as db:
            _,_,pending = x.review_receipts(self.api,db,self.plan,self.log)
            self.assertEqual(pending,2)
        with self.assertRaises(t.c.Stop):
            self.execute()
        self.assertEqual(self.fake.posts,1)

    def test_isolation_excludes_every_reserved_key(self):
        self.fake.partial = True
        with self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1','IMPORT 2')
        last = record(metric(T-100,q=None))
        self.plan.rows.append(last)
        with batch_ledger.exclusive('test.sqlite') as db, patch('builtins.input',return_value='IMPORT 1'):
            self.assertEqual(x.execute(self.api,db,self.plan,self.log,isolate=True),3)
            history = x.receipts(db,self.plan)
        self.assertEqual(history[self.plan.rows[2].key][1],'reserved')
        self.assertEqual(history[last.key][1],'verified')
        self.assertEqual(self.fake.posts,3)
        self.assertEqual(self.fake.rows[-1][1],last.ts)

    def test_isolation_cannot_bypass_failed_sample(self):
        self.fake.bad_offset = True
        with self.assertRaises(t.c.Stop):
            self.execute('SAMPLE 1')
        with batch_ledger.exclusive('test.sqlite') as db, self.assertRaises(t.c.Stop):
            x.execute(self.api,db,self.plan,self.log,isolate=True)
        self.assertEqual(self.fake.posts,1)

    def test_recover_transient_first_get_only(self):
        error = cloud.requests.ConnectionError('synthetic')
        with patch.object(self.api.getter,'get_json',side_effect=[error,{'code':0}]) as get:
            self.assertEqual(self.api.read_page(cloud.RAW,{}),{'code':0})
            self.assertEqual(get.call_count,2)
        self.assertEqual(self.fake.posts,0)

    def test_no_reconnect_on_tls_partial_or_server_error(self):
        for error,params in [(cloud.requests.exceptions.SSLError(),{}),
                             (cloud.requests.ConnectionError(),{'next_key':'test'}),
                             (cloud.requests.ConnectionError(response=Mock()),{})]:
            with patch.object(self.api.getter,'get_json',side_effect=error) as get:
                with self.assertRaises(cloud.requests.ConnectionError):
                    self.api.read_page(cloud.RAW,params)
                self.assertEqual(get.call_count,1)
        self.assertEqual(self.fake.posts,0)

    def test_limited_connection_recovery(self):
        with patch.object(self.api.getter,'get_json',side_effect=cloud.requests.ConnectionError()) as get:
            with self.assertRaises(cloud.requests.ConnectionError):
                self.api.read_page(cloud.RAW,{})
            self.assertEqual(get.call_count,4)
