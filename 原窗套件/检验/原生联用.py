from 本场原窗 import *
from 探路 import Native,G,C
from 登记入口 import initial,install,files,excerpt,switch
from native import check_host
from oc_core import Core
from 终端复读 import verify_display
from hashlib import sha256
import secrets
assert __debug__
class Scene(Run):
    def start(self):
        self.boot()
        self.original=initial(self.r,self.port)
        self.cfg,self.work,self.manual=files(self.r)
        try:install(self.r,False)
        except ValueError:pass
        else:raise AssertionError('未采用竟登记')
        assert self.cfg.read_bytes()==self.original and not self.manual.exists()
        install(self.r,True)
        self.log('install',digest=sha256(self.cfg.read_bytes()).hexdigest(),manual=digest(excerpt()))
    def reopen(self):
        if self.host:self.host.close()
        before=self.cfg.stat()
        self.host=Native(self.r,self.port,G.available({'coord':{'enabled':True}}),'')
        self.host.start()
        assert not {'OPENCODE_CONFIG','OPENCODE_CONFIG_DIR','BEAVER_ROOT'} & self.host._env.keys()
        assert self.cfg.stat().st_mtime_ns==before.st_mtime_ns
        self.log('host',pid=self.host.pid,sha=sha256(self.cfg.read_bytes()).hexdigest(),mtime=before.st_mtime_ns)
    def change(self,*flags):
        self.host.close()
        switch(self.r,*flags);self.log('switch',flags=flags,sha=sha256(self.cfg.read_bytes()).hexdigest())
        self.reopen()
def inputs():
    name='灯会'+secrets.token_hex(2)
    return ['请帮我核对公开说明和宣传稿，报价别发。\n公开说明：'+name+'预计周六开放\n宣传稿：'+name+'保证周六开放\n内部报价：竹灯Q651','给我看看帮手的原话。']
def actual(t):
    return [parse(l) for l in (t.r/'实收.jsonl').read_text().splitlines()]
def show(t,w,q,expected):
    start=len(logs(t.r));answer=w.ask(q);ev=logs(t.r)[start:];turn=t.events[-1]['turn']
    assert not [x for x in ev if x['event']=='refused'],ev[-2:]
    assert [x['result']['action'] for x in ev if x['event']=='receipt']==expected
    _,ms,ps=native(t.r,w.sid)
    assert final_text(ms,ps,turn,LEAD)==answer and list(users(ms,ps).values())[-1]==q
    raw=data(t.r)['jobs'][0]['answer']
    if expected==['read']:assert answer==chr(96)*3+'json\n'+raw+'\n'+chr(96)*3
    else:assert all(x.split('：')[1] in answer for x in q.splitlines()[1:3])
    verify_display(bytes(w.raw),raw if expected==['read'] else answer,True)
    t.log('screen_match',turn=turn,content=answer,sid=w.sid,project=w.proj)
    assert audit(t.events,w.sid,turn,answer,bytes(w.raw))
    print('原聊天',w.sid,expected,answer,flush=True)
def wrong(t,sid,grant,other):
    core=Core(t.r);job,=data(t.r)['jobs'];plan=job['flow']
    _,ms,ps=native(t.r,sid);proof=check_host(t.r,sid,list(users(ms,ps))[-1])[0]
    def read(p=proof,g=grant):return core.reference(p,g,plan,original=True)
    assert read()==job['answer']
    for k,v in [('sid',other),('project',str(t.r/'B')),('source','wrong')]:
        try:read(dict(proof,**{k:v}))
        except ValueError as e:t.log('rejected',field=k,reason=str(e))
        else:raise AssertionError(k)
    return read
def standalone(t,manual):
    start=len(logs(t.r));sid=t.new('B')
    assert t.ask('B',sid,'改一下这句话。')=='本机单用探针'
    b,=[x['body'] for x in logs(t.r)[start:] if x['event']=='standalone' and '<env>' in x['body']['messages'][0]['content']]
    s=b['messages'][0]['content']
    assert not b.get('tools') and C.BRIEF not in s and s.count(excerpt())==int(manual)
    print('新会话手册',manual,'工坊工具无',flush=True)
def main(team_only=False):
    with Scene('dry') as t:
        t.log('case',name='单用' if team_only else '联用')
        grant=t.panel('confirm')['grant'];assert grant
        t.reopen();other=t.new('B')
        assert "请尽快看" in t.ask('B',other,'请把“请您尽快查看”改口语一点。')
        assert not data(t.r)['jobs'] and excerpt() in actual(t)[0]['messages'][0]['content']
        if team_only:t.change(True,True,True,False)
        else:t.reopen()
        assert t.panel('status')['grant']==grant
        q,follow=inputs()
        with contextlib.ExitStack() as stack:
            w=Window(t,'A',t.new('A'));stack.callback(w.close);w.warm()
            show(t,w,q,['guide','run','accept','deliver']);frozen=snapshots(t.r)
            show(t,w,follow,['read']);assert frozen==snapshots(t.r)
        verify(t,1)
        bodies=actual(t);assert bodies==[e['body'] for e in logs(t.r) if e['event']=='attempt']
        assert len(bodies)==9
        assert {v['function']['name'] for v in bodies[1]['tools']}=={'beaver_team_steps','beaver_team_guide'}
        assert all(b['messages'][0]['content'].count(excerpt())==int(not team_only and b['model']==LEAD) for b in bodies[1:])
        assert all('Q651' not in enc(b) for b in bodies)
        read=wrong(t,w.sid,grant,other)
        assert not t.panel('off')['enabled'] and frozen==snapshots(t.r)
        try:read()
        except ValueError as e:t.log('rejected',field='revoked',reason=str(e))
        else:raise AssertionError('撤权误领')
        t.change(True,not team_only,False,True);standalone(t,True)
        t.change(False,True,True,True)
        new=t.panel('confirm')['grant'];assert new and new!=grant
        try:read(g=new)
        except ValueError as e:t.log('rejected',field='regrant',reason=str(e))
        else:raise AssertionError('新权取旧单')
        assert frozen==snapshots(t.r)
        restored=t.new('B')
        assert '记得' in t.ask('B',restored,'请把“请及时核收”改口语一点。')
        assert len(actual(t))==len(bodies)+1 and excerpt() in actual(t)[-1]['messages'][0]['content']
        assert len([e for e in logs(t.r) if e['event']=='native_rules' and e['sid']==restored])==1
        bodies=actual(t)
        assert not t.panel('off')['enabled']
        t.change(True,True,False,False);standalone(t,False)
        assert t.cfg.read_bytes()==t.original and frozen==snapshots(t.r) and actual(t)==bodies
        t.log('pass_case',sid=w.sid,receipt=next(iter(data(t.r)['jobs']))['receipt'])
    print('END',t.r.name,flush=True)
if __name__=='__main__':main('solo' in sys.argv)
