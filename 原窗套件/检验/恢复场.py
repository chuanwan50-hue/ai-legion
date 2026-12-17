from 原生联用 import *
from oc_host import OLD_OC_BIN,_free_port
from 五步 import pty,fcntl,termios,struct
import sqlite3
class Direct(Window):
    def __init__(self,t,project,resume=None):
        self.t=t;self.proj=project;self.sid=resume
        h=Native(t.r,t.port,G.available({'coord':{'enabled':True}}),'')
        sb,env=h._build_sandbox(t.cfg,t.mp)
        sb+=f'(allow network-inbound network-bind (local ip "localhost:{t.port}"))'
        sb+=f'(allow file-read* (subpath "{ROOT}/接入")(subpath "{ROOT}/源码/core"))'
        if (t.r/'面板版本').exists():
            db=t.r.parents[1]/'legion.sqlite3'
            assert db.parent.name in ('工坊数据','自测数据') and db.resolve()==db and db.is_file()
            sb+=f'(allow file-read* (literal "{db}"))'
        (t.r/'host.sb').write_text(sb)
        assert not {'OPENCODE_CONFIG','OPENCODE_CONFIG_DIR','BEAVER_ROOT'} & env.keys()
        env.pop('CI',None);env.pop('OPENCODE_SERVER_PASSWORD',None);env['TERM']='xterm-256color'
        self.master,slave=pty.openpty()
        fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',45,260,0,0))
        self.p=subprocess.Popen(['/usr/bin/sandbox-exec','-p',sb,str(OLD_OC_BIN),'--mini']+(['--session',resume] if resume else []),env=env,cwd=t.r/project,stdin=slave,stdout=slave,stderr=slave,start_new_session=True)
        os.close(slave);self.raw=bytearray();t.log('process_start',pid=self.p.pid,project=project)
        self.pid=self.p.pid;t.host=self
        if resume:t.log('terminal',pid=self.pid,sid=resume)
    def close(self):
        if self.t.host is self:self.t.host=None;super().close();self.t.log('process_exit',pid=self.pid,rc=self.p.returncode)
    def first(self,text,actions):
        self.raw.clear();offset=len(logs(self.t.r))
        os.write(self.master,('\x1b[200~'+text+'\x1b[201~').encode());time.sleep(.25);os.write(self.master,b'\r')
        start=time.monotonic();done=None
        while time.monotonic()-start<min(300,self.t.deadline-start):
            self.read()
            db=self.t.r/'user/.local/share/opencode/opencode.db'
            if not db.exists():continue
            with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
                rows=c.execute('select id from session where directory=? and parent_id is null order by time_created desc,rowid desc limit 1',(str(self.t.r/self.proj),)).fetchall()
            if not rows:continue
            (self.sid,),=rows
            _,ms,ps=native(self.t.r,self.sid)
            finals=[(ms[k]['parentID'],p['text']) for k,p in ps if ms[k].get('finish')=='stop' and p['type']=='text']
            if not finals:continue
            if not done:done=time.monotonic()
            if time.monotonic()-done<.7:continue
            (turn,answer),=finals;assert users(ms,ps)=={turn:text} and final_text(ms,ps,turn,LEAD)==answer
            assert [e['result']['action'] for e in logs(self.t.r)[offset:] if e['event']=='receipt']==actions,answer
            (self.t.r/(turn+'.tty')).write_bytes(self.raw)
            verify_display(bytes(self.raw),answer,bool(actions) or bool(getattr(self,'picked',0)))
            self.t.log('terminal',pid=self.pid,sid=self.sid)
            self.t.log('answer',turn=turn,ttySha=sha256(self.raw).hexdigest(),pid=self.pid,terminal=self.pid,sid=self.sid,project=self.proj,answer=answer)
            self.t.log('screen_match',turn=turn,content=answer,sid=self.sid,project=self.proj)
            print('直接启动',self.pid,self.sid,answer,flush=True);return answer
        raise AssertionError(self.output()[-400:])
from 启动 import small_env
class Cold(Trial):
    def start(self):
        r=self.r;self.deadline=time.monotonic()+150
        self.port=_free_port();self.mp=_free_port()
        while self.port==self.mp:self.mp=_free_port()
        self.log('local',port=self.port);self.log('local',port=self.mp)
        self.route=dict(model=WORK,url=f'http://127.0.0.1:{self.mp}/v1/chat/completions')
        self.original=initial(r,self.port);self.cfg=files(r)[0]
        install(r,True)
        self.installed=self.cfg.read_bytes();self.before=self.cfg.stat().st_mtime_ns
        for name,value in [('binding.json',enc(dict(port=self.port,modelPort=self.mp,config=sha256(self.installed).hexdigest(),until=time.time()+900,verify=secrets.token_hex(32)))),('panel.key',self.key)]:
            with (r/name).open('x') as f:os.fchmod(f.fileno(),0o600);f.write(value)
        self.log('install',config=sha256(self.installed).hexdigest(),mtime=self.before)
    def close(self):
        if self.host:self.host.close()
        self.log('end')
    def unchanged(self):
        assert self.cfg.read_bytes()==self.installed and self.cfg.stat().st_mtime_ns==self.before
    def startups(self):
        p=self.r/'startup.jsonl'
        return [parse(l) for l in p.read_text().splitlines()] if p.exists() else []
    def opened(self,w):
        w.warm()
        self.unchanged()
        assert self.startups() and self.startups()[-1]['event']=='ready',w.output()[-400:]
        pid=self.startups()[-1]['pid']
        ppid=subprocess.check_output(['/bin/ps','-p',str(pid),'-o','ppid='],text=True).strip()
        self.log('observed',host=w.pid,service=pid,parent=int(ppid))
        print('已自启',w.pid,pid,ppid,flush=True)
    def stopped(self):
        pid=next(e['pid'] for e in reversed(self.startups()) if e['event']=='ready')
        for _ in range(50):
            if subprocess.run(['/bin/ps','-p',str(pid)],capture_output=True).returncode==1:break
            time.sleep(.1)
        else:raise ValueError('工具进程未退出')
        for port in (self.port,self.mp):
            z=subprocess.run(['/usr/sbin/lsof','-nP',f'-iTCP:{port}','-sTCP:LISTEN'],capture_output=True)
            assert z.returncode==1 and not z.stdout and not z.stderr,z
        self.unchanged();self.log('absent',pid=pid)
        print('后台已退，两个端口均无监听',flush=True)
