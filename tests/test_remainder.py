import json
import unittest
from collections import Counter
from unittest.mock import patch

import batch
import remainder as rem
from test_batch import T, record, metric, sleep


def workout(t=T, sid='same', **kw):
    obj = dict(start_time=t,end_time=t+3600,duration=3500,timezone=28)
    obj.update(kw)
    return batch.Record('synthetic',sid,'sport','running','outdoor',t,json.dumps(obj))


class Remainder(unittest.TestCase):
    def test_overlap_across_sids(self):
        a,b = workout(),workout(T+1,sid='other')
        pilot = dict(last=T+5000,sid='same')
        self.assertEqual(rem.select_sports([(a,'candidate')],pilot,Counter()),[a])
        self.assertFalse(rem.select_sports([(a,'candidate'),(b,'target')],pilot,Counter()))

    def test_privacy(self):
        for kw in (dict(x='https://example.invalid/'),dict(data=[dict(lat=1)]),
                   dict(duration=99999),dict(timezone=False),dict(end_time=T*1000)):
            self.assertTrue(rem.sport_issue(workout(**kw)))
        stats = rem.shapes([record(metric(**{'private_key':'secret'}))])
        self.assertEqual(stats['matching_time'],1)
        self.assertNotIn('private',str(stats))
        self.assertNotIn('secret',str(stats))

    def test_sleep_and_reserved(self):
        p = dict(b=T-86400,last=T+1)
        r = record(sleep())
        self.assertEqual(len(rem.select_sleep([(r,'candidate')],p,{},Counter())),1)
        other = record(sleep(T-10))
        self.assertFalse(rem.select_sleep([(r,'candidate'),(other,'target')],p,{},Counter()))
        key = rem.c.m.digest(rem.c.m.canonical(['sg',r.uid,r.sid,'sleep',r.ts]))
        self.assertFalse(rem.select_sleep([(r,'candidate')],p,{key:r.content},Counter()))
