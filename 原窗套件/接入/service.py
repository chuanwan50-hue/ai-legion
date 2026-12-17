"""隔离试用版，只监听本机，面板、原生工具与工坊使用同一核心。"""
from pathlib import Path
import sys,os,base64,copy,json,threading,time,uuid,re,traceback,secrets,datetime
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE),str(HERE.parent/'源码/core')]
from entry import loaded
from 样本 import native_tools
from native import MODEL,parse,enc,digest,require,check_host,permitted_task
import lead, coordination as C,global_link as G
from oc_core import Core
from offline_wire import complete
TOOLS=G.available({'coord':{'enabled':True}})
WIRE=[dict(type='function',function=dict(name='beaver_'+t['name'],description=t['description'],parameters=t['inputSchema'])) for t in TOOLS]
SYSTEM=parse((HERE/'系统模板.json').read_text())

def sse(msg,rid):
    msg=copy.deepcopy(msg);tools=msg.get('tool_calls')
    if tools:tools[0]['index']=0
    chunks=[]
    for delta,reason in [(msg,None),({},'tool_calls' if tools else 'stop')]:
        z=dict(id=rid,model='deepseek-v4.1-flash',object='chat.completion.chunk',created=int(time.time()),choices=[dict(index=0,delta=delta,finish_reason=reason)])
        chunks.append('data: '+enc(z)+'\n\n')
    return ''.join(chunks)+'data: [DONE]\n\n'

def short_result(action,result):
    step,=[s for s in result['steps'] if s['step']=='single']
    delivered=result.get('delivered'); rows=delivered['rows']['single'] if delivered else step.get('rows',[])
    return dict(action=action,phase=step['phase'],rows=rows,receipt=step.get('receipt',''),delivered=bool(delivered),format=result['format'])

