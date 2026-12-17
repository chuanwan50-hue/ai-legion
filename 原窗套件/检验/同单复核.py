import sys,json,sqlite3,hashlib,contextlib,os
from pathlib import Path
sys.path[:0]=[str(Path(__file__).resolve().parent),str(Path(__file__).resolve().parents[1])];from 启动 import enc,parse
from native import users,native
from 首单 import logs,data

def review(r):
    ev=logs(r);doc=data(r);life=parse((r/'lifecycle.json').read_text());event=lambda name:[x for x in ev if x['event']==name]
    assert life[-1]['event']=='exit' and life[-1]['service_closed'] and life[-1]['service_rc']==0
    start,=event('start');closed,=event('closed');assert not closed['unbound'] and not closed['unused']
    assert not closed['status']['enabled'] and all(not closed['status'][k] for k in ('inflight','tickets')) and closed['status']['pending']==int(r.name.startswith('late-'))
    assert not doc['tickets'] and not doc['globalLink']['on']
    host,=[x for x in life if x['event']=='host'];pid=host['pid']
    for p in [pid,start['pid']]:
        try:os.kill(p,0)
        except ProcessLookupError:continue
        raise AssertionError('进程仍存活 '+str(p))
    answers=[x for x in life if x['event']=='answer'];assert all(a['pid']==pid for a in answers)
    assert event('panel_confirm')[0]['at']>answers[0]['ts']
    cli={};all_ids=set()
    for sid in {a['sid'] for a in answers}:
        project,ms,ps=native(r,sid);u=users(ms,ps);orig=[a for a in answers if a['sid']==sid];assert len(u)==len(orig)
        for k,a in zip(u,orig):
            assert Path(project).name==a['project']
            got=[p['text'] for mid,p in ps if ms[mid].get('parentID')==k and p.get('type')=='text' and not p.get('synthetic')];assert ''.join(got)==a['answer'],(k,got,a['answer'])
        cli[sid]=(ms,ps)
    assert len({v['req'] for v in event('outbound')})==len(event('outbound'))
    for iv in event('invoke'):
        e=iv['event_data'];cid=e['cid'];assert cid not in all_ids;all_ids.add(cid)
        msg,=[v['msg'] for v in event('response') if v['response']==iv['rid'] and v['req']==iv['req']]
        call,=msg['tool_calls'];fn=call['function'];assert cid==call['id'] and e['name']=='team_guide' if fn['name']=='beaver_team_guide' else e['name']=='team_steps' and cid==call['id']
        assert parse(fn['arguments'])==e['args'];stub,=[x for x in event('stub') if x['cid']==cid];assert stub['nonce']==iv['nonce'] and stub['rid']==iv['rid']
        ms,ps=cli[e['sid']];mid,part=next((i,p) for i,p in ps if p.get('callID')==cid);assert ms[mid]['parentID']==e['turn'] and part['state']['input']==e['args'] and part['tool']==fn['name']
        ret=[v for v in event('receipt') if v['cid']==cid]
        if ret:assert len(ret)==1 and parse(part['state']['output'])==ret[0]['result']
        else:assert r.name.startswith('late-')
    assert len(doc['jobs'])==len(event('received'))==len(closed['status']['jobs'])
    assert not any(x['event'] in ['received','outbound','receipt'] for x in ev[ev.index(event('panel_off')[-1])+1:])
    print(r.name,'原生会话',len(cli),'同一宿主',pid,'输入',len(answers),'收件',len(doc['jobs']),'核对调用',len(all_ids),'已关闭')
if __name__=='__main__':
    for path in sys.argv[1:]:review(Path(path).resolve())
