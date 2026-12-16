import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from dataclasses import replace

import batch
import batch_ledger
import cloud
import remainder
import sg_finish as f
import sg_workouts as w
import test_cloud as t
from test_remainder import workout
from test_batch import T, record, metric
from test_sg_metrics import Server


class SportServer(Server):
    def __init__(self,p,rows):
        super().__init__(p,rows)
        self.sports = []
        self.fail = False

    def get(self,url,**options):
        if url != cloud.ROOT+w.READ:
            return super().get(url,**options)
        query,key = self.decode('GET',url,options)
        rows = [r for r in self.sports if query['start_time'] < r['time'] <= query['end_time']]
        result = dict(sport_records=rows,has_more=self.stall)
        if self.bad:
            result.pop('sport_records')
        return self.response(key,dict(code=0,result=result),302 if self.http_error else 200)

    def post(self,url,**options):
        if url!=cloud.ROOT+w.WRITE:
            return super().post(url,**options)
        self.posts += 1
        payload,key = self.decode('POST',url,options)
        assert set(payload)=={'phone_id','sport_records'}
        assert len(payload['sport_records'])==1
        r = payload['sport_records'][0]
        assert r['category']=='outdoor' and r['zone_offset']==25200
        if self.fail:
            raise TimeoutError
        self.sports.append(r)
        return self.response(key,dict(code=0,result=None))


