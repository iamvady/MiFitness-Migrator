"""All workouts, locations, archives, credentials and transports are synthetic."""
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch

import batch_ledger
import cloud
import gps_reader as gps
import recovery as rec
import routes
import runlog
import sg_metrics as points
import test_cloud as t
from test_batch import metric, T, sleep
from test_migrate import fixture,row
from test_remainder import workout
from test_sg_metrics import Server
import batch


class Manual(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for m in (patch.object(batch_ledger,'local_folder',return_value=self.root),patch('time.sleep')):
            m.start()
            self.addCleanup(m.stop)
        paths = [self.root/'cn.zip',self.root/'sg.zip']
        markers = [dict(row(T+i,metric=k), Value=json.dumps({'time':T+i,k:1}))
                   for k in t.c.ANCHORS for i in range(4)]
        pilot = sleep(T-10*t.c.DAY)
        fixture(paths[0],'miwear.watch.n67cn',[pilot,sleep(T-4*t.c.DAY)]+
                [metric(T-500+i,q=None) for i in range(101)])
        fixture(paths[1],'miwear.watch.n67gl',markers)
        batch.confirm_vietnam(paths)
        for name in ('sg-sleep.sqlite','sg-sleep-extra.sqlite','sg-workouts.sqlite'):
            with batch_ledger.exclusive(name) as db, db:
                db.execute('CREATE TABLE attempts(id,content,pair,state)')
        with batch_ledger.exclusive('sg-sleep.sqlite') as db:
            self.full = rec.prepare(paths,b'',db)
        self.plan = self.full.measurements
        context = batch_ledger.exclusive('test.sqlite')
        self.db = context.__enter__()
        self.addCleanup(context.__exit__,None,None,None)
        points.receipts(self.db,self.plan)
        with self.db:
            self.db.executemany('INSERT INTO attempts VALUES(?,?,?,?,?,?,?)',
              [(r.key,r.content,self.plan.pair,'old','bulk' if i else 'sample',
                int(not i),'reserved' if i else 'verified') for i,r in enumerate(self.plan.rows)])
        rows = [(r['Key'],int(r['Time']),r['Sid'],json.loads(r['Value'])) for r in markers+[pilot]]
        self.fake = Server(self.plan.pilot,rows)
        self.existing(0)
        self.api = points.PointReader(cloud.replace(t.session(),user_id='synthetic'),self.fake,'synthetic')
        self.log = runlog.RunLog(self.root,'recover')
        self.addCleanup(self.log.close)

    def existing(self,i):
        r = self.plan.rows[i]
        self.fake.rows.append((r.metric,r.ts,r.sid,json.loads(r.raw)))

    def run_case(self,*answers,review=False):
        with patch('builtins.input',side_effect=answers):
            return rec.reconcile(self.api,self.db,self.plan,self.log,review=review)

    def test_manual_scope_and_restart(self):
        self.assertEqual(self.run_case('RECOVER 100'),0)
        self.assertEqual(self.run_case(),0)
        self.assertEqual(self.fake.posts,4)
        self.assertEqual(self.db.execute('SELECT count(*),count(distinct tx) FROM manual').fetchone(),(100,4))
        self.assertEqual(self.db.execute("SELECT count(*) FROM attempts WHERE approval='old'").fetchone(),(101,))

    def test_review_only_late_arrival_and_sleep(self):
        self.existing(1)
        self.assertEqual(self.run_case(review=True),99)
        self.assertEqual(rec.sleep_review(self.api,self.full.sleep,self.log),1)
        self.assertFalse(self.fake.posts)

    def test_cancel_or_change_account(self):
        with self.assertRaises(t.c.Stop):
            self.run_case('')
        self.api.session = t.session()
        with self.assertRaises(t.c.Stop):
            self.run_case('RECOVER 100')
        self.assertFalse(self.fake.posts)

    def test_missing_receipt_store_is_not_complete(self):
        with batch_ledger.exclusive() as empty,self.assertRaises(t.c.Stop):
            rec.pending(empty,self.plan)
        self.assertFalse(self.fake.posts)

    def test_missing_control(self):
        self.fake.rows.pop()
        with self.assertRaises(t.c.Stop):
            self.run_case()
        self.assertFalse(self.fake.posts)

    def test_disagreeing_windows(self):
        original = self.api.check
        def check(rows,*,historical=False):
            result = original(rows,historical=historical)
            if historical:
                result[self.plan.rows[2].key]='exact'
            return result
        with patch.object(self.api,'check',side_effect=check):
            self.assertEqual(self.run_case('RECOVER 99'),1)
        self.assertEqual(self.fake.posts,4)

    def test_partial_then_separate_approval(self):
        self.fake.partial = True
        with self.assertRaises(t.c.Stop):
            self.run_case('RECOVER 100')
        self.assertEqual(self.run_case(review=True),99)
        self.fake.partial = False
        self.assertEqual(self.run_case('RECOVER 75'),24)
        self.assertEqual(self.run_case(),24)
        self.assertEqual(self.fake.posts,4)

    def test_interruption_after_manual_receipt(self):
        with patch.object(points,'post',side_effect=KeyboardInterrupt),self.assertRaises(KeyboardInterrupt):
            self.run_case('RECOVER 100')
        with self.assertRaises(t.c.Stop):
            self.run_case('RECOVER 100')
        self.assertFalse(self.fake.posts)
        self.assertEqual(self.db.execute("SELECT count(*) FROM manual").fetchone(),(25,))

    def test_bad_page_no_reservation(self):
        with patch.object(self.api,'check',side_effect=t.c.Stop('PARTIAL_READ')),self.assertRaises(t.c.Stop):
            self.run_case('RECOVER 100')
        self.assertEqual(self.db.execute('SELECT count(*) FROM manual').fetchone(),(0,))
        self.assertFalse(self.fake.posts)


class GPS(unittest.TestCase):
    def setUp(self):
        self.ref = gps.reference(workout(time=T,proto_type=22))
        self.data = struct.pack('<IbBBBB',T,28,2,22,0,0xE0)+b''.join(
            struct.pack('<IfffH',T+i,10+i*.001,5.,1.,0) for i in (0,5,70,75))

    @unittest.skipUnless(os.name=='nt','native Windows CNG')
    def test_cng(self):
        self.assertEqual(routes.decrypt(b'nlYQmZYaud_7Gpk0pTNYhA==','MDEyMzQ1Njc4OWFiY2RlZg'),b'synthetic')

    @unittest.skipUnless(os.name=='nt','native Windows CNG')
    def test_global_envelope_matches_external_vector(self):
        key = 'MDEyMzQ1Njc4OWFiY2RlZg'
        self.assertEqual(routes.encode_original(b'synthetic',key),b'"nlYQmZYaud_7Gpk0pTNYhA"')

    @unittest.skipUnless(os.name=='nt','native Windows CNG')
    def test_original_gps_survives_key_change(self):
        a,b = 'MDEyMzQ1Njc4OWFiY2RlZg','ZmVkY2JhOTg3NjU0MzIxMA'
        source = routes.encode_original(self.data,a)
        plain = routes.decrypt(source,a)
        routes.track(plain,self.ref,T,T+80)
        target = routes.encode_original(plain,b)
        self.assertNotEqual(source,target)
        self.assertEqual(routes.decrypt(target,b),self.data)
        for n in (1,15,16,17,32,4096):
            self.assertEqual(routes.decrypt(routes.encode_original(b'X'*n,b),b),b'X'*n)

    def test_no_unsupported_gps_key(self):
        with self.assertRaises(ValueError):
            routes.encode_original(self.data,'eA')

    def test_track_and_export(self):
        segments = routes.track(self.data,self.ref,T,T+80)
        self.assertEqual(list(map(len,segments)),[2,2])
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)/'offline'
            routes.export(folder,[(t.c.day(T),segments)])
            html = (folder/'index.html').read_text(encoding='utf-8')
            self.assertIn("connect-src 'none'",html)
            self.assertIn('<html lang="en">',html)
            self.assertIn(f'Workout 01 · {t.c.day(T):%Y-%m-%d}</option>',html)
            self.assertIn('Download GPX',html)
            self.assertIn('aria-label="GPS route diagram"',html)
            self.assertNotIn('https://',html)
            self.assertEqual((folder/'route-01.gpx').read_bytes().count(b'<trkpt '),4)
            with self.assertRaises(FileExistsError):
                routes.export(folder,[])

    def test_global_report_and_gps_lookup_share_original_key(self):
        import base64
        import hashlib
        row = workout(T-300,time=T,proto_type=22)
        ref = gps.reference(row)
        self.assertNotEqual(row.ts,ref.timestamp)
        # Reconstruct the Play client's lookup independently of mifit.fds.ids.
        def encode(raw):
            return base64.urlsafe_b64encode(raw).rstrip(b'=').decode('ascii')
        packed = T.to_bytes(4,'little') + bytes((28,128+4*22+2))
        sid_hash = hashlib.sha1(row.sid.encode(),usedforsecurity=False).digest()
        expected = encode(packed)+'_'+encode(sid_hash)+'_'+str(T)
        self.assertEqual(gps.server_key(ref),expected)
        for changed in [workout(time=T+1,proto_type=22),workout(time=T,proto_type=23),
                        workout(time=T,proto_type=22,sid='other')]:
            self.assertNotEqual(gps.server_key(gps.reference(changed)),expected)

    def test_bad_file_and_wrong_time(self):
        for plain in (b'',self.data[:-1],self.data[:6]+bytes([23])+self.data[7:],
                      self.data[:17]+struct.pack('<f',float('nan'))+self.data[21:]):
            with self.assertRaises(ValueError):
                routes.track(plain,self.ref,T,T+80)
        with self.assertRaises(ValueError):
            routes.track(self.data,self.ref,T,T+20)

    def test_restricted_hosts(self):
        self.assertTrue(gps.allowed_url('https://test.fds.api.xiaomi.com/x'))
        for url in ('http://test.fds.api.xiaomi.com','https://test.fds.api.xiaomi.com.evil',
                    'https://test.fds.api.xiaomi.com@evil','https://t.fds.api.xiaomi.com:80',
                    'https://x.invalid','https://u@t.fds.api.xiaomi.com'):
            with self.assertRaises(t.c.Stop):
                gps.download(dict(url=url,method='GET'))

    def test_china_only_allowlisted_get(self):
        http = Mock()
        with self.assertRaises(t.c.Stop):
            gps.ChinaReader(t.session(),http,'demo')
        reader = gps.ChinaReader(cloud.replace(t.session(),region='cn'),http,'demo')
        with self.assertRaises(t.c.Stop):
            reader.get(cloud.ROOT+gps.LINK)
        http.get.assert_not_called()
        http.get.return_value.status_code=302
        with self.assertRaises(t.c.Stop):
            reader.get(gps.CN_ROOT+'healthapp/'+gps.LINK)
        self.assertFalse(http.get.call_args.kwargs['allow_redirects'])

    def test_lookup_and_log_privacy(self):
        reader = Mock()
        reader.getter.get_json.return_value = dict(code=0,result={gps.server_key(self.ref):dict(url='private')})
        self.assertEqual(gps.links(reader,[self.ref]),{})
        with tempfile.TemporaryDirectory() as temp:
            log = runlog.RunLog(temp,'recover')
            log.record('GPS_STOP',reason='private')
            with self.assertRaises(ValueError):
                log.record('GPS_DONE',url=10)
            log.close()
            self.assertNotIn('private',log.path.read_text())

    def test_summary_match_required_and_review_never_downloads(self):
        plan = Mock(pilot={'uid':'synthetic','sid':'same'},sport=[workout(time=T,proto_type=22)])
        session = cloud.replace(t.session(),user_id='synthetic')
        with tempfile.TemporaryDirectory() as root, patch.object(gps.ChinaReader,'check') as check, \
                patch.object(gps,'links') as links,patch.object(gps,'download') as download:
            check.return_value = 'conflict'
            gps.recover(plan,session,Path(root),Mock())
            links.assert_not_called()
            check.return_value = 'exact'
            links.return_value = {self.ref:dict(obj_key='private')}
            gps.recover(plan,session,Path(root),Mock(),inspect=True)
            download.assert_not_called()
            self.assertFalse(list(Path(root).iterdir()))

    def test_end_to_end_gps_no_secret_in_log(self):
        plan = Mock(pilot={'uid':'synthetic','sid':'same'},sport=[workout(time=T,proto_type=22)])
        session = cloud.replace(t.session(),user_id='synthetic')
        item = dict(obj_key='private',method='GET',url='https://test.fds.api.xiaomi.com/private')
        with tempfile.TemporaryDirectory() as root, patch.object(gps.ChinaReader,'check',return_value='exact'), \
                patch.object(gps,'links',side_effect=[{self.ref:item},{}]), \
                patch.object(gps,'download',return_value=self.data):
            log = runlog.RunLog(root,'recover')
            try:
                gps.recover(plan,session,Path(root),log)
            finally:
                log.close()
            self.assertEqual(len(list(Path(root).glob('data/routes/*/*.gpx'))),1)
            self.assertNotIn('private',log.path.read_text())
            self.assertIn('GPS_SG',log.path.read_text())

    def test_session_redirect_or_size_limit(self):
        item = dict(obj_key='private',method='GET',url='https://test.fds.api.xiaomi.com/private')
        with patch.object(cloud.requests,'Session') as factory,patch('time.sleep'):
            http = factory.return_value.__enter__.return_value
            reply = http.get.return_value.__enter__.return_value
            for status in (302,200):
                reply.status_code = status
                reply.headers = {'Content-Length':str(gps.MAX_BODY+1)}
                with self.assertRaises(t.c.Stop):
                    gps.download(item)
            self.assertFalse(http.trust_env)
            self.assertFalse(http.get.call_args.kwargs['allow_redirects'])
            self.assertTrue(http.get.call_args.kwargs['verify'])
            reply.iter_content.assert_not_called()
