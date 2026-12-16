"""Offline only. All responses, credentials and measurements here are synthetic."""
from pathlib import Path
import sys,unittest,json,base64,tempfile
from types import SimpleNamespace
from unittest.mock import patch,Mock
sys.path.insert(0,str(Path(__file__).resolve().parent))
import cloud as x
from cloud import c,crypto
from mifit.auth.session import Session
b64=lambda data:base64.b64encode(data).decode('ascii')
un64=base64.b64decode
secret=b64(b'abcdefghijklmnop')
def session():
    return Session('demo','fake','invalid',secret,'sg','')
def plan():
    t=1700000000
    b=t-10*c.DAY
    obj=dict(bedtime=b-7200,wake_up_time=b,timezone=28,items=[dict(state=1)])
    rows=[(k,t+i,'band',dict(time=t+i,**{k:1})) for k in c.ANCHORS for i in range(4)]
    return dict(uid='demo',sid='band',a=b-7200,b=b,content=c.m.digest(c.m.canonical(obj)),
        raw=json.dumps(obj),last=t+3,markers={c.event(*r) for r in rows}),rows

class Fake:
    def __init__(self,p,rows):
        self.p=p
        self.rows=rows
        self.posts=0
        self.daily=[]
        self.timeout=False
        self.reject=False
        self.bad=False
        self.http_error=False
        self.stall=False
    def decode(self,method,url,options):
        assert options['allow_redirects'] is False and options['verify'] is True
        assert 'invalid' in options['headers']['Cookie']
        params=options['params' if method=='GET' else 'data']
        nonce=params['_nonce']
        key=un64(crypto.signed_nonce(secret,nonce))
        data=crypto.rc4_crypt(key,un64(params['data'])).decode()
        check=crypto.encrypt_query_params(method=method,path=x.urlsplit(url).path,
                       params={'data':data},nonce=nonce,ssecurity=secret)
        assert check==params
        return json.loads(data),key
    def response(self,key,value,status=200):
        return SimpleNamespace(status_code=status,text=b64(crypto.rc4_crypt(key,json.dumps(value).encode())))
    def get(self,url,**kw):
        q,key=self.decode('GET',url,kw)
        assert url in (x.ROOT+x.RAW,x.ROOT+x.DAILY)
        data=[dict(sid=s,time=t,key=k,value=json.dumps(v)) for k,t,s,v in self.rows if k==q['key']]
        if url==x.ROOT+x.DAILY:data=self.daily
        result=dict(has_more=self.stall,data_list=data)
        return self.response(key,dict(code=0,result={} if self.bad else result),302 if self.http_error else 200)
    def post(self,url,**kw):
        assert url==x.ROOT+x.PUT
        self.posts+=1
        body,key=self.decode('POST',url,kw)
        assert set(body)=={'phone_id','data_list'} and len(body['data_list'])==1
        row=body['data_list'][0]
        assert row['key']=='sleep' and row['value']==self.p['raw'] and row['zone_offset']==25200
        if self.timeout:raise TimeoutError
        if not self.reject:self.rows.append(('sleep',row['time'],row['sid'],json.loads(row['value'])))
        return self.response(key,dict(code=0,result=not self.reject))

def play(p,rows,d):
    fake=Fake(p,rows)
    with patch('time.sleep'):
        assert x.run_once(x.SG(session(),fake),p,d)=='VERIFIED_RAW ACK'
        assert x.run_once(x.SG(session(),fake),p,d)=='ALREADY_PRESENT'
        assert fake.posts==1

class Tests(unittest.TestCase):
    def setUp(self):
        d=tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.d=Path(d.name)
        self.p,self.rows=plan()
        self.f=Fake(self.p,self.rows)
        self.sleep=patch('time.sleep')
        self.sleep.start()
        self.addCleanup(self.sleep.stop)
    def go(self):
        return x.run_once(x.SG(session(),self.f),self.p,self.d)
    def blocked(self):
        with self.assertRaises(c.Stop):self.go()
        self.assertEqual(self.f.posts,0)
    def test_verified(self):play(self.p,self.rows,self.d)
    def test_wrong_region_markers(self):
        self.rows.pop()
        self.blocked()
    def test_aggregate(self):
        self.f.daily=[{'time':self.p['b']}]
        self.blocked()
    def test_other_device(self):
        self.rows.append(('sleep',self.p['b'],'other',json.loads(self.p['raw'])))
        self.blocked()
    def test_existing(self):
        self.rows.append(('sleep',self.p['b'],'band',json.loads(self.p['raw'])))
        self.assertEqual(self.go(),'ALREADY_PRESENT')
        self.assertEqual(self.f.posts,0)
    def test_timeout(self):
        self.f.timeout=True
        self.assertEqual(self.go(),'NOT_VERIFIED_EMPTY UNCERTAIN')
        with self.assertRaises(c.Stop):self.go()
        self.assertEqual(self.f.posts,1)
    def test_rejected(self):
        self.f.reject=True
        self.assertEqual(self.go(),'NOT_VERIFIED_EMPTY UNCONFIRMED')
        self.assertEqual(self.f.posts,1)
    def test_bad(self):
        self.f.bad=True
        self.blocked()
    def test_partial(self):
        self.f.stall=True
        self.blocked()
    def test_redirect(self):
        self.f.http_error=True
        self.blocked()
    def test_wrong_account(self):
        with patch.object(x.qr,'login_qr',return_value=session()):
            with self.assertRaises(c.Stop):x.login('other-account')
    def test_domain(self):
        for url in ['https://account.xiaomi.com.evil.invalid/','http://account.xiaomi.com','https://user@a.mi.com']:
            with self.assertRaises(c.Stop):x.xiaomi_url(url)
    def test_mock_qr(self):
        def resp(payload,cookies={}):
            r=x.requests.Response()
            r.status_code=200
            r._content=json.dumps(payload).encode()
            r.cookies.update(cookies)
            return r
        url='https://account.xiaomi.com/mock'
        http=Mock()
        http.get.side_effect=[resp(dict(code=0,loginUrl=url,qr=url,lp=url)),
            resp(dict(code=0,userId='demo',passToken='drop',cUserId='fake',ssecurity=secret,
                      location='https://hlth.io.mi.com/mock',nonce='1')),
            resp({},dict(serviceToken='invalid'))]
        with patch.object(x.requests,'Session') as factory,patch.object(x,'show_qr') as callback:
            factory.return_value.__enter__.return_value=http
            s=x.login('demo')
            self.assertEqual(s.pass_token,'')
            self.assertEqual(s.region,'sg')
            callback.assert_called_once()
            self.assertEqual(http.get.call_count,3)
if __name__=='__main__':unittest.main()
