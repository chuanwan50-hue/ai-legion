from pathlib import Path
import sys,contextlib,sqlite3,os,time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]));from 启动 import Trial,parse,enc
from native import native,users

def data(r):
    db,=r.rglob('legion.sqlite3')
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as d:return parse(d.execute('select body from team where id=1').fetchone()[0])
def logs(r):return [parse(x) for x in (r/'events.jsonl').read_text().splitlines()]
def jobcheck(r,s,sid,correct):
    doc=data(r);j,=[v for v in s['jobs'] if v['sid']==sid];job,=[v for v in doc['jobs'] if v['id']==j['id']];plan=doc['flows'][j['plan']]
    assert j['receipt'] and j['receipt']==job['receipt']==plan['accepted']['single']['receipt'] and job['id']==plan['current']['single'] and j['turn']
    assert plan['rows']==correct and set(j['ids'])==set(correct) and plan['delivered'] and plan['accepted']['single']['job']==j['id']
    assert len(plan['attempts'])==1 and plan['attempts'][0]['state']=='sent'
    return j

def main():
    with Trial('first') as t:
        sid=t.new('A');pid=t.host.pid
        history='我在这里记录活动安排。';print('history',t.ask('A',sid,history));assert not t.panel('status',preview='初始面板.png')['enabled']
        _,ms,ps=native(t.r,sid);before=users(ms,ps);assert list(before.values())==[history]
        state=t.panel('confirm');assert state['enabled'] and not state['jobs'];os.kill(pid,0)
        text='按变化原因分组，保留编号与原话。\n29 课程延期两天\n36 婉拒后已取消预约\n58 〔本机保留〕桔梗独有记录\n74 材料领取提前半小时'
        answer=t.ask('A',sid,text);print('answer',answer,flush=True)
        s=t.panel('status',preview='原窗单据.png');assert len(s['jobs'])==1,s
        item=jobcheck(t.r,s,sid,{'29':'课程延期两天','36':'婉拒后已取消预约','74':'材料领取提前半小时'})
        assert all(v in answer for v in ['时间调整','取消','29 课程延期两天','36 婉拒后已取消预约','74 材料领取提前半小时'])
        _,ms,ps=native(t.r,sid);us=users(ms,ps);assert list(us.items())[:1]==list(before.items()) and us[item['turn']]==text
        assert any(p.get('text')==answer and ms[mid].get('parentID')==item['turn'] for mid,p in ps)
        assert '桔梗独有记录' not in enc(data(t.r)) and '桔梗独有记录' not in enc(logs(t.r))
        after=t.panel('off');assert not after['enabled'];print('off',t.ask('A',sid,'请把前面的资料重新归类。'))
        end=t.panel('status');assert not end['enabled'] and len(end['jobs'])==1 and not any(end[k] for k in ['pending','tickets','inflight']);assert t.host.pid==pid;os.kill(pid,0)
        events=logs(t.r);assert sum(v['event']=='received' for v in events)==1
        print('SAME_WORK_ORDER',enc(item),'pid',pid,flush=True)
    print('CLOSED',t.r)
if __name__=='__main__':main()
