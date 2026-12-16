"""Synthetic signed lookups, separate fake file storage and a single durable pilot."""
from contextlib import contextmanager
from dataclasses import replace
import json
import os
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

import batch_ledger
import cloud
import gps_reader as gps
import routes
import runlog
import sg_route as x
import test_cloud as t
from test_batch import T
from test_remainder import workout


class Response:
    def __init__(self,status,body=b''):
        self.status_code = status
        self.body = body
        self.headers = {'Content-Length':str(len(body))}

    def __enter__(self):
        return self

    def __exit__(self,*args):
        pass

    def iter_content(self,size):
        yield self.body


class Remote(t.Fake):
    before = None
    after = None
    wrong_target = False
    wrong_host = False
    wrong_method = False
    empty_map = False
    ticket_count = 0
    corrupt = False
    puts = 0
    fault = None
    src = 'MDEyMzQ1Njc4OWFiY2RlZg'
    dst = 'ZmVkY2JhOTg3NjU0MzIxMA'

    def get(self,url,**kw):
        if '/healthapp/' not in url:
            return super().get(url,**kw)
        assert kw['verify'] and not kw['allow_redirects']
        source = url.startswith(gps.CN_ROOT)
        write = url.endswith(x.UPLOAD)
        assert kw['headers']['region_tag']==('cn' if source else 'sg')
        assert not (source and write)
        path = x.UPLOAD if write else gps.LINK
        params = kw['params']
        nonce = params['_nonce']
        key = t.un64(t.crypto.signed_nonce(t.secret,nonce))
        data = t.crypto.rc4_crypt(key,t.un64(params['data'])).decode()
        assert params==t.crypto.encrypt_query_params(method='GET',path='/healthapp/'+path,
               params={'data':data},nonce=nonce,ssecurity=t.secret,signature_path='/'+path)
        ref = self.ref
        assert json.loads(data)==dict(did=ref.sid,items=[dict(timestamp=ref.timestamp,suffix=gps.suffix(ref))])
        if write:
            self.ticket_count += 1
        method = 'PUT' if write else 'GET'
        host = 'cn' if source else 'sg'
        url = 'https://'+host+'.fds.api.xiaomi.com/object?dummy'
        obj = dict(url=url,method=method,obj_name='object')
        if source or write or self.after:
            obj['obj_key'] = self.src if source else self.dst
        if write and self.wrong_target:
            obj['url'] = url.replace('/object','/other')
        if write and self.wrong_host:
            obj['url'] = 'https://example.invalid/object?dummy'
        if write and self.wrong_method:
            obj['method'] = 'DELETE'
        result = {} if self.empty_map else {gps.server_key(ref):obj}
        return self.response(key,dict(code=0,result=result))

    @contextmanager
    def storage(self):
        server = self
        class Store:
            trust_env = True

            def get(self,url,**kw):
                assert not self.trust_env and kw['verify'] and not kw['allow_redirects']
                assert 'headers' not in kw and 'cookies' not in kw
                if url.startswith('https://cn.'):
                    return Response(200,routes.encode_original(server.original,server.src))
                if server.after:
                    return Response(200,server.after)
                return Response(server.before or 404)

            def put(self,url,**kw):
                assert url=='https://sg.fds.api.xiaomi.com/object?dummy'
                assert not self.trust_env and kw['verify'] and not kw['allow_redirects']
                assert kw['headers']=={'If-None-Match':'*'}
                assert routes.decrypt(kw['data'],server.dst)==server.original
                server.puts+=1
                if server.fault=='interrupted':
                    raise KeyboardInterrupt
                if server.fault=='unknown':
                    raise TimeoutError('private')
                server.after = kw['data']
                if server.corrupt:
                    server.after = routes.encode_original(server.original[:-1]+b'\x01',server.dst)
                if server.fault=='late':
                    raise TimeoutError('private')
                return Response(200)
        yield Store()


