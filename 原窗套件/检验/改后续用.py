from 共存 import *
from 续用 import fingerprint,review
from copy import deepcopy

def begin(t):
    adopt_sample(t)
    t.bound=fingerprint(checked(t.r/'binding.json'))
    t.log('bound',sha=t.bound)
    with contextlib.closing(Direct(t,'B')) as w:
        t.opened(w);assert not t.panel('status')['enabled']
        t.grant=t.panel('confirm')['grant'];assert t.grant
    t.stopped()

def edit(t,kind,fn):
    stamp=fingerprint(checked(t.r/'binding.json'))
    original=checked(t.cfg);v=parse(original)
    fn(v,t.cfg.parent)
    t.cfg.write_text(json.dumps(v,indent=2,ensure_ascii=False)+'\n')
    t.installed=checked(t.cfg);t.before=t.cfg.stat().st_mtime_ns
    with (t.r/('配置-'+kind+'.json')).open('xb') as f:f.write(t.installed)
    updated=fingerprint(checked(t.r/'binding.json'))
    assert updated==stamp==t.bound
    t.log('edit',kind=kind,before=fingerprint(original),after=fingerprint(t.installed),bindingBefore=stamp,bindingAfter=updated)
def simple(v,folder):
    v['username']='山桃'
def first(v,folder):
    simple(v,folder);v['mcp']['shelf']['timeout']=10000
    (folder/'自用说明.md').write_text('查询书架时，回答开头用「松果」。')
def second(v,folder):
    p=folder/'书架格式.md';p.write_text('书架查询结果用全角方括号。')
    v['instructions'].append(str(p));v['mcp']['shelf']['enabled']=False
def third(v,folder):
    v['mcp']['shelf']['enabled']=True
def reopen(t,w):
    t.opened(w)
    assert t.panel('status')['grant']==t.grant
    s=t.startups()[-1]
    assert s['config']==fingerprint(t.installed) and s['baseline']==fingerprint((t.r/'共存配置.json').read_bytes())
    assert fingerprint(checked(t.r/'binding.json'))==t.bound
    return s['pid']
def run():
    t=Cold('edits');r=t.r;print(r,flush=True)
    try:
        begin(t)
        edit(t,'显示名',simple)
        with contextlib.closing(Direct(t,'B')) as w:
            reopen(t,w);personal(t,w,'青梅')
        t.stopped()
        edit(t,'规则和超时',first)
        q,follow=inputs()
        with contextlib.closing(Direct(t,'A')) as w:
            reopen(t,w)
            answer=w.first(q,['guide','run','accept','deliver']);sid=w.sid
            assert q.splitlines()[1].split('：')[1] in answer and 'Q651' not in answer
            frozen=snapshots(r);assert len(frozen)==1
        t.stopped()
        before=len(rows(r/'shelf.jsonl'))
        edit(t,'停书架加规则',second)
        with contextlib.closing(Direct(t,'A',sid)) as w:
            reopen(t,w);show(t,w,follow,['read']);assert frozen==snapshots(r)
        t.stopped()
        assert len(rows(r/'shelf.jsonl'))==before
        edit(t,'恢复书架',third)
        with contextlib.closing(Direct(t,'B')) as w:
            reopen(t,w);assert w.first(QUESTION,[])=='松果 ［SHELF_OK_732］'
            assert t.panel('off')['enabled'] is False
        t.stopped()
        assert fingerprint(checked(r/'binding.json'))==t.bound
        assert frozen==snapshots(r) and len(actual(t))==8
        assert not any(x in enc(actual(t)) for x in ['山桃','松果','自用说明','书架','shelf_lookup','青梅','Q651','/Users/'])
        change(t,True,True,False,False)
        user=parse(t.original);first_user=parse(t.cfg.read_bytes())
        user['username']='山桃';user['mcp']['shelf']['timeout']=10000
        user['instructions'].append(str(t.cfg.parent/'书架格式.md'))
        assert first_user==user and '松果' in (t.cfg.parent/'自用说明.md').read_text()
        print('账本核对',ledger.check(r),flush=True)
        t.log('pass_case',sid=sid,job=list(frozen)[0])
    finally:t.close()
if __name__=='__main__':run()
