import os,select,sys,time,secrets,json
from pathlib import Path

class Stop(Exception):pass

class Gate:
    def __init__(self,root,case,folder):
        self.path=folder/'停点.jsonl'
        self.end=time.monotonic()+600
        self.event('start',case=case)
        try:
            with (root/(case+'.lock')).open('x') as f:
                print(folder.name,file=f,flush=True);os.fsync(f.fileno())
        except FileExistsError:
            self.event('blocked');raise Stop('已占用')
    def event(self,event,**fields):
        with self.path.open('a') as f:
            print(json.dumps(dict(event=event,ts=time.time_ns(),**fields),ensure_ascii=False),file=f,flush=True)
            os.fsync(f.fileno())
    def wait(self,step):
        key=secrets.token_hex(4)
        self.event('wait',step=step,challenge=key)
        print(f'主窗核收 {step}，输入 {key}',flush=True)
        line=b''
        while True:
            left=self.end-time.monotonic()
            if left<=0 or not select.select([sys.stdin],[],[],left)[0]:reason='超时';break
            c=os.read(sys.stdin.fileno(),1)
            if not c:reason='断开';break
            if c==b'\n':
                if line==key.encode() and time.monotonic()<self.end:
                    self.event('pass',step=step);return
                reason='口令不符';break
            line+=c
            if len(line)>8:reason='额外输入';break
        self.event('stop',step=step,reason=reason);raise Stop(reason)
