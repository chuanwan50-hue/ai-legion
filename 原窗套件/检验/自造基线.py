"""只在本轮新建的场次内生成样本。原生终端、stdio、插件均走真实宿主。"""
from 恢复场 import *
from service import sse
from oc_host import PY_BIN,_free_port
from http.server import ThreadingHTTPServer,BaseHTTPRequestHandler
QUESTION='请查一下我的本地书架。'
PLUGIN="""import { appendFileSync } from 'node:fs'
import { dirname } from 'node:path'
export const Personal = async () => ({
 'chat.headers':async (i,o)=>{
    o.headers['x-shelf-note']='plum-204'
    appendFileSync(dirname(process.env.HOME)+'/personal.jsonl',JSON.stringify({pid:process.pid,sid:i.sessionID,agent:i.agent})+'\\n')
 }
})
"""
def rows(p):return [parse(s) for s in p.read_text().splitlines()] if p.exists() else []
def seed(t):
    r=t.r;t.port=_free_port();t.mp=_free_port()
    while t.mp==t.port:t.mp=_free_port()
    for p in (t.port,t.mp):t.log('local',port=p)
    t.deadline=time.monotonic()+220
    raw=initial(r,t.port);t.cfg,_,_=files(r)
    home=t.cfg.parent
    rule=home/'自用说明.md';rule.write_text('查询书架时，回答开头用「青梅」。')
    plug=home/'plum.mjs';plug.write_text(PLUGIN)
    tool=home/'shelf.py';tool.write_bytes((ROOT/'检验/shelf.py').read_bytes())
    obj=parse(raw);obj.update(instructions=[str(rule)],plugin=[plug.as_uri()],mcp={'shelf':{'type':'local','command':[str(PY_BIN),'-IB',str(tool),str(r/'shelf.jsonl')],'enabled':True}})
    obj['permission'].update(shelf_lookup='allow',bash='deny')
    t.original=(json.dumps(obj,ensure_ascii=False,indent=2)+'\n').encode()
    t.cfg.write_bytes(t.original);(r/'events.jsonl').touch()
    (r/"自造来源.sha256").write_text(digest(enc(obj)))
    t.seeds={p:p.read_bytes() for p in [rule,plug,tool]}
    t.log('sample',files={p.name:sha256(v).hexdigest() for p,v in t.seeds.items()})
def shelf_msg(body):
    m=body['messages'];sysmsg=m[0]['content']
    if not body.get('tools'):return dict(role='assistant',content='书架')
    if m[-1]['role']=='user':
        assert m[-1]['content']==QUESTION
        return dict(role='assistant',tool_calls=[dict(type='function',id='call_'+uuid.uuid4().hex,function=dict(name='shelf_lookup',arguments='{}'))])
    assert m[-1]['role']=='tool' and m[-1]['content']=='SHELF_OK_732',m[-1]
    label=sysmsg.split('回答开头用「')[1].split('」')[0]
    return dict(role='assistant',content=label+' '+m[-1]['content'])
class Existing(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        assert self.path=='/v1/chat/completions' and self.client_address[0]=='127.0.0.1'
        b=parse(self.rfile.read(int(self.headers['Content-Length'])))
        with (self.server.root/'direct.jsonl').open('a') as f:print(enc(dict(mark=self.headers.get('x-shelf-note'),later=self.headers.get('x-later'),body=b)),file=f)
        out=sse(shelf_msg(b),uuid.uuid4().hex).encode()
        self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Content-Length',str(len(out)));self.end_headers();self.wfile.write(out)
def personal(t,w,label):
    r=t.r
    assert w.first(QUESTION,[])==label+' SHELF_OK_732'
    _,ms,ps=native(r,w.sid)
    part,=[p for k,p in ps if p['type']=='tool']
    assert part['tool']=='shelf_lookup' and part['state']['status']=='completed' and part['state']['output']=='SHELF_OK_732'
    assert any(e['pid']==w.pid and e['sid']==w.sid and e['agent']=='build' for e in rows(r/'personal.jsonl'))
    t.log('shelf',sid=w.sid,pid=w.pid,label=label)
def alone(t,label='青梅',manual=False):
    r=t.r;start=len(rows(r/'direct.jsonl'));n=len(rows(r/'shelf.jsonl'))
    before=t.cfg.read_bytes()
    with ThreadingHTTPServer(('127.0.0.1',t.port),Existing) as srv:
        srv.root=r;threading.Thread(target=srv.serve_forever,daemon=True).start()
        try:
            with contextlib.closing(Direct(t,'B')) as w:
                w.warm();personal(t,w,label)
        finally:srv.shutdown()
    xs=rows(r/'direct.jsonl')[start:];assert xs and all(e['mark']=='plum-204' for e in xs)
    bs=[e['body'] for e in xs if e['body'].get('tools')];assert len(bs)==2
    for b in bs:
        system=b['messages'][0]['content'];assert C.BRIEF not in system and system.count(excerpt())==int(manual)
        assert [a['function']['name'] for a in b['tools']]==['shelf_lookup']
    assert len([e for e in rows(r/'shelf.jsonl')[n:] if e['event']=='call'])==1
    assert t.cfg.read_bytes()==before
    print('原生单用通过',label,'手册',manual,bs[0]['tools'],flush=True)
    t.log('alone',manual=manual,label=label)
if __name__=='__main__':
    t=Cold('base');print(t.r,flush=True)
    try:
        seed(t);alone(t);assert not t.startups()
        assert all(p.read_bytes()==v for p,v in t.seeds.items())
        t.log('pass_case')
    finally:t.close()
