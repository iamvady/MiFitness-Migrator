"""Synthetic offline tests only. Never open owner exports or live state."""
import io
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import batch as b
import batch_ledger as ledger
from test_migrate import fixture, row

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run

T = 1700000000
UID, SID = 'synthetic', 'same'


def metric(t=T, key='heart_rate', q=0, **extra):
    obj = {'time': t, 'bpm' if key == 'heart_rate' else key: 70, **extra}
    if q is not None:
        obj['timezone'] = q
    return dict(row(t, metric=key), Value=json.dumps(obj))


def sleep(t=T, duration=7200, **extra):
    obj = dict(bedtime=t-duration, wake_up_time=t, timezone=28, items=[{'state': 1}])
    obj.update(extra)
    return dict(row(t, metric='sleep'), Value=json.dumps(obj))


def record(r):
    return b.Record(r['Uid'], r['Sid'], 'fitness', r['Key'], '', int(r['Time']), r['Value'])


class Batch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(ledger.os.environ, {'LOCALAPPDATA':str(self.root),'HOME':str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        folder = self.root/'data'/'input'
        folder.mkdir(parents=True)
        self.paths = [folder/('test_'+region+'_data_copy.zip') for region in ('c3','sgp2')]
        state = patch.object(ledger, 'local_folder', return_value=self.root)
        state.start()
        self.addCleanup(state.stop)
        self.store = b.FakeStore(UID, SID, page_size=1)

    def pair(self, rows, sg=()):
        fixture(self.paths[0], 'miwear.watch.n67cn', rows)
        fixture(self.paths[1], 'miwear.watch.n67gl', sg)

    def go(self, **kw):
        result = b.run(self.paths, b'', **kw)
        self.assertEqual(result['candidates'], sum(result[k] for k in b.STATES))
        return result

    def test_stale_pilot_and_conflict(self):
        self.pair([sleep(), metric(), metric(T+1), metric(T+1)])
        pilot = record(sleep())
        self.store.rows = [replace(pilot, raw=json.dumps(json.loads(pilot.raw),sort_keys=True)),
                           record(metric(bpm=71))]
        result = self.go(reader=self.store, simulate=True)
        self.assertEqual((result['already_present'],result['conflict'],result['verified']), (1,1,1))
        self.assertEqual(self.go(reader=self.store,simulate=True)['reserved'],0)
        self.assertEqual(len(self.store.rows),3)

    def test_offsets_travel_scope(self):
        self.pair([metric(q=None),metric(T+1,q=None),metric(T+2),metric(T+3,q=True),
                   metric(T+4,'steps'),metric(T+5,'calories')])
        self.assertEqual(self.go()['missing_offsets'],2)
        scope = b.Scope(('heart_rate',),T,T+4,((T,T+1,28),(T+1,T+2,-4)))
        self.assertEqual(self.go(scope=scope)['eligible'],3)
        with self.assertRaises(ValueError):
            b.Scope(offsets=((T,T+3,0),(T+2,T+4,28)))

    def test_sleep_cross_midnight_and_other_sid(self):
        end = T // b.c.DAY * b.c.DAY + 3600
        self.pair([sleep(end,timezone=0)])
        for other in [sleep(end-4000), sleep(end+10000), sleep(end)]:
            self.store.rows = [replace(record(other),sid='other')]
            self.assertEqual(self.go(reader=self.store)['conflict'],1)
        self.store.rows = [record(sleep(end,timezone=0))]*2
        self.assertEqual(self.go(reader=self.store)['conflict'],1)

    def test_source_and_daily_overlap(self):
        self.pair([sleep(),sleep(T+100)])
        self.assertEqual(self.go()['conflict'],2)
        self.pair([sleep()])
        self.store.rows = [b.Record(UID,SID,'aggregate','sleep','daily_report',T,'{}')]
        self.assertEqual(self.go(reader=self.store)['conflict'],1)

    def test_schema(self):
        for r in [sleep(items=[]),sleep(items=[False]),sleep(is_uncomplete=True),
                  sleep(duration=86401),sleep(wake_up_time=T+1),metric(bpm=3.5),
                  metric(time=T*1000),metric(key='steps',steps=-1)]:
            self.pair([r])
            self.assertEqual(self.go()['policy_held'],1)
        self.pair([dict(metric(),Value='{"bpm":1,"bpm":2}')])
        with self.assertRaises(b.c.Stop):
            self.go()

    def test_partial_or_wrong_reader(self):
        self.pair([metric()])
        good = b.Page(UID,SID,'sgp2',0,0,(),None)
        for bad in [replace(good,uid='other'),replace(good,sid='other'),replace(good,region='c3'),
                    replace(good,total=1),replace(good,next_offset=0),
                    replace(good,rows=(replace(record(metric()),ts=T*1000),),total=1),
                    replace(good,rows=(record(metric()),),total=2,next_offset=1)]:
            with patch.object(self.store,'page',return_value=bad):
                self.assertEqual(self.go(reader=self.store,simulate=True)['unresolved'],1)
        self.assertFalse(self.store.rows)

    def test_restart_after_commit(self):
        self.pair([metric(T+i) for i in range(3)])
        def crash(rows, state):
            state.add_fake(rows)
            raise KeyboardInterrupt
        with patch.object(self.store,'add',side_effect=crash), self.assertRaises(KeyboardInterrupt):
            self.go(resume=True,simulate=True,reader=self.store)
        for _ in range(2):
            result = self.go(resume=True,simulate=True)
            self.assertEqual((result['reserved'],result['verified']),(0,3))

    def test_crash_before_add(self):
        self.pair([metric()])
        with patch.object(self.store,'add',side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.go(resume=True,simulate=True,reader=self.store)
        result = self.go(resume=True,simulate=True)
        self.assertEqual((result['reserved'],result['unresolved']),(0,1))

    def test_partial_success_stops_next_group(self):
        self.pair([metric(T+1),metric(),metric(T+2,'steps')])
        def partial(rows,state):
            state.add_fake(rows[:1])
            self.store.rows.extend(rows[:1])
            raise TimeoutError
        with patch.object(self.store,'add',side_effect=partial):
            result = self.go(reader=self.store,resume=True,simulate=True)
        self.assertEqual((result['verified'],result['unresolved'],result['eligible']),(1,1,1))
        self.assertEqual(self.store.rows[0].ts,T)
        self.assertEqual(self.go(resume=True,simulate=True)['reserved'],0)

    def test_lock_and_binding(self):
        self.pair([metric()])
        with ledger.Ledger('x',True):
            with self.assertRaises(sqlite3.OperationalError):
                with ledger.Ledger('x',True):
                    self.fail('second writer')
        with self.assertRaises(b.c.Stop):
            self.go(resume=True)

    def test_change_snapshot_or_scope(self):
        self.pair([metric()])
        self.go(resume=True)
        with self.assertRaises(b.c.Stop):
            self.go(resume=True,scope=b.Scope(('sleep',)))
        self.pair([metric(T+1)])
        with self.assertRaises(b.c.Stop):
            self.go(resume=True)

    def test_offline_cli_privacy(self):
        self.pair([metric()])
        out = io.StringIO()
        with patch.object(run,'ROOT',self.root), patch('sys.argv',['run.py','batch','--resume']), \
             patch('sys.stdin.isatty',return_value=True), \
             patch('getpass.getpass',return_value='synthetic-password'),redirect_stdout(out):
            with patch.object(out,'isatty',return_value=True), \
                 patch.object(b.FakeStore,'page',side_effect=RuntimeError('token=secret GPS')):
                self.assertEqual(run.main(),2)
        text = out.getvalue()+next((self.root/'logs').glob('*.log')).read_text()
        for token in ('secret','GPS',UID,metric()['Value'],str(T),record(metric()).key):
            self.assertNotIn(token,text)
        data = (self.root/'offline.sqlite').read_bytes()
        for token in ('secret',UID,'bpm',str(T)):
            self.assertNotIn(token.encode(),data)

    def test_separate_process_cannot_reserve(self):
        with ledger.Ledger('lock', True):
            attempt = """import sqlite3, sys
db = sqlite3.connect(sys.argv[1], timeout=0)
try:
    db.execute('BEGIN EXCLUSIVE')
except sqlite3.OperationalError as e:
    sys.exit(0 if 'locked' in str(e) else 2)
sys.exit(1)
"""
            completed = subprocess.run([sys.executable,'-I','-S','-B','-c',attempt,
                                        str(self.root/'offline.sqlite')],timeout=10)
            self.assertEqual(completed.returncode,0)

    def test_reconcile_late_arrival(self):
        self.pair([metric()])
        with patch.object(self.store,'add',side_effect=TimeoutError):
            self.assertEqual(self.go(reader=self.store,resume=True,simulate=True)['unresolved'],1)
        self.store.rows.append(record(metric()))
        result = self.go(reader=self.store,resume=True,simulate=True)
        self.assertEqual((result['verified'],result['reserved']),(1,0))
        self.store.rows.clear()
        self.assertEqual(self.go(reader=self.store,resume=True,simulate=True)['unresolved'],1)

    def test_missing_csv_columns(self):
        import zipfile
        from test_migrate import table
        path = self.root/'invalid.zip'
        with zipfile.ZipFile(path,'w') as z:
            table(z,b.m.TABLES['fitness'][0],['Uid','Sid'],[])
        with zipfile.ZipFile(path) as z, self.assertRaises(ValueError):
            list(b.m.rows(z,b.m.TABLES['fitness'][0]))

    def test_confirmed_vietnam_only_for_original_pair(self):
        self.pair([metric(q=None),metric(T+1,q=0),metric(T+2,key='calories',q=None)])
        b.confirm_vietnam(self.paths)
        result = self.go()
        self.assertEqual((result['assigned_offsets'],result['eligible']),(2,2))
        self.pair([metric(T+5,q=None)])
        self.assertEqual(self.go()['missing_offsets'],1)

    def test_offset_is_external_to_epoch_and_value(self):
        for q, seconds in ((None,25200),(0,0),(-4,-3600)):
            r = record(metric(q=q))
            item = b.draft(r,b.Scope(vietnam=True))
            self.assertEqual((item['time'],item['value'],item['zone_offset']),(T,r.raw,seconds))
        with self.assertRaises(b.c.Stop):
            b.draft(record(metric(q=False)),b.Scope(vietnam=True))