class Service:
    def __init__(self,r,mode,route,projects):
        self.hold=()
        self.r=r;self.mode=mode;self.lock=threading.RLock();self.writer=threading.Lock();self.route=route;self.core=Core(r,self)
        self.pending={};self.nonces={};self.requests=set();self.turns={};self.blocked=set();self.revoked=False
        self.external={'taken':'sent','declined':'declined','unknown':'pending','only_old':'declined'}.get(mode)
        self.barrier=threading.Barrier(2) if mode=='overlap' else None;self.held=threading.Event();self.resume=threading.Event();self.present=set();self.chats={}
        require(isinstance(projects,dict) and set(projects)<={'A','B'} and all(type(v) is bool for v in projects.values()),'项目授权无效')
        self.projects={str(r/k):v for k,v in projects.items()}
        import legion as L
        with L.use_home(self.core.legion_home),L.store() as d:
            policy=d.get('projectPolicy',{})
            self.projects={name:policy.get(L.digest(name),{}).get('send') is True for name in self.projects}
        self.log('start',pid=os.getpid(),mode=mode,projects=projects)
    def log(self,event,**kw):
        with self.writer,(self.r/'events.jsonl').open('a') as f:print(enc(dict(at=time.time_ns(),event=event,**kw)),file=f,flush=True)
    def __call__(self,rows):
        raise ValueError('仅允许经本场选定的本机接口发送')
    def check_release(self,plan,attempt,ticket):
        require(not self.hold,"工坊已暂停")
        self.check_settings()
        require(self.route==ticket['destination'],'连接或请求型号已变，未发送')
        stamp=ticket['readStamp'];cid=plan['runCalls'][stamp]
        require(attempt['call']==digest(json.dumps([stamp,cid])),'原生执行调用变化')
        proof,rows,*_=check_host(self.r,plan['nativeSid'],attempt['turn'],cid)
        active=self.turns.get((proof['sid'],proof['turn']),{}).get('active')
        if active:
            require(active['host']==proof and active['action']=='send' and
                    active['run']==(cid,plan['id']),'单次授权与派单不符')
        else:
            require(proof['name']=='team_steps' and proof['args']['action']=='run'
                    and proof['args']['plan']==plan['id'],'执行参数不符')
        require(proof['project']==plan['nativeProject']
                and self.projects.get(proof['project']) is True and proof['source']==plan['nativeSource'],
                '当前项目、会话或执行调用未获准')
        category=plan['steps'][ticket['step']]['category']
        require(permitted_task(proof)==category,'本轮未允许交接')
        shared={v['id']:v['text'] for v in rows if v['share']}
        require(shared==plan['rows'] and set(attempt['ids'])<=shared.keys(),'可交接片段已变')
        expected=C.task_text.prompt(category,plan['criteria'].get(ticket['step'],'topic'),attempt['retry'],
                                    [dict(id=i,text=shared[i]) for i in attempt['ids']])
        require(ticket['prompt']==expected,'交接材料与获准片段不符')
    def send_text(self,msg,dest,before_send):
        rows=parse(msg.splitlines()[-1])
        before_send()
        self.log('transport',digest=digest(msg),**dest)
        response=complete(dest['url'],dest['model'],msg)
        self.log('received',rows=rows,via='matched-response',digest=digest(msg),echo=response['model'],**dest)
        if self.mode=='late':
            self.held.set();require(self.resume.wait(15),'等待撤权超时')
        self.log('worker_return',rows=parse(response['answer']),raw=digest(response['answer']))
        return response
    def panel(self,op,body):
        with self.lock:
            if op=='confirm':
                require(not self.core.status()['enabled'],'当前已启用')
                require(body.get('parts')==body.get('parallel')==body.get('calls')==1 and not body.get('repair') and not body.get('extend'),'隔离试用仅限单份单次')
                self.core.confirm(body);self.revoked=False
            elif op=='off':
                self.revoked=True;self.pending.clear();self.nonces.clear();self.core.off()
            else:require(op=='status','面板动作无效')
            value=self.core.status()
            if op!='status':self.log('panel_'+op,status=value)
            if op=='off':self.resume.set()
            return value
    def close(self):
        try:status=self.panel('off',{}) if not self.revoked else self.core.status()
        finally:self.resume.set()
        self.log('closed',status=status,unused=len(self.nonces),unbound=len(self.pending))
    def validate_meta(self,m,x):
        self.check_settings()
        sid,turn,request=m['sid'],m['turn'],m['req'];title=m['agent']=='title'
        require(m['agent'] in ('build','title') and m['model']==MODEL and x.get('model')=='deepseek-v4.1-flash' and x.get('stream') is True,'附加请求或型号不符')
        require(request not in self.requests and uuid.UUID(request).version==4,'重复请求')
        self.requests.add(request);proof,rows,us,ms,ps=check_host(self.r,sid,turn)
        sysmsg,=m['system'];messages=x['messages']
        require(messages[0]==dict(role='system',content=sysmsg),'系统身份不符')
        if title:
            require(sysmsg==SYSTEM['title'] and not x.get('tools') and len(us)==1 and sid not in self.present,'标题请求异常')
            self.present.add(sid);self.log('local_title',sid=sid,turn=turn,req=request);return None
        prefix=SYSTEM['build'];require(sysmsg.startswith(prefix),'系统说明变化')
        tail,manual=loaded(self.r,sysmsg[len(prefix):])
        path=proof['project'];pattern=r'<env>\n  Working directory: '+re.escape(path)+r'\n  Workspace root folder: (?:/|'+re.escape(path)+r')\n  Is directory a git repo: (?:yes|no)\n  Platform: darwin\n  Today\'s date: [A-Za-z]{3} [A-Za-z]{3} [0-9]{2} [0-9]{4}\n</env>'
        if not re.fullmatch(pattern,tail):
            self.log('system_shape',tail=tail[:780]);raise ValueError('非核准的宿主环境段')
        personal=parse((self.r/'user/.config/opencode/opencode.json').read_bytes()).get('mcp',{}).get('shelf',{}).get('enabled') is True
        native_tools(x.get('tools',[]),[] if self.hold else WIRE,personal)
        require(set(x)<=set(('model','messages','max_tokens','stream','stream_options','tools','tool_choice')) and (x.get('tool_choice')=='auto' or (self.hold and not x.get('tools') and 'tool_choice' not in x)),'未核准字段')
        require([z['content'] for z in messages if z['role']=='user']==list(us.values()),'消息与原生材料不符')
        require(all(z['role'] in ('user','assistant','tool') for z in messages[1:]),'附加系统说明')
        tail=messages[max(i for i,z in enumerate(messages) if z['role']=='user')+1:]
        key=(sid,turn);status=self.core.status();grant=status['grant'] if status['enabled'] else ''
        require(key not in self.blocked,'本轮已停')
        current=self.turns.setdefault(key,dict(grant=grant,history=[],receipts=[],ended=False))
        if current.get('offers'):
            from 单次 import verify_tail
            require(current['grant']==grant and not current['ended'] and current['instance']==(m['hostPid'],m['instance']) and current['manual']==manual,'原会话或授权失效')
            verify_tail(current,tail,ms,ps,turn)
            return proof,rows,current,status
        require(current['grant']==grant and not current['ended'] and len(tail)==len(current['history'])*2 and len(tail)<=12,'过期、重复或越界请求')
        for (msg,result),a,b in zip(current['history'],tail[::2],tail[1::2]):
            call,=msg['tool_calls'];raw,=a['tool_calls']
            require(a['role']=='assistant' and not a.get('content') and raw['id']==call['id'] and raw['function']['name']==call['function']['name'] and parse(raw['function']['arguments'])==parse(call['function']['arguments']),'调用历史变化')
            require(b==dict(role='tool',tool_call_id=call['id'],content=result if call['function']['name']=='shelf_lookup' else enc(result)),'历史回执变化')
            part,=[v for i,v in ps if v.get('callID')==call['id'] and ms[i].get('parentID')==turn]
            require(part['tool']==call['function']['name'] and part['state']['status']=='completed' and part['state']['output']==b['content'] and part['state']['input']==parse(raw['function']['arguments']),'原生回执变化')
        require(not any(p['key']==key for p in self.pending.values()),'上一调用未结')
        require(current.setdefault('manual',manual)==manual,'回合中手册已变化')
        self.log('native_rules',sid=sid,turn=turn,req=request,sha=digest(manual),tools=[t['function']['name'] for t in x.get('tools',[])])
        return proof,rows,current,status
    def model(self,m,x):
        with self.lock:
            data=self.validate_meta(m,x);rid='chatcmpl-'+uuid.uuid4().hex
            if data is None:return sse(dict(role='assistant',content='本机对话'),rid)
            proof,rows,current,status=data;key=(proof['sid'],proof['turn']);text=proof['text'].splitlines()[0]
            if self.revoked and not status['enabled'] and lead.intent(text) in ('sort','review','summary','read'):raise ValueError('工坊已停用')
            if not status['enabled'] and not self.revoked and lead.intent(text) in ('sort','review','summary','read'):
                if any(j['sid']==key[0] and j['phase']=='待核查' for j in status['jobs']):
                    current['ended']=True
                    return sse(dict(role='assistant',content='原单已经尝试交出，结果待核查，没有重新发送。'),rid)
            require(not re.search(r'/(Users|private|home)/|本机保留[:：]|私密[:：]',text),'说明包含本机内容')
            all_private=bool(proof['source'] and not rows and (proof['turn']==proof['source'] or lead.intent(text)!='solo'))
            # A local decision here improves the reply. The release check is authoritative.
            work=lead.intent(text) in ('sort','review')
            local=bool(work and (not permitted_task(proof) or self.projects.get(proof['project']) is not True))
            if proof['source']!=proof['turn'] and lead.intent(text)=='solo' and not re.search('整理|归类|分组|分类',text):rows=[]
            if proof['source'] and not status['enabled'] and rows:rows=[]
            card=dict(prompt=text,local=local,all_private=all_private,rows=[dict(id=v['id'],text=v['text']) for v in rows],enabled=status['enabled'],receipts=current['receipts'])
            self.log('outbound',req=m['req'],sid=key[0],turn=key[1],source=proof['source'],project=Path(proof['project']).name,model=MODEL,grant=current['grant'],tools=[t['name'] for t in TOOLS],brief=digest(C.BRIEF),card=card)
            msg=lead.respond(copy.deepcopy(card));self.log('response',req=m['req'],response=rid,msg=msg)
            if msg.get('tool_calls'):
                call,=msg['tool_calls'];cid=call['id'];fn=call['function'];args=parse(fn['arguments']);name=fn['name'].removeprefix('beaver_')
                require(status['enabled'] and proof['source'] and rows and name in ('team_guide','team_steps') and cid not in self.pending,'未获准调用')
                self.pending[cid]=dict(key=key,proof=proof,rows=rows,grant=current['grant'],cid=cid,name=name,args=args,msg=msg,rid=rid,req=m['req'])
            else:current['ended']=True
            return sse(msg,rid)
    def check_settings(self):pass  # 隔离启动器绑定实时文件检查
    def live(self,p):
        require(not self.hold,"工坊已暂停")
        self.check_settings()
        status=self.core.status();require(status['enabled'] and not self.revoked and status['grant']==p['grant'],'本次授权已变化')
    def stub(self,x):
        require(not self.hold,"工坊已暂停")
        # MCP 不含原生调用号。此凭条只封存实参，插件取得真实调用号后才能绑定并执行。
        if self.barrier and x.get('name')=='team_guide':self.barrier.wait(timeout=8)
        with self.lock:
            status=self.core.status();require(status['enabled'] and not self.revoked,'授权已停止')
            require(set(x)=={'name','args'} and any(x==dict(name=p['name'],args=p['args']) and p['grant']==status['grant'] for p in self.pending.values()),'无对应调用')
            require(len(self.nonces)<len(self.pending),'重复取凭条')
            nonce='stub-'+uuid.uuid4().hex;self.nonces[nonce]=(copy.deepcopy(x),status['grant'],frozenset(self.pending))
            self.log('issued',nonce=digest(nonce),name=x['name']);return nonce
    def tool(self,x):
        require(not self.hold,"工坊已暂停")
        with self.lock:
            stamp=self.nonces.pop(x.get('nonce'),None);cid=x['cid']
            require(stamp and cid in stamp[2] and cid in self.pending and stamp[0]==dict(name=x['name'],args=x['args']) and stamp[1]==self.pending[cid]['grant'],'凭条失效或串单')
            p=self.pending.pop(cid);self.live(p);sid,turn=p['key'];proof,rows,*_=check_host(self.r,sid,turn,cid)
            expected=dict(p['proof'],cid=cid,name=p['name'],args=p['args']);require(expected==proof and p['rows']==rows,'工单来源或参数变化')
            require(x==dict({k:v for k,v in proof.items() if k!='project'},nonce=x['nonce']),'实际执行参数不符')
            e={k:v for k,v in proof.items() if k not in ('original','text')};e['grant']=p['grant'];args=e['args'];action='guide' if e['name']=='team_guide' else args['action']
            self.log('stub',cid=cid,nonce=digest(x['nonce']),rid=p['rid'])
            self.log('invoke',req=p['req'],rid=p['rid'],event_data=e,nonce=digest(x['nonce']))
        if 'offer' in p:
            from 单次 import execute
            return execute(self,p,proof)
        return self.execute_step(e,proof,p,rows)
    def execute_step(self,e,proof,p,rows):
        sid,turn=p['key'];cid=e['cid'];args=e['args']
        action='guide' if e['name']=='team_guide' else args['action']
        if action=='run':
            require(self.projects.get(proof['project']) is True and permitted_task(proof),'未获本轮交接许可')
        if action=='guide':
            result=self.core.guide(e,rows,self.external,category='review' if any(v.startswith('公开说明：') for v in proof['original'].splitlines()[1:]) else 'sort');existing=any(j['plan']==result['plan'] for j in self.core.status()['jobs'])
            ret=dict(action='guide',plan=result['plan'],rev=str(result['rev']),canSend=result['canSend'],existing=existing)
        else:
            require(action in ('read','run','accept','deliver','summary'),'未准许的工具动作')
            result=self.core.steps(e);ret=short_result(action,result)
            if action=='read' and ret['delivered'] and self.mode in ('dry','live'):
                field='evidence' if re.search('(?:核稿|校对|核对|主导).{0,3}(?:依据|证据)',proof['text']) else 'original'
                ret=dict(action='read',delivered=True,receipt=ret['receipt'])
                ret[field]=self.core.reference(proof,p['grant'],args['plan'],**{field:True})
        with self.lock:
            self.live(p);require(check_host(self.r,sid,turn,proof['cid'])[0]==proof,'执行后归属变化')
            current=self.turns[p['key']];current['history'].append((p['msg'],ret));current['receipts'].append(ret)
            self.log('receipt',cid=cid,result=ret);return enc(ret)
    def deny(self,m,reason):
        if hasattr(self,'channel'):self.channel.stopped=True
        with self.lock:
            if m.get('sid') and m.get('turn'):
                key=(m['sid'],m['turn']);self.blocked.add(key)
                for cid,p in list(self.pending.items()):
                    if p['key']==key:self.pending.pop(cid)
                self.nonces={n:c for n,c in self.nonces.items() if c[2].intersection(self.pending)}
            self.log('refused',turn=m.get('turn'),reason=reason)

