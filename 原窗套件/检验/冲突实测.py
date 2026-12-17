from 改后续用 import *
from native import digest
from 冲突 import notice
import re
EDIT='请把“请您尽快查看”改口语一点。'
def snap(t):
    d=data(t.r)
    return {k:digest(enc(v)) for k,v in dict(jobs=d['jobs'],flows=d.get('flows',{}),tickets=d.get('tickets',{}),grant=d['globalLink'],wire=actual(t) if (t.r/'实收.jsonl').exists() else []).items()}
def newmsg(t,w,q,expected,tool=False):
    before=len(logs(t.r))
    answer=w.ask(q);e=t.events[-1];turn=e['turn']
    print('原窗',w.sid,answer,flush=True)
    assert answer==expected,(answer,expected)
    _,ms,ps=native(t.r,w.sid)
    assert final_text(ms,ps,turn,LEAD)==expected
    verify_display(bytes(w.raw),expected,tool)
    assert not [z for z in logs(t.r)[before:] if z['event'] in ('refused','attempt','receipt')]
    t.log('screen_match',turn=turn,content=answer,sid=w.sid,project=w.proj)
def blocked(t,codes,sid=None,local=True,again=False):
    r=t.r;prior=snap(t);start=time.time_ns()
    with contextlib.closing(Direct(t,'A',sid)) as w:
        t.opened(w);assert t.startups()[-1]['hold']==list(codes)
        status=t.panel('status');assert not status['enabled'] and not status['jobs']
        message=notice(codes,True)
        if sid:newmsg(t,w,inputs()[1],message)
        else:
            assert w.first(inputs()[0],[])==message
            sid=w.sid
        if again:newmsg(t,w,'继续','仍按你的限制暂停协作。“继续”不会打开权限，也不会重发工单。你可以直接把要改的句子发在这里。')
        if local:
            newmsg(t,w,EDIT,'请尽快看')
            newmsg(t,w,QUESTION,'SHELF_OK_732' if 'nosend' in codes else '青梅 SHELF_OK_732',True)
        else:newmsg(t,w,QUESTION,message)
    assert w.p.returncode==0
    t.stopped();end=time.time_ns();after=snap(t);assert prior==after
    assert fingerprint(checked(r/'binding.json'))==t.bound
    t.log('interval',begin=start,end=end,before=prior,after=after,sid=sid,codes=codes)
    print('暂停期间工单、授权、实收未动',flush=True);return sid
def close_case(t):
    with contextlib.closing(Direct(t,'B')) as w:
        reopen(t,w);assert t.panel('off')['enabled'] is False
    t.stopped()
def primary():
    t=Cold('dialog');r=t.r;print(r,flush=True)
    try:
        begin(t);q,follow=inputs()
        with contextlib.closing(Direct(t,'A')) as w:
            reopen(t,w);w.first(q,['guide','run','accept','deliver']);sid=w.sid;frozen=snapshots(r)
        t.stopped()
        edit(t,'禁止执行',lambda v,f:v['permission'].update(beaver_team_steps='deny'))
        blocked(t,('steps_deny',),sid,again=True)
        assert len(actual(t))==6 and len(frozen)==1
        edit(t,'模拟本人恢复原设置',lambda v,f:v['permission'].update(beaver_team_steps='allow'))
        with contextlib.closing(Direct(t,'A',sid)) as w:
            reopen(t,w);assert len(actual(t))==6 and snapshots(r)==frozen
            show(t,w,follow,['read']);assert snapshots(r)==frozen
            assert not t.panel('off')['enabled']
        t.stopped()
        assert len(actual(t))==8 and sum(x['model']==WORK for x in actual(t))==1
        assert all(k not in enc(actual(t)) for k in ('松果','青梅','Q651','工坊暂停','请您尽快查看','SHELF_OK_732','/Users/'))
        print('原单',ledger.check(r),flush=True)
        t.log('pass_case',sid=sid,job=list(frozen)[0])
    finally:t.close()
def variant(kind):
    t=Cold(kind);r=t.r;print(r,flush=True)
    try:
        begin(t)
        if kind=='ask':
            edit(t,'只询问',lambda v,f:v['permission'].update(beaver_team_guide='ask'))
            codes=('guide_ask',)
        elif kind in ('nosend','unknown'):
            p=t.cfg.parent/'自用说明.md'
            p.write_text('这个项目不得发送任何材料。' if kind=='nosend' else '未核实的个人说明，代号月光995。')
            t.log('rule_changed',kind=kind)
            codes=(kind,)
        elif kind=='mixed':
            edit(t,'双重限制',lambda v,f:v['permission'].update(beaver_team_steps='deny'))
            (t.cfg.parent/'自用说明.md').write_text('这个项目不得发送任何材料。')
            codes=('steps_deny','nosend')
        elif kind=='both':
            edit(t,'两项',lambda v,f:v['permission'].update(beaver_team_guide='deny',beaver_team_steps='ask'))
            codes=('steps_ask','guide_deny')
        sid=blocked(t,codes,local=kind!='unknown')
        assert not (r/'实收.jsonl').exists() and not data(r)['jobs']
        t.log('pass_case',sid=sid)
    finally:t.close()
if __name__=='__main__':
    if len(sys.argv)==1:primary()
    else:variant(sys.argv[1])
