from pathlib import Path
import hashlib,sys,pty,os,subprocess,fcntl,struct,time,termios,select,contextlib,re,json
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parents[1])]
from 启动 import Trial,stop
from 首单 import jobcheck,logs,data,enc
from native import native,users
from 同单复核 import review
A={'16':'会议室音响没有声音','27':'无线网络经常掉线','45':'屏幕偶尔闪烁','52':'展台插座松动','82':'走廊的投影无法启动','95':'三楼网线松了'}
B={'16':'摄影课改期到周三','39':'茶会移到西厅','52':'跑团取消本周活动','63':'读书会推迟一小时'}
check_a={'影音':['16','45','82'],'网络':['27','95'],'供电':['52']};check_b={'时间调整':['16','63'],'地点调整':['39'],'取消':['52']}

def card(q,rows,extra=''):
    return q+'\n'+'\n'.join(k+' '+v for k,v in rows.items())+extra

def check_answer(actual,rows,groups,first=False):
    assert actual.startswith('共 ')==first and f'共 {len(rows)} 条' in actual,actual
    for topic,ids in groups.items():
        assert topic+' '+str(len(ids))+' 条' in actual
        section=actual.split('【'+topic+'】')[1].split('\n\n')[0]
        assert section.strip().splitlines()==[key+' '+rows[key] for key in ids],actual
    assert all(actual.count(t)==1 for t in rows.values())

class Window:
    def __init__(self,t,project,sid):
        self.t=t;self.proj=project;self.sid=sid;cmd,env=t.host.attach_command(str(t.r/project),sid);self.master,slave=pty.openpty();fcntl.ioctl(slave,termios.TIOCSWINSZ,struct.pack('HHHH',45,260,0,0));env['TERM']='xterm-256color';self.p=subprocess.Popen(cmd,env=env,cwd=t.r/project,stdin=slave,stdout=slave,stderr=slave,start_new_session=True);os.close(slave);self.raw=bytearray();t.log('terminal',pid=self.p.pid,sid=sid)
    def read(self):
        if select.select([self.master],[],[],.08)[0]:
            chunk=os.read(self.master,32768);self.raw.extend(chunk)
            for _ in range(chunk.count(b'\x1b[6n')):os.write(self.master,b'\x1b[1;1R')
        assert self.p.poll() is None
    def output(self):return re.sub(r'\x1b\[[0-9;?=:<>]*[ -/]*[@-~]','',self.raw.decode('utf8','replace'))
    def warm(self,old=False):
        start=time.monotonic()
        while time.monotonic()-start<7:
            self.read()
            if time.monotonic()-start>3 and (not old or '当前聊天' in self.output()):return
        raise ValueError('原生终端未回放旧消息')
    def ask(self,text):
        r=self.t.r;sid=self.sid;project,ms,ps=native(r,sid);before=len(users(ms,ps));start=time.monotonic();self.raw.clear()
        sent=('\x1b[200~'+text+'\x1b[201~') if '\n' in text else text
        os.write(self.master,sent.encode());time.sleep(.22);os.write(self.master,b'\r');done=None
        while time.monotonic()-start<min(230, self.t.deadline-start):
            self.read();project,ms,ps=native(r,sid)
            if any(m['role']=='user' and not any(i==k for i,p in ps) for k,m in ms.items()):continue
            us=users(ms,ps)
            if len(us)<=before:
                if 'input queue unavailable' in self.output() or time.monotonic()-start>15:raise ValueError('原生终端未接收输入')
                continue
            turn=list(us)[-1];assert len(us)==before+1 and us[turn]==text,(text,us[turn]);answers=[p['text'] for mid,p in ps if ms[mid].get('parentID')==turn and ms[mid].get('finish')=='stop' and p['type']=='text']
            if not answers:continue
            if not done:done=time.monotonic()
            if time.monotonic()-done>.65:
                result,=answers;screen=self.output();path=r/(turn+'.tty');path.write_bytes(self.raw)
                final=screen.rsplit(' completed · ',1)[-1].split('▣ Build',1)[0]
                literal=result.startswith(('```json\n','```text\n')) and result.endswith('\n```')
                shown=result[8:-4] if literal else result
                # Terminal updates may redraw controls between lines. Match in order after tool completion.
                rest=''.join(final.split())
                assert shown.strip()
                for line in shown.splitlines():
                    if not line.strip():continue
                    _,hit,rest=rest.partition(''.join(line.split()))
                    assert hit,(result,final[-420:])
                self.t.log('answer',turn=turn,ttySha=hashlib.sha256(self.raw).hexdigest(),pid=self.t.host.pid,terminal=self.p.pid,sid=sid,project=self.proj,answer=result);return result
        raise ValueError('原生终端回复超时 '+self.output()[-240:])
    def close(self):
        (self.t.r/(self.proj+'.last.tty')).write_bytes(self.raw);stop(self.p);os.close(self.master)

if __name__=='__main__':
    with Trial('five') as t,contextlib.ExitStack() as stack:
        a=t.new('A');t.ask('A',a,'接下来记录本周的事项。');w=Window(t,'A',a);stack.callback(w.close);w.warm(True);print('history ok',w.p.pid,flush=True)
        assert not t.panel('status')['enabled'];g=t.panel('confirm');assert g['enabled']
        print('1',w.ask(card('给下面这批故障记录拟个标题。',A,'\n23 〔本机保留〕青竹核对码QJ638')),flush=True);assert not t.panel('status')['jobs']
        second=w.ask('请把刚才的故障按主题分组，保留编号和原文，再统计每类有几条。');print('2',second,flush=True);check_answer(second,A,check_a);one=jobcheck(t.r,t.panel('status'),a,A)
        third=w.ask('请把结论放在最前面，其他明细别动。');print('3',third,flush=True);check_answer(third,A,check_a,True);assert jobcheck(t.r,t.panel('status'),a,A)['receipt']==one['receipt']
        b=t.new('B');assert b!=a;v=Window(t,'B',b);stack.callback(v.close);v.warm();fourth=v.ask('把“周六八点在大堂集合”说得客气一点。');print('4',fourth,flush=True);assert '周六八点' in fourth and '谢谢' in fourth and len(t.panel('status')['jobs'])==1
        fifth=v.ask(card('请按变动原因整理这些消息，列出原话和编号，统计各类数量。',B));print('5',fifth,flush=True);check_answer(fifth,B,check_b)
        end=t.panel('status',preview='双窗工单.png');two=jobcheck(t.r,end,b,B);assert len(end['jobs'])==2 and all(one[k]!=two[k] for k in ('sid','plan','receipt','id','turn'));assert end['grant']==g['grant']
        ev=logs(t.r);assert len([e for e in ev if e['event']=='received'])==2 and 'QJ638' not in enc(ev)+enc(data(t.r));assert not any(e['event']=='refused' for e in ev)
        for e in ev:
            if e['event']=='outbound':assert not any(v in enc(e['card']) for v in (A if e['sid']==b else B).values())
        assert w.p.poll() is None and v.p.poll() is None;assert not t.panel('off')['enabled']
    review(t.r)