class HTTP(BaseHTTPRequestHandler):
    timeout=15
    def log_message(self,*a):pass
    def send(self,s,typ='application/json',code=200):
        b=s.encode();self.send_response(code);self.send_header('Content-Type',typ+'; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
    def do_GET(self):self.do_POST()
    def do_POST(self):
        svc=self.server.svc;m={};x={};path=self.path
        try:
            require(self.client_address[0]=='127.0.0.1','仅允许本机')
            size=int(self.headers.get('Content-Length','0'));require(0<=size<=750000 and not self.headers.get('Transfer-Encoding'),'请求范围不符')
            if size:x=parse(self.rfile.read(size))
            if path.startswith('/panel/'):
                require(secrets.compare_digest(self.headers.get('X-Panel-Key',''),self.server.panelkey),'未获面板许可')
                op=path[7:];require(self.command==('GET' if op=='status' else 'POST'),'不支持此操作')
                return self.send(enc(svc.panel(op,x)))
            require(self.command=='POST','附加请求')
            if path=='/v1/chat/completions':
                if not self.headers.get('x-flow-meta'):
                    # 仅作关闭工坊后的本机原生请求观察点。无工具、无转发、无工单。
                    require('plugin' not in parse((svc.r/'user/.config/opencode/opencode.json').read_bytes()) and not x.get('tools'),'入口身份缺失')
                    svc.log('standalone',body=x)
                    return self.send(sse(dict(role='assistant',content='本机单用探针'),uuid.uuid4().hex),'text/event-stream')
                m=parse(base64.b64decode(self.headers['x-flow-meta'],validate=True))
                if (svc.r/'自造来源.sha256').exists():
                    require(self.headers.get('x-shelf-note')=='plum-204','个人插件缺失')
                    svc.log('personal_header',sid=m['sid'],req=m['req'],mark='plum-204')
                return self.send(svc.model(m,x),'text/event-stream')
            if path=='/permission':
                from 单次 import decision
                return self.send(decision(svc,x),'text/plain')
            if path=='/stub':return self.send(svc.stub(x),'text/plain')
            if path=='/native':return self.send(svc.tool(x),'text/plain')
            if path=='/fault':raise ValueError('插件拒绝：'+str(x.get('reason'))[:140])
            raise ValueError('未批准的请求')
        except Exception as exc:
            if not isinstance(exc,ValueError):traceback.print_exc()
            svc.deny(m or x,str(exc)[:240]);reason='本轮未交付，工坊已停止本次交接。'
            if getattr(svc,'ask',()):
                reason={'本项目未明确允许隔离交接。':'这个项目未允许发送材料。本次没有派单或查件。',
                        '单次执行已用，禁止重发':'这次执行机会已用，未重复派单。请回原聊天查看已交付的答复。',
                        '原会话或授权失效':'确认期间会话或授权已变化，本次操作已停止。'}.get(str(exc),reason)
            if str(exc)=='有未结工单，须先核实':reason='上次工单的结果还没核实，已保留原单，这次没有重发。'
            if m.get('sid') and str(exc) in ('面板未启用','旧单授权不符','中间回合未核实','原聊天没有唯一已交付工单'):
                with (svc.r/'events.jsonl').open() as f:
                    paused=any(z.get('event')=='hold_notice' and z.get('sid')==m['sid'] for z in map(parse,f))
                if paused or getattr(svc,'ask',()):
                    reason={'面板未启用':'工坊授权仍处于关闭状态。恢复设置不会重新授权，本次没有查件或派单。',
                            '旧单授权不符':'新授权不能领取之前的工单。请查看原聊天里已交付的答复，本次没有重发。',
                            '原聊天没有唯一已交付工单':'当前许可下没有可确认的原单。请查看原聊天里的交付记录，本次没有重发。'
                            }.get(str(exc),'无法核实中间回合，已暂停查件。请查看原聊天里的交付记录，本次没有重发。')
            if path=='/v1/chat/completions':return self.send(sse(dict(role='assistant',content=reason),'local-'+uuid.uuid4().hex),'text/event-stream')
            if path.startswith('/panel/'):return self.send(enc(dict(error=str(exc)[:120])),code=400)
            return self.send(reason,'text/plain',400)

if __name__=='__main__':
    r=Path(sys.argv[1]).resolve(); mode=sys.argv[2]
    with ThreadingHTTPServer(('127.0.0.1',0),HTTP) as srv:
        srv.panelkey=sys.stdin.readline().strip();require(len(srv.panelkey)>=32,'缺少本场面板标识')
        srv.svc=Service(r,mode,**parse(sys.stdin.readline()));print(srv.server_port,flush=True)
        def shut():
            sys.stdin.readline();srv.shutdown()
        threading.Thread(target=shut,daemon=True).start()
        try:srv.serve_forever(.05)
        finally:srv.svc.close()
