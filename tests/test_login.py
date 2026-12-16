import sys,unittest,threading,time
from pathlib import Path
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parent))
import cloud as x
import login_window as w

class LoginTests(unittest.TestCase):
    def test_poll_starts_without_click(self):
        go=threading.Event()
        finish=threading.Event()
        def fake(uid,publish,cancel):
            publish('https://account.xiaomi.com/fake',None)
            go.set()
            finish.wait(2)
            return 'session'
        a=w.Attempt()
        a.start(fake,'test')
        self.assertTrue(go.wait(2))
        self.assertEqual(a.next()[0],'show')
        finish.set()
        self.assertEqual(a.pending.get(timeout=2)[:2],('ok','session'))
    def test_closed_cannot_return_session(self):
        a=w.Attempt()
        a.pending.put(('ok','stale',None))
        a.close()
        self.assertIsNone(a.next())
        http=Mock()
        with self.assertRaises(x.Stop):x.LoginHTTP(http,a.cancel).get('https://account.xiaomi.com/')
        http.get.assert_not_called()
    def test_late_result_ignored(self):
        a=w.Attempt()
        b=w.Attempt()
        end=threading.Event()
        def fake(uid,notice,cancel):
            cancel.wait(1)
            end.set()
            return 'old'
        a.start(fake,'test')
        a.close()
        self.assertTrue(end.wait(2))
        self.assertIsNone(a.next())
        self.assertIsNone(b.next())
        b.start(lambda *a:'fresh','test')
        self.assertEqual(b.pending.get(timeout=1)[1],'fresh')
    def test_api_error(self):
        a=w.Attempt()
        def fail(*args):raise x.ApiError('private',code=70036)
        a.start(fail,'test')
        event=a.pending.get(timeout=2)
        self.assertEqual(event[0],'error')
        self.assertEqual(x.login_error(event[1]),'API_70036')
    def test_restrict_browser(self):
        for bad in ('http://account.xiaomi.com','https://account.xiaomi.com.evil.net/','https://account.xiaomi.com@foo.invalid/','https://a.mi.com/','https://account.xiaomi.com/\n','https://account.xiaomi.com/test#fragment'):
            with self.assertRaises(ValueError):w.open_account(bad)
        with patch('login_window.os.name','nt'),patch('login_window.os.startfile',create=True) as browser:
            w.open_account('https://sgp.account.xiaomi.com/demo')
            browser.assert_called_once()
    def test_gui_flow(self):
        from types import SimpleNamespace
        import queue
        actions={}
        next_tick=queue.Queue()
        done=threading.Event()
        def button(*a,**kw):
            actions[kw['text']]=kw['command']
            return Mock()
        root=Mock()
        root.winfo_screenwidth.return_value=1440
        root.winfo_screenheight.return_value=900
        root.after.side_effect=lambda ms,cb:next_tick.put(cb)
        root.destroy.side_effect=done.set
        def mainloop():
            self.assertFalse(called.is_set())
            actions['Create QR code']()
            for _ in range(25):
                if done.is_set():break
                time.sleep(0.005)
                next_tick.get(timeout=1)()
            self.assertTrue(done.is_set())
        root.mainloop.side_effect=mainloop
        called=threading.Event()
        def approve(uid,notify,cancel):
            called.set()
            notify('https://account.xiaomi.com/test',None)
            return 'accepted'
        tk=SimpleNamespace(Tk=lambda:root,Label=Mock(),Canvas=Mock(),Frame=Mock(),Button=button)
        with patch.dict('sys.modules',{'tkinter':tk}):
            self.assertEqual(w.auth_window(approve,'a',x.login_error,x.Stop),'accepted')
        self.assertTrue(tk.Canvas.return_value.create_rectangle.called)

if __name__=='__main__':unittest.main()
