import io
import contextlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run
from runlog import RunLog
import test_cloud as t

class Project(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)
        self.log=RunLog(self.folder,'pilot')
        self.addCleanup(self.log.close)

    def events(self):
        return [json.loads(line) for line in self.log.path.read_text().splitlines()]

    def test_version_exits_before_workflow_or_log(self):
        output = io.StringIO()
        with patch('sys.argv', ['run.py', '--version']), patch.object(run, 'RunLog') as log, \
                patch.object(run, 'batch_inputs') as inputs, patch.object(run, 'find_inputs') as legacy, \
                contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as result:
            run.main()
        self.assertEqual(result.exception.code, 0)
        self.assertEqual(output.getvalue().strip(), run.DISPLAY_NAME)
        self.assertRegex(run.DISPLAY_NAME, r'^Mi Fitness Migrator [0-9]+\.[0-9]+\.[0-9]+$')
        log.assert_not_called()
        inputs.assert_not_called()
        legacy.assert_not_called()

    def test_private_text_rejected(self):
        self.log.record('STOP',stage='QR',reason='secret@example.invalid/FakeSession')
        self.assertEqual(self.events()[-1]['reason'],'OTHER')
        for kw in ({'url':'https://example.invalid/'},{'tests':'password'},{'stage':'token'}):
            with self.assertRaises(ValueError):self.log.record('STOP',**kw)
        with self.assertRaises(ValueError):self.log.record('a fake user identifier')
        self.assertEqual(len(self.events()),2)

    def test_unique(self):
        second=RunLog(self.folder,'pilot')
        second.close()
        self.assertNotEqual(second.path,self.log.path)

    def test_inputs(self):
        private=self.folder/'private'
        private.mkdir()
        for name in ['x_c3_data_copy.zip','y_sgp2_data_copy.zip']:(private/name).touch()
        self.assertEqual(len(run.find_inputs(self.folder)),2)
        (self.folder/'other_sgp2_data_copy.zip').touch()
        with self.assertRaises(t.c.Stop):run.find_inputs(self.folder)

    def test_default_offline_guard(self):
        for name in ('socket.connect','socket.getaddrinfo','socket.sendto'):
            with self.assertRaises(RuntimeError):run.local_only(name,())

    def test_cancel_before_cloud(self):
        with patch.object(run,'ROOT',self.folder),patch('sys.argv',['run.py','pilot']),patch('sys.stdin.isatty',return_value=True),patch('sys.stdout.isatty',return_value=True),patch('builtins.input',return_value=''),patch.object(t.x,'main') as cloud_main:
            for name in ['x_c3_data_copy.zip','y_sgp2_data_copy.zip']:(self.folder/name).touch()
            self.assertEqual(run.main(),2)
            cloud_main.assert_not_called()

    def test_audit_does_not_repeat(self):
        p,rows=t.plan()
        fake=t.Fake(p,rows)
        with patch('time.sleep'):
            for expected in ('VERIFIED_RAW ACK','ALREADY_PRESENT'):
                self.assertEqual(t.x.run_once(t.x.SG(t.session(),fake),p,self.folder,self.log),expected)
        self.assertEqual(fake.posts,1)
        self.assertEqual([e['event'] for e in self.events()],
                         ['START','MARKERS_OK','RESERVED','POST_ACK','VERIFIED_RAW','MARKERS_OK','ALREADY_PRESENT'])
        for secret in (p['uid'],p['raw'],p['content'],str(p['b']),p['sid'],'Cookie','https:'):
            self.assertNotIn(secret,self.log.path.read_text())

    def test_unconfirmed_readback_is_success(self):
        p,rows=t.plan()
        fake=t.Fake(p,rows)
        api=t.x.SG(t.session(),fake)
        send=api.post_one
        def ambiguous(body):
            send(body)
            return 'UNCONFIRMED'
        with patch.object(api,'post_one',side_effect=ambiguous),patch('time.sleep'):
            self.assertEqual(t.x.run_once(api,p,self.folder,self.log),'VERIFIED_RAW UNCONFIRMED')
        self.assertEqual([e['event'] for e in self.events()][-2:],['POST_UNCONFIRMED','VERIFIED_RAW'])
