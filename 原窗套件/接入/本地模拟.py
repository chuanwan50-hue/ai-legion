"""仅供双模拟实操。按模型名分到两个子进程，使用父子进程管道，不另开网络端口。"""
from pathlib import Path
from http.server import BaseHTTPRequestHandler
import subprocess,select,sys,uuid,threading,os
from native import parse,enc,require
from 场次 import LEAD,WORK

class Pair:
    def __init__(self,root):
        self.root=root
        self.processes={}
        self.lock=threading.Lock()
    def record(self,**item):
        with (self.root/'roles.jsonl').open('a') as f:print(enc(item),file=f)
    def call(self,b):
        role={LEAD:'lead',WORK:'worker'}[b['model']]
        with self.lock:
            if role not in self.processes:
                with (self.root/(role+'.err')).open('xb') as err:
                    p=subprocess.Popen([sys.executable,'-IB',str(Path(__file__).with_name('模拟角色.py')),role],
                        cwd=self.root,env=dict(PATH='/usr/bin:/bin',LANG='en_US.UTF-8',HOME=str(self.root/'runtime'),TMPDIR=str(self.root/'tmp')),
                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=err,text=True,encoding='utf-8')
                self.processes[role]=p
                self.record(event='start',role=role,pid=p.pid,parent=os.getpid())
            p=self.processes[role];rid=uuid.uuid4().hex
            print(enc(dict(id=rid,body=b)),file=p.stdin,flush=True)
            require(select.select([p.stdout],[],[],8)[0],'本机模拟超时')
            answer=parse(p.stdout.readline())
            require(answer['id']==rid and set(answer)=={'id','msg'},'模拟回件不符')
            return rid,answer['msg']
    def close(self):
        with self.lock:
            processes,self.processes=self.processes,{}
        for role,p in processes.items():
            p.stdin.close()
            try:p.wait(timeout=3)
            except subprocess.TimeoutExpired:p.kill();p.wait()
            p.stdout.close()
            self.record(event='exit',role=role,pid=p.pid,rc=p.returncode)

class Rehearsal(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        require(self.path=='/v1/chat/completions' and self.client_address[0]=='127.0.0.1','仅限本机')
        b=parse(self.rfile.read(int(self.headers['Content-Length'])))
        with (self.server.root/'实收.jsonl').open('a') as f:print(enc(b),file=f)
        rid,msg=self.server.pair.call(b)
        v=enc(dict(id=rid,model=b['model'],choices=[dict(index=0,message=msg,finish_reason='tool_calls' if msg.get('tool_calls') else 'stop')])).encode()
        self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(v)));self.end_headers();self.wfile.write(v)
