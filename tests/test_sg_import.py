"""Exercise the SG import boundary exclusively through encrypted synthetic responses."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch, Mock

import batch_ledger as ledger
import cloud
import sg_compare as sg
import sg_import as live
import test_cloud as t
from test_batch import T, sleep, metric
from test_migrate import fixture, row


class ImportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.paths = [self.root/'cn.zip',self.root/'sg.zip']
        markers = []
        for k in t.c.ANCHORS:
            for i in range(4):
                markers.append(dict(row(T+i,metric=k), Value=t.json.dumps({'time':T+i,k:1})))
        self.pilot = sleep(T-10*t.c.DAY)
        self.first = sleep(T-20*t.c.DAY)
        self.second = sleep(T-15*t.c.DAY)
        fixture(self.paths[0],'miwear.watch.n67cn',[self.pilot,self.first,self.second,metric(q=None)])
        fixture(self.paths[1],'miwear.watch.n67gl',markers)
        self.selection = sg.prepare(self.paths,b'')
        self.p = self.selection.pilot
        self.rows = [(r['Key'],int(r['Time']),r['Sid'],t.json.loads(r['Value'])) for r in markers+[self.pilot]]
        self.fake = t.Fake(self.p,self.rows)
        self.session = t.session()
        self.session = cloud.replace(self.session,user_id='synthetic')
        self.api = sg.GetOnly(self.session,self.fake,'synthetic')
        self.log = Mock()
        for mock in [patch.object(ledger,'local_folder',return_value=self.root),
                     patch.object(sg,'old_receipt',return_value=self.root/'pilot.lock'),
                     patch.object(live,'old_receipt',return_value=self.root/'pilot.lock'),
                     patch('time.sleep')]:
            mock.start()
            self.addCleanup(mock.stop)

    def scan(self,previous=None):
        return sg.compare(self.selection,self.api,previous or {},self.log)

    def test_read_only(self):
        self.assertFalse(hasattr(self.api,'post_one'))
        self.assertEqual(self.selection.missing,1)
        self.assertEqual(len(self.scan()),2)
        self.assertEqual(self.fake.posts,0)

    def test_reject_wrong_region_or_account(self):
        for session in [cloud.replace(self.session,region='cn'),t.session()]:
            with self.assertRaises(t.c.Stop):
                sg.GetOnly(session,self.fake,'synthetic')

    def test_pilot_must_be_exact(self):
        self.rows.pop()
        with self.assertRaises(t.c.Stop):
            self.scan()
        self.assertEqual(self.fake.posts,0)

    def test_incomplete_scan(self):
        self.fake.stall = True
        with self.assertRaises(t.c.Stop):
            self.scan()
        self.assertFalse(self.fake.posts)

    def test_cancel(self):
        with ledger.exclusive() as db, patch('builtins.input',return_value=''):
            live.history(db,self.selection)
            with self.assertRaises(t.c.Stop):
                live.transfer(self.scan(),self.selection,self.api,db,self.log)
            self.assertFalse(live.history(db,self.selection))
        self.assertFalse(self.fake.posts)

    def test_verified_restart(self):
        original = self.fake.post
        def post(url,**kw):
            self.fake.p = self.selection.plans[self.fake.posts]
            return original(url,**kw)
        with ledger.exclusive('test.sqlite') as db, patch('builtins.input',return_value='IMPORT 2'), \
             patch.object(self.fake,'post',side_effect=post):
            live.history(db,self.selection)
            self.assertEqual(live.transfer(self.scan(),self.selection,self.api,db,self.log),0)
        with ledger.exclusive('test.sqlite') as db:
            self.assertFalse(self.scan(live.history(db,self.selection)))
        self.assertEqual(self.fake.posts,2)

    def test_timeout_no_replay(self):
        self.fake.p = self.selection.plans[0]
        self.fake.timeout = True
        with ledger.exclusive('test.sqlite') as db, patch('builtins.input',return_value='IMPORT 2'):
            live.history(db,self.selection)
            self.assertEqual(live.transfer(self.scan(),self.selection,self.api,db,self.log),3)
        with ledger.exclusive('test.sqlite') as db:
            with self.assertRaises(t.c.Stop):
                self.scan(live.history(db,self.selection))
        self.assertEqual(self.fake.posts,1)

    def test_interrupted_reservation(self):
        with ledger.exclusive('test.sqlite') as db, patch('builtins.input',return_value='IMPORT 2'), \
             patch.object(cloud.SG,'post_one',side_effect=KeyboardInterrupt):
            live.history(db,self.selection)
            with self.assertRaises(KeyboardInterrupt):
                live.transfer(self.scan(),self.selection,self.api,db,self.log)
        with ledger.exclusive('test.sqlite') as db:
            self.assertEqual(len(live.history(db,self.selection)),1)
            with self.assertRaises(t.c.Stop):
                self.scan(live.history(db,self.selection))

    def test_conflict_and_daily(self):
        self.rows.append(('sleep',self.selection.plans[0]['b'],'other',t.json.loads(self.first['Value'])))
        self.assertEqual(len(self.scan()),1)
        self.fake.daily = [{'time':T}]
        self.assertFalse(self.scan())

    def test_pair_offset_does_not_expand_live_scope(self):
        sg.batch.confirm_vietnam(self.paths)
        plan = sg.prepare(self.paths,b'')
        self.assertEqual((plan.missing,plan.assigned),(0,1))
        self.assertEqual(plan.plans,self.selection.plans)
