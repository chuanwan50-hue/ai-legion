from 本场原窗 import *
from oc_host import Host,PY_BIN,HERE
from 启动 import G,C
from service import WIRE,sse
import hashlib
def source():
    x=parse((ROOT/'接入/联动.json').read_text())
    return '\n'.join(x['groups'][k]['excerpt'] for k in ('lead','assign','retry','accept'))
class Native(Host):
    def _prepare_files(self):return self.r/'user/.config/opencode/opencode.json'
    def _build_sandbox(self,*args):
        p,e=super()._build_sandbox(*args)
        for k in ('OPENCODE_CONFIG','OPENCODE_CONFIG_DIR','BEAVER_ROOT'):e.pop(k)
        return p,e
class Capture(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        b=parse(self.rfile.read(int(self.headers['Content-Length'])))
        self.server.received.append(b)
        out=sse(dict(role='assistant',content='本机探路'),uuid.uuid4().hex).encode()
        self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Content-Length',str(len(out)));self.end_headers();self.wfile.write(out)
def minimal():
    t=Trial('probe');r=t.r;print(r,flush=True)
    with ThreadingHTTPServer(('127.0.0.1',0),Capture) as srv:
        srv.received=[];threading.Thread(target=srv.serve_forever,daemon=True).start()
        port=srv.server_port;t.log('local',port=port)
        try:
            tools=G.available({'coord':{'enabled':True}})
            config=Host(r,port,tools,C.BRIEF)._prepare_files()
            real=Native(r,port,tools,'');p=real._prepare_files();p.parent.chmod(0o700)
            manual=p.parent/'manual.md';manual.write_text(source())
            cfg=parse(config.read_text());cfg['instructions'].append(str(manual));p.write_text(enc(cfg))
            with real:
                sid=real.new(str(r/'A'));real.ask(str(r/'A'),sid,'核对这两段公开材料。')
            (r/'请求.json').write_text(enc(srv.received))
            b=next(b for b in srv.received if b.get('tools'));s=b['messages'][0]['content'];print(s[-850:]);print([x['function']['name'] for x in b['tools']])
            assert s.count(source())==1 and s.count(C.BRIEF)==1 and b['tools']==WIRE
            assert all(source() not in m['content'] for m in b['messages'][1:])
            print('PASS',sid)
        finally:srv.shutdown()
if __name__=='__main__':minimal()
