from 冲突实测 import *
import once_audit
class Choice(Direct):
    def arm(self,*picks):
        self.picks=list(picks);self.spot=0;self.since=None;self.picked=0
        self.prior=snap(self.t)
    def read(self):
        super().read()
        if not getattr(self,'picks',[]):return
        view=' '.join(self.output().split())
        if 'Allow once Allow always Reject' not in view[self.spot:]:return
        if not self.since:self.since=time.monotonic()
        if time.monotonic()-self.since<.45:return
        offer=[e for e in logs(self.t.r) if e['event']=='offer'][-1]
        if ''.join(offer['notice'].split()) not in ''.join(view[self.spot:].split()):raise AssertionError(view[-760:])
        choice=self.picks.pop(0);self.picked+=1;self.since=None
        once_audit.unchanged(self.prior,snap(self.t))
        self.t.unchanged()
        self.spot=len(view)
        (self.t.r/(offer['cid']+'.prompt.tty')).write_bytes(self.raw)
        self.t.log('choice_screen',choice=choice,cid=offer['cid'],sid=offer['sid'],turn=offer['turn'],before=self.prior)
        print('询问',offer['notice'],choice,flush=True)
        if choice=='reject':
            os.write(self.master,b'\x1b');time.sleep(.4);os.write(self.master,b'\r')
        elif choice=='always':
            os.write(self.master,b'\x1b[C');time.sleep(.42);os.write(self.master,b'\r')
            end=time.monotonic()+5
            while time.monotonic()<end:
                super().read()
                if 'Confirm Cancel' in ' '.join(self.output().split())[self.spot:]:break
            else:raise AssertionError(self.output()[-550:])
            assert not any(z['event']=='choice' and z['cid']==offer['cid'] for z in logs(self.t.r))
            once_audit.unchanged(self.prior,snap(self.t))
            (self.t.r/(offer['cid']+'.confirm.tty')).write_bytes(self.raw)
            self.spot=len(' '.join(self.output().split()))
            time.sleep(.35);os.write(self.master,b'\r')
        elif choice=='once':os.write(self.master,b'\r')
        elif choice=='off':
            assert not self.t.panel('off')['enabled']
            os.write(self.master,b'\r')
        else:raise AssertionError(choice)
def setup(t,kind='steps'):
    begin(t)
    edit(t,'询问',lambda v,f:v['permission'].update({'beaver_team_'+x:'ask' for x in kind.split('+')}))
def denied(t,w,q):
    start=len(logs(t.r));w.arm('reject');w.raw.clear()
    os.write(w.master,('\x1b[200~'+q+'\x1b[201~').encode());time.sleep(.25);os.write(w.master,b'\r')
    end=time.monotonic()+12
    while time.monotonic()<end:
        w.read()
        if 'The user rejected permission' in w.output() and any(x['event']=='deny' for x in logs(t.r)[start:]):break
    else:raise AssertionError(' '.join(w.output().split())[-600:])
    # 拒绝后等完整页脚及重绘帧再分隔下一轮，避免截断多字节终端字符。
    end=time.monotonic()+4
    while time.monotonic()<end:
        w.read()
        if '▣ Build' in w.output() and w.raw.endswith(b'\x1b[?2026l'):break
    else:raise AssertionError('拒绝后终端未完成刷新')
    events=logs(t.r)[start:];deny,=[x for x in events if x['event']=='deny']
    w.sid=deny['sid'];turn=deny['turn']
    _,ms,ps=native(t.r,w.sid)
    assert users(ms,ps)[turn]==q
    tool,=[v for k,v in ps if v.get('callID')==deny['cid'] and ms[k]['parentID']==turn]
    assert tool['state']['status']=='error' and 'user rejected permission' in tool['state']['error']
    assert not [e for e in events if e['event'] in ('attempt','receipt','invoke','issued','refused')]
    once_audit.unchanged(w.prior,snap(t))
    (t.r/(turn+'.tty')).write_bytes(w.raw);t.log('denied',sid=w.sid,turn=turn,after=snap(t))
    print('拒绝未发送',flush=True)
def run(kind):
    t=Cold(kind);r=t.r;print(r,flush=True)
    try:
        setup(t,{'guide':'guide','bothask':'guide+steps'}.get(kind,'steps'))
        q,follow=inputs()
        with contextlib.closing(Choice(t,'A')) as w:
            reopen(t,w)
            if kind=='reject':
                denied(t,w,q)
                newmsg(t,w,'继续','没有批准任何操作。请在原聊天明确提出核稿或查原话的请求。')
                assert not data(r)['jobs'] and not (r/'实收.jsonl').exists()
            else:
                w.arm(*(['once']* (2 if kind=='bothask' else 1)))
                answer=w.first(q,['guide','run','accept','deliver'])
                assert all(x.split('：')[1] in answer for x in q.splitlines()[1:3]) and not w.picks
                assert len(data(r)['jobs'])==1 and len(actual(t))==6 and sum(x['model']==WORK for x in actual(t))==1
                assert 'Q651' not in enc(actual(t))
            sid=w.sid
            assert not t.panel('off')['enabled']
        t.stopped();t.log('pass_case',sid=sid)
    finally:t.close()
if __name__=='__main__':run(sys.argv[1])