class Finish(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for mock in [patch.object(batch_ledger,'local_folder',return_value=self.root),patch('time.sleep')]:
            mock.start()
            self.addCleanup(mock.stop)
        pilot,rows = t.plan()
        rows.append(('sleep',pilot['b'],pilot['sid'],json.loads(pilot['raw'])))
        self.api = SportServer(pilot,rows)
        self.reader = w.SportReader(t.session(),self.api,pilot['uid'])
        self.rows = [replace(workout(T-i*86400),uid='demo',sid='band') for i in (14,15)]
        self.plan = remainder.Plan(pilot,'pair',self.rows,[],[],batch.Scope(vietnam=True),
                                   {'sport':{'total':2}})
        self.log = Mock()

    def run_sport(self,*answers):
        with batch_ledger.exclusive('test.sqlite') as db,patch('builtins.input',side_effect=answers):
            w.migrate(self.plan,self.reader,db,self.log)

    def test_sport_summary_and_resume(self):
        self.run_sport('WORKOUT SAMPLE 1','WORKOUT 1')
        self.run_sport()
        self.assertEqual(self.api.posts,2)
        self.assertEqual(len(self.api.sports),2)

    def test_no_write_review(self):
        with batch_ledger.exclusive('test.sqlite') as db:
            pending,qualified = w.scan(self.plan,self.reader,db,self.log)
        self.assertEqual(len(pending),2)
        self.assertFalse(qualified)
        self.assertEqual(self.api.posts,0)

    def test_cancel_after_sample(self):
        with self.assertRaises(t.c.Stop):
            self.run_sport('WORKOUT SAMPLE 1','')
        self.assertEqual(self.api.posts,1)
        self.run_sport('WORKOUT 1')
        self.assertEqual(self.api.posts,2)

    def test_sport_failed_sample_never_repeated(self):
        self.api.fail = True
        with self.assertRaises(t.c.Stop):
            self.run_sport('WORKOUT SAMPLE 1')
        with self.assertRaises(t.c.Stop):
            self.run_sport()
        self.assertEqual(self.api.posts,1)

    def test_sport_conflict(self):
        r = self.rows[0]
        row = w.body(self.plan,r,'client')['sport_records'][0]
        for change in [dict(category='other'),dict(sid='other'),dict(zone_offset=0),
                       dict(value=json.dumps(dict(json.loads(row['value']),duration=10)))]:
            self.api.sports = [dict(row,**change)]
            self.assertEqual(self.reader.check(r),'conflict')
        self.api.sports = [row,row]
        self.assertEqual(self.reader.check(r),'conflict')

    def test_sport_guards(self):
        with self.assertRaises(t.c.Stop):
            w.SportReader(t.session(),self.api,'other')
        for attr in ('http_error','stall','bad'):
            with patch.object(self.api,attr,True), self.assertRaises(t.c.Stop):
                self.reader.check(self.rows[0])
        self.assertFalse(self.api.posts)

    def test_new_shapes(self):
        for key,obj in [('intensity',dict(time=T,active=1)),('valid_stand',dict(start_time=T,end_time=T+120)),
                        ('resting_heart_rate',dict(bpm=1)),('vitality',dict(active=1)),
                        ('training_load',dict(load=1))]:
            r = record(dict(metric(key=key),Value=json.dumps(obj)))
            self.assertTrue(f.valid(r))
            self.assertFalse(f.valid(replace(r,raw='{"time":false}')))
            self.assertFalse(f.valid(replace(r,raw='{"link":"https://invalid"}')))

    def test_additional_metrics_verify_then_resume(self):
        self.plan.points = [replace(record(dict(metric(T-i,key='resting_heart_rate'),
                                   Value='{"bpm":5}')),uid='demo',sid='band') for i in (3,2,1)]
        extra = f.selection(self.plan)
        api = f.ExtraReader(t.session(),self.api,'demo')
        for answers in (['SAMPLE 1','IMPORT 2'],[]):
            with batch_ledger.exclusive('extra.sqlite') as db,patch('builtins.input',side_effect=answers):
                self.assertEqual(f.points.execute(api,db,extra,self.log,builder=f.build),0)
        self.assertEqual(self.api.posts,2)

    def test_standing_overlap_other_sid(self):
        r = replace(record(dict(metric(T,key='valid_stand'),Value=json.dumps(
            dict(start_time=T,end_time=T+3600)))),uid='demo',sid='band')
        self.api.rows.append((r.metric,T-10,'other',dict(start_time=T-10,end_time=T+50)))
        api = f.ExtraReader(t.session(),self.api,'demo')
        self.assertEqual(api.check([r])[r.key],'conflict')

    def test_extra_sleep_reconciliation(self):
        pilot = self.plan.pilot
        self.plan.stats['sleep'] = {'total':1}
        start, end = pilot['a']-3*86400,pilot['b']-3*86400
        value = json.loads(pilot['raw'])
        value.update(bedtime=start,wake_up_time=end)
        session = dict(pilot,raw=json.dumps(value),a=start,b=end,
                       content=t.c.m.digest(t.c.m.canonical(value)))
        self.plan.sleep = [session]
        server = t.Fake(session,self.api.rows)
        api = f.sg_compare.GetOnly(t.session(),server,'demo')
        with patch.object(f.sg_compare,'old_receipt',return_value=self.root/'old.lock'), \
             patch.object(f.sg_import,'old_receipt',return_value=self.root/'old.lock'):
            f.sleep_phase(self.plan,api,self.log,True)
            self.assertEqual(server.posts,0)
            with patch('builtins.input',return_value='IMPORT 1'):
                f.sleep_phase(self.plan,api,self.log,False)
            f.sleep_phase(self.plan,api,self.log,False)
        self.assertEqual(server.posts,1)

    def test_incomplete_page_no_sample(self):
        with patch.object(self.reader,'read_page',return_value={'code':0,'result':{'sport_records':[]}}):
            with self.assertRaises(t.c.Stop):
                self.reader.check(self.rows[0])
        self.assertEqual(self.api.posts,0)

    def test_reserved_keys_are_excluded_regardless_of_state(self):
        with batch_ledger.exclusive('prior.sqlite') as db, db:
            db.execute('CREATE TABLE attempts(id TEXT,content TEXT,pair TEXT,state TEXT)')
            db.execute("INSERT INTO attempts VALUES('one','hash','pair','reserved')")
        self.assertEqual(remainder.previous('prior.sqlite','pair'),{'one':'hash'})
        with self.assertRaises(t.c.Stop):
            remainder.previous('prior.sqlite','other')

    def test_bad_password_can_cancel_before_auth(self):
        with patch.object(f.getpass,'getpass',side_effect=['bad','']), \
             patch.object(remainder,'prepare',side_effect=RuntimeError('Bad password for file fake')), \
             patch.object(cloud,'authorize') as auth, self.assertRaises(t.c.Stop):
            f.main([],self.log)
        auth.assert_not_called()

    def test_intensity_marker_preserves_original_value(self):
        event = replace(record(dict(metric(T-10,key='intensity'),Value=json.dumps({'time':T-10}))),
                        uid='demo',sid='band')
        self.assertTrue(f.valid(event))
        self.assertFalse(f.valid(replace(event,ts=T)))
        self.assertFalse(f.valid(replace(event,metric='vitality')))
        self.assertFalse(f.valid(replace(event,raw='{}')))
        self.plan.points=[event]
        item=f.build([event],f.selection(self.plan),'client')['data_list'][0]
        self.assertEqual(item['value'],event.raw)
        self.assertEqual(item['zone_offset'],25200)

    def test_new_family_does_not_replay_existing_samples(self):
        events = [replace(record(dict(metric(T-i,key='intensity'),Value=json.dumps({'time':T-i}))),
                          uid='demo',sid='band') for i in (3,2)]
        other = replace(record(dict(metric(T-1,key='resting_heart_rate'),Value='{"bpm":1}')),
                        uid='demo',sid='band')
        api = f.ExtraReader(t.session(),self.api,'demo')
        for rows,answers in [([other],['SAMPLE 1']),(events+[other],['SAMPLE 1','IMPORT 1']),
                             (events+[other],[])]:
            self.plan.points=rows
            with batch_ledger.exclusive('expand.sqlite') as db,patch('builtins.input',side_effect=answers):
                f.points.execute(api,db,f.selection(self.plan),self.log,builder=f.build)
        self.assertEqual(self.api.posts,3)
