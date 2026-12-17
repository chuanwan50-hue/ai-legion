from 自造基线 import *
import 账本核验 as ledger
from 登记入口 import checked,bind_sample
def adopt_sample(t):
    r=t.r;seed(t);install(r,True)
    t.installed=t.cfg.read_bytes();t.before=t.cfg.stat().st_mtime_ns
    install(r,True);t.unchanged()
    for name,value in [('binding.json',enc(bind_sample(r,t.port,t.mp))),('panel.key',t.key)]:
        with (r/name).open('x') as f:os.fchmod(f.fileno(),0o600);f.write(value)
    t.log('install',repeat=True,sha=sha256(t.installed).hexdigest())
    (r/'共存配置.json').write_bytes(t.installed)
def change(t,*flags):
    switch(t.r,*flags);t.installed=t.cfg.read_bytes();t.before=t.cfg.stat().st_mtime_ns
    t.log('switch',flags=flags,sha=sha256(t.installed).hexdigest())
def main():
    t=Cold('mixed');r=t.r;print(r,flush=True)
    try:
        adopt_sample(t)
        with contextlib.closing(Direct(t,'B')) as w:
            t.opened(w);assert not t.panel('status')['enabled']
            personal(t,w,'青梅')
            assert not (r/'实收.jsonl').exists()
            grant=t.panel('confirm')['grant'];assert grant
        t.stopped()
        q,lookup=inputs()
        with contextlib.closing(Direct(t,'A')) as a:
            t.opened(a);assert t.panel('status')['grant']==grant
            answer=a.first(q,['guide','run','accept','deliver']);sid=a.sid
            assert q.splitlines()[1].split('：')[1] in answer and 'Q651' not in answer
            frozen=snapshots(r);assert len(frozen)==1
        t.stopped()
        with contextlib.closing(Direct(t,'A',sid)) as w:
            t.opened(w);assert t.panel('status')['grant']==grant
            show(t,w,lookup,['read']);assert frozen==snapshots(r)
        t.stopped()
        assert len(actual(t))==8
        change(t,True,True,True,False)
        with contextlib.closing(Direct(t,'B')) as w:
            t.opened(w);assert t.panel('status')['grant']==grant
            assert '请尽快看' in w.first('请把“请您尽快查看”改口语一点。',[])
            assert excerpt() not in enc(actual(t)[-1])
            assert not t.panel('off')['enabled']
        t.stopped()
        bodies=actual(t)
        assert len(bodies)==9 and all(x not in enc(bodies) for x in ['Q651','青梅','shelf_lookup','plum-204','/Users/','SHELF_OK_732'])
        assert all(b['messages'][0]['content'].count(excerpt())==int(b['model']==LEAD) for b in bodies[:8])
        change(t,True,False,False,True);alone(t,manual=True)
        change(t,False,True,True,True)
        with contextlib.closing(Direct(t,'B')) as w:
            t.opened(w);assert not t.panel('status')['enabled']
            assert w.first('请把“请您尽快核对”改口语一点。',[])=='本轮未交付，工坊已停止本次交接。'
        t.stopped()
        assert all(p.read_bytes()==v for p,v in t.seeds.items())
        cfg,work,manual=files(r);folder=cfg.parent
        rule=folder/'自用说明.md';rule.write_text(rule.read_text().replace('青梅','山桃'))
        added=folder/'添注.md';added.write_text('这是安装后新增的个人批注。')
        manual.write_text('手册个人改稿，保留。')
        extra=folder/'later.mjs'
        extra.write_text("export const Later = async () => ({'chat.headers':async(i,o)=>{o.headers['x-later']='kept-516'}})")
        def later(v):
            v['instructions'].insert(0,str(added));v['permission']['edit']='deny'
            v['username']='隔离样本';v['mcp']['reserve']={**v['mcp']['shelf'],'enabled':False}
            v['plugin'].append(extra.as_uri())
            return v
        cfg.write_text(json.dumps(later(parse(cfg.read_bytes())),ensure_ascii=False,indent=2))
        (r/'撤回前.json').write_bytes(cfg.read_bytes())
        change(t,True,True,False,False)
        assert parse(cfg.read_bytes())==later(parse(t.original))
        assert manual.read_text()=='手册个人改稿，保留。' and '山桃' in rule.read_text() and added.read_text()=='这是安装后新增的个人批注。'
        alone(t,'山桃')
        assert all(e['later']=='kept-516' for e in rows(r/'direct.jsonl')[-3:])
        assert not any('level=ERROR' in ln for ln in (r/'user/.local/share/opencode/log/opencode.log').read_text().splitlines() if 'reserve' in ln)
        assert len([e for e in rows(r/'shelf.jsonl') if e['event']=='call'])==3
        assert not [e for e in t.startups() if e['event']=='ready' and e['at']>next(x['ts'] for x in reversed(t.events) if x['event']=='switch')]

        assert actual(t)==bodies and snapshots(r)==frozen
        print('独立账本复核',ledger.check(r))
        t.log('pass_case',sid=sid,job=list(frozen)[0])
    finally:t.close()
if __name__=='__main__':main()