@unittest.skipUnless(os.name=='nt','Windows CNG')
class Pilot(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.log = runlog.RunLog(root,'route')
        self.addCleanup(self.log.close)
        pilot,rows = t.plan()
        rows.append(('sleep',pilot['b'],pilot['sid'],json.loads(pilot['raw'])))
        self.r = replace(workout(T-14*t.c.DAY,time=T-14*t.c.DAY,proto_type=22),uid='demo',sid='band')
        self.plan = x.Plan('pair',pilot,[self.r])
        self.http = Remote(pilot,rows)
        self.http.ref = gps.reference(self.r)
        self.http.original = struct.pack('<IbBBBB',self.r.ts,28,2,22,0,0xE0)+b''.join(
            struct.pack('<IfffH',self.r.ts+i,1.+i*.001,2.,1.,0) for i in (0,5,11))
        self.api = x.GetOnly(t.session(),self.http,'demo')
        self.sg = gps.SingaporeReader(t.session(),self.http,'demo')
        self.cn = gps.ChinaReader(replace(t.session(),region='cn'),self.http,'demo')
        for mock in (patch.object(batch_ledger,'local_folder',return_value=root),
                     patch('time.sleep'),patch.object(cloud.requests,'Session',self.http.storage),
                     patch.object(self.cn,'check',return_value='exact'),
                     patch.object(self.sg,'check',return_value='exact')):
            mock.start()
            self.addCleanup(mock.stop)

    def execute(self,*answers,review=False):
        with batch_ledger.exclusive(x.LEDGER) as db,patch('builtins.input',side_effect=answers):
            return x.execute(self.plan,self.api,self.cn,self.sg,db,self.log,review=review)

    def test_exact_round_trip_and_restart(self):
        self.assertEqual(self.execute('GPS 1'),0)
        self.assertEqual(self.execute(),0)
        self.assertEqual((self.http.ticket_count,self.http.puts,self.http.posts),(1,1,0))
        with batch_ledger.exclusive(x.LEDGER) as db:
            self.assertEqual(db.execute('SELECT state FROM pilot').fetchall(),[('verified',)])
        text = self.log.path.read_text()
        for field in ('demo','band','dummy','xiaomi.com',self.http.dst,self.http.src):
            self.assertNotIn(field,text)

    def test_read_only_cancel_and_existing(self):
        self.assertEqual(self.execute(review=True),0)
        with self.assertRaises(t.c.Stop):
            self.execute('')
        self.http.after = b'existing'
        self.assertEqual(self.execute(),3)
        self.assertEqual(self.http.ticket_count,0)

    def test_invalid_region_or_account(self):
        for session in (replace(t.session(),region='cn'),replace(t.session(),user_id='other')):
            self.sg.session = session
            with self.assertRaises(t.c.Stop):
                self.execute()
        self.assertEqual(self.http.ticket_count,0)

    def test_ambiguous_target_is_not_absent(self):
        for code in (200,301,403,500):
            self.http.before = code
            with self.assertRaises(t.c.Stop):
                self.execute()
        self.http.empty_map = True
        with self.assertRaises(t.c.Stop):
            self.execute()
        self.assertEqual(self.http.ticket_count,0)

    def test_summary_changes_after_confirmation(self):
        self.sg.check.side_effect = ['exact','conflict']
        with self.assertRaises(t.c.Stop):
            self.execute('GPS 1')
        self.assertEqual(self.http.ticket_count,0)

    def test_upload_object_drift(self):
        self.http.wrong_target = True
        with self.assertRaises(t.c.Stop):
            self.execute('GPS 1')
        self.assertEqual(self.execute(),3)
        self.assertEqual((self.http.ticket_count,self.http.puts),(1,0))

    def test_wrong_method(self):
        self.http.wrong_method = True
        with self.assertRaises(t.c.Stop):
            self.execute('GPS 1')
        self.assertEqual(self.http.puts,0)

    def test_untrusted_destination(self):
        self.http.wrong_host = True
        with self.assertRaises(t.c.Stop):
            self.execute('GPS 1')
        self.assertEqual(self.http.puts,0)

    def test_crash_retains_receipt(self):
        self.http.fault = 'interrupted'
        with self.assertRaises(KeyboardInterrupt):
            self.execute('GPS 1')
        self.assertEqual(self.execute(),3)
        self.assertEqual((self.http.ticket_count,self.http.puts),(1,1))

    def test_timeout_before_storage(self):
        self.http.fault = 'unknown'
        self.assertEqual(self.execute('GPS 1'),3)
        self.assertEqual(self.execute(),3)
        self.assertEqual(self.http.puts,1)

    def test_timeout_after_storage(self):
        self.http.fault = 'late'
        self.assertEqual(self.execute('GPS 1'),0)
        self.assertEqual(self.http.puts,1)

    def test_changed_binary_is_not_verified(self):
        self.http.corrupt = True
        with self.assertRaises(t.c.Stop):
            self.execute('GPS 1')
        with batch_ledger.exclusive(x.LEDGER) as db:
            self.assertEqual(db.execute('SELECT state FROM pilot').fetchone(),('reserved',))

    def test_changed_pair_blocks_restart(self):
        self.execute('GPS 1')
        self.plan.pair='other'
        with self.assertRaises(t.c.Stop):
            self.execute()
        self.assertEqual(self.http.puts,1)


    def test_reconnect_only_read_without_response(self):
        reader = x.ReadTransport(self.sg,self.log)
        with patch.object(gps.Transport,'get_json',side_effect=[cloud.requests.ReadTimeout(),{}]) as get:
            self.assertEqual(reader.get_json(gps.LINK,{}),{})
            self.assertEqual(get.call_count,2)
        with self.assertRaises(t.c.Stop):
            reader.get_json(x.UPLOAD,{})

    def test_no_retry_during_pagination_or_tls_error(self):
        reader = x.ReadTransport(self.sg,self.log)
        for error,data in [(cloud.requests.ReadTimeout(),{'next_key':'page'}),
                           (cloud.requests.exceptions.SSLError(),{})]:
            with patch.object(gps.Transport,'get_json',side_effect=error) as get:
                with self.assertRaises(cloud.requests.RequestException):
                    reader.get_json(gps.LINK,data)
                self.assertEqual(get.call_count,1)

    def test_dst_appears_during_local_approval(self):
        def confirm(_):
            self.http.after = b'existing'
            return 'GPS 1'
        with patch('builtins.input',side_effect=confirm),batch_ledger.exclusive(x.LEDGER) as db:
            with self.assertRaises(t.c.Stop):
                x.execute(self.plan,self.api,self.cn,self.sg,db,self.log,review=False)
            self.assertEqual(db.execute('SELECT count(*) FROM pilot').fetchone(),(0,))
        self.assertEqual(self.http.ticket_count,0)

    def test_wrong_summary_after_readback(self):
        self.sg.check.side_effect = ['exact','exact','conflict']
        with self.assertRaises(t.c.Stop):
            self.execute('GPS 1')
        with batch_ledger.exclusive(x.LEDGER) as db:
            self.assertEqual(db.execute('SELECT state FROM pilot').fetchone(),('reserved',))
        self.sg.check.side_effect = None
        self.assertEqual(self.execute(review=True),0)
        self.assertEqual((self.http.ticket_count,self.http.puts),(1,1))

    def additional_files(self,count=6):
        self.assertEqual(self.execute('GPS 1'),0)
        self.contents = {self.http.ref:self.http.original}
        self.stored = dict(self.contents)
        self.writes = []
        for i in range(count):
            ts = self.r.ts-(i+1)*t.c.DAY
            r = replace(workout(ts,time=ts,proto_type=22),uid='demo',sid='band')
            self.plan.rows.append(r)
            self.contents[gps.reference(r)] = struct.pack('<IbBBBB',ts,28,2,22,0,0xE0)+b''.join(
                struct.pack('<IfffH',ts+j,1.+j*.001,2.,1.,0) for j in (0,5,11))

        def lookup(reader,ref,*,write=False):
            source = reader is self.cn
            assert not (write and source)
            host = 'cn' if source else 'sg'
            link = 'https://'+host+'.fds.api.xiaomi.com/'+str(ref.timestamp)+'?dummy'
            present = source or ref in self.stored or write
            return dict(method='PUT' if write else 'GET',url=link,ref=ref,
                        obj_key='dummy' if present else '',source=source)

        def download(item):
            return (self.contents if item['source'] else self.stored)[item['ref']]

        for mock in (patch.object(x,'lookup',side_effect=lookup),
                     patch.object(x,'absent',side_effect=lambda a: self.assertFalse(a['obj_key'])),
                     patch.object(gps,'download',side_effect=download),
                     patch.object(x,'put_once',side_effect=self.send_file)):
            mock.start()
            self.addCleanup(mock.stop)

    def send_file(self,sg,ticket,check,plain):
        ref = check['ref']
        self.assertTrue(x.same_object(ticket,check))
        self.assertNotIn(ref,self.stored)
        self.assertEqual(self.contents[ref],plain)
        self.writes.append(ref)
        if self.http.fault=='lost' and len(self.writes)==2:
            raise TimeoutError('private')
        self.stored[ref]=plain
        return True

    def run_batch(self,*answers,review=False):
        with batch_ledger.exclusive(x.LEDGER) as db,patch('builtins.input',side_effect=answers):
            return x.execute_batch(self.plan,self.api,self.cn,self.sg,db,self.log,review=review)

    def test_six_after_pilot_and_repeat(self):
        self.additional_files()
        self.assertEqual(self.run_batch('GPS 6'),0)
        self.assertEqual(self.run_batch(),0)
        self.assertEqual(len(set(self.writes)),6)
        self.assertNotIn(self.http.ref,self.writes)
        with batch_ledger.exclusive(x.LEDGER) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM attachments WHERE state='verified'").fetchone(),(6,))
            self.assertEqual(db.execute("SELECT count(*) FROM pilot WHERE state='verified'").fetchone(),(1,))

    def test_no_more_than_six(self):
        self.additional_files(7)
        with self.assertRaises(t.c.Stop):
            self.run_batch('GPS 7')
        self.assertFalse(self.writes)

    def test_review_or_decline(self):
        self.additional_files()
        self.assertEqual(self.run_batch(review=True),0)
        with self.assertRaises(t.c.Stop):
            self.run_batch('GPS 5')
        self.assertFalse(self.writes)

    def test_confirmed_pilot_must_still_match(self):
        self.additional_files()
        del self.stored[self.http.ref]
        with self.assertRaises(t.c.Stop):
            self.run_batch()
        self.assertFalse(self.writes)

    def test_skip_existing_attachment(self):
        self.additional_files()
        ref = gps.reference(self.plan.rows[-1])
        self.stored[ref]=self.contents[ref]
        self.assertEqual(self.run_batch('GPS 5'),0)
        self.assertNotIn(ref,self.writes)
        self.assertEqual(len(self.writes),5)

    def test_partial_stops_then_late_verification(self):
        self.additional_files()
        self.http.fault='lost'
        self.assertEqual(self.run_batch('GPS 6'),3)
        with self.assertRaises(t.c.Stop):
            self.run_batch()
        self.assertEqual(len(self.writes),2)
        ref=self.writes[-1]
        self.stored[ref]=self.contents[ref]
        self.assertEqual(self.run_batch('GPS 4'),0)
        self.assertEqual(len(self.writes),6)
        self.assertEqual(len(set(self.writes)),6)

    def test_preflight_partial_read(self):
        self.additional_files()
        self.cn.check.side_effect=['exact',t.c.Stop('PARTIAL_READ')]
        with self.assertRaises(t.c.Stop):
            self.run_batch()
        self.assertFalse(self.writes)

    def test_wrong_owner_in_batch(self):
        self.additional_files()
        self.plan.rows[-1]=replace(self.plan.rows[-1],uid='other')
        with self.assertRaises(t.c.Stop):
            self.run_batch()
        self.assertFalse(self.writes)
