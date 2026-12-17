from 五步 import Window,Trial,data,logs,enc,contextlib,sys,Path,os,time,subprocess,select
from 启动 import policy,ROOT,PY,stop
from 场次 import LEAD,WORK,ORDER,TURNS,URL
from native import digest,parse,require,native,users
import socket,threading,uuid,json
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
class Rehearsal(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        from lead import respond
        import fixture_worker
        b=parse(self.rfile.read(int(self.headers['Content-Length'])))
        with (self.server.root/'实收.jsonl').open('a') as f: print(enc(b),file=f)
        if b['model']==LEAD:
            card=parse(b['messages'][1]['content']);card['receipts']=[parse(m['content']) for m in b['messages'] if m['role']=='tool'];rule=b['messages'][0]['content'].splitlines()[-1]
            from adopted import SOLO,TEAM
            assert rule in ['已采用的任务分配规则：'+x for x in (TEAM,SOLO)]
            if rule.endswith(SOLO):
                assert not card['receipts']
                one,two=[r['text'].split('：')[1] for r in card['rows']]
                msg=dict(role='assistant',content=f'建议改成“{one}”。\n“{two}”把预计写成了保证。')
            else:msg=respond(dict(card,enabled=True))
        else:
            assert b['model']==WORK
            msg=dict(role='assistant',content=fixture_worker.respond(b['messages'][0]['content']))
        v=enc(dict(id=uuid.uuid4().hex,model=b['model'],choices=[dict(index=0,message=msg,finish_reason='tool_calls' if msg.get('tool_calls') else 'stop')])).encode()
        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(v)));self.end_headers();self.wfile.write(v)

class Run(Trial):
    def boot(self):
        r=self.r;live=self.mode=='live'
        self.deadline=time.monotonic()+900
        require(not live,'此副本仅离线')
        self.fake=ThreadingHTTPServer(('127.0.0.1',0),Rehearsal)
        self.fake.root=r
        threading.Thread(target=self.fake.serve_forever,daemon=True).start()
        port=self.fake.server_port;url=f'http://127.0.0.1:{port}/v1/chat/completions'
        self.route=dict(url=url,model=WORK)
        self.log('scope',live=live,lead=LEAD,destination=self.route,limit=10,duration=900)
        sb=policy(r,f'(allow network-inbound network-bind (local ip "localhost:*"))(allow network-outbound (remote ip "localhost:{port}"))',[ROOT/'接入',ROOT/'源码/core',ROOT/'宿主',PY.parents[1]])
        if getattr(self,'direct',False):
            sb+=f'(deny file-read* (literal "{r}/lifecycle.json") (regex #"\\.tty$"))'
        (r/'service.sb').write_text(sb)
        with (r/'service.err').open('wb') as err:
            self.srv=subprocess.Popen(['/usr/bin/sandbox-exec','-p',sb,str(PY),'-IB',str(ROOT/'接入/本场.py'),str(r)],env=self.env,stdin=-1,stdout=-1,stderr=err,cwd=r,text=True,start_new_session=True)
        self.srv.stdin.write(self.key+'\n'+enc(dict(live=live,url=url,end=self.deadline,direct=getattr(self,'direct',False)))+'\n');self.srv.stdin.flush()
        require(select.select([self.srv.stdout],[],[],15)[0],'未能启动');s=self.srv.stdout.readline().strip();require(s.isdigit(),(r/'service.err').read_text()[-600:]);self.port=int(s)
        self.log('service',pid=self.srv.pid,port=self.port);(r/'port').write_text(s)
    def close(self):
        try:super().close()
        finally:
            if hasattr(self,'fake'):self.fake.shutdown();self.fake.server_close()

def verify(t,count):
    ev=logs(t.r);d=data(t.r);jobs=d['jobs']
    assert not d['tickets'] and len(jobs)==count and d['globalLink']['destination']==t.route
    sent=[x for x in ev if x['event']=='attempt'];replies=[x for x in ev if x['event']=='return']
    assert not any(x['event'] in ('refused','wire_stop') for x in ev)
    assert len(sent)==len(replies)==len({z['reply']['id'] for z in replies})<=9
    for i,(q,z) in enumerate(zip(sent,replies),1):
        assert q['seq']==z['seq']==i and q['sha']==z['bodySha']==digest(enc(q['body']))
        assert q['model']==z['reply']['model'] and q['route']==t.route['url'] and q['model']==(LEAD if q['role']=='lead' else WORK)
        assert all(x not in enc(q) for x in ('竹灯','Q651','石桥','M719','内部报价：','/Users/'))
    ws=[x for x in sent if x['role']=='worker'];assert len(ws)==count
    for j in jobs:
        f=d['flows'][j['flow']];a,=f['attempts']
        assert j['destination']==a['destination']==t.route and j['model']==WORK and j['leadModel']==LEAD
        assert f['accepted']['single']['job']==j['id'] and f['delivered'] and j['receipt']==digest(j['answer'])
        req,=[x for x in ws if x['body']['messages']==[dict(role='user',content=a['body'])]]
        resp=replies[req['seq']-1]['reply'];assert resp['message']['content']==j['answer']
        assert req['key'][1]==Path(f['nativeProject']).name and not j['served']
        assert not j.get('receiptId') or j['receiptId']==resp['id']
    print('核对',len(sent)-count,'主导',count,'执行',len(jobs),'已交付',flush=True)

def snapshots(r):
    d=data(r)
    return {j['id']:enc([j,d['flows'][j['flow']]['accepted'],d['flows'][j['flow']]['delivered']]) for j in d['jobs']}

from 停点 import Gate
from visible import final_text
class Controlled(Run):
    def boot(self):
        self.gate=Gate(ROOT/'记录' if self.mode=='live' else self.r,self.mode,self.r)
        if self.mode=='live':self.gate.wait('就绪')
        super().boot()
        self.gate.end=self.deadline
    def log(self,event,**kw):
        super().log(event,**kw)
        with (self.r/'留档.jsonl').open('a') as f:print(enc(self.events[-1]),file=f,flush=True);os.fsync(f.fileno())

from adopted import TEAM,SOLO
from 终端正文 import verify_display
from trace_check import audit
import copy,http.client

def adopt(t):
    with contextlib.closing(http.client.HTTPConnection('127.0.0.1',t.port,timeout=5)) as conn:
        conn.request('POST','/panel/adopt',enc(dict(id='assign',text=SOLO)).encode(),headers={'X-Panel-Key':t.key})
        z=conn.getresponse();content=parse(z.read());require(z.status==200,str(content.get('error')))
        return content

