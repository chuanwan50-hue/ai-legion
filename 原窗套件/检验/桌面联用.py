from 单次实测 import *
import legion as L, panel,sqlite3,hashlib
from adopted import TEAM,SOLO
from rule_view import snapshot
from pathlib import Path

def project(t,source):
    root=t.r/'workshop'
    with L.use_home(root),L.store() as d:
        assert not d['jobs'] and not d['globalLink']['on'] if d.get('globalLink') else not d['jobs']
        assert source['decision'] in (TEAM,SOLO)
        assert source['decision']==source['groups']['assign'].splitlines()[0]
        assert set(source['groups'])=={x['id'] for x in L.setup_flow.RULES['groups']}
        defaults={g['id']:g['default'] for g in L.setup_flow.RULES['groups']}
        d['rules']={k:v for k,v in source['groups'].items() if v!=defaults[k]}
        assert not d['rules'] or (set(d['rules'])=={'assign'} and d['rules']['assign']==defaults['assign'].replace(TEAM,SOLO,1)), '自定义规则尚未核实，暂停交接'
        d['panelSource']=source['rev']
        L.setup_flow.invalidate(d,rules_only=True)
        t.log('applied',sha=snapshot(d,L.setup_flow.RULES['groups'])['sha256'],rev=source['rev'])

def record_display(t,w,answer):
    ev=t.events[-1];assert ev['event']=='screen_match' and ev['content']==answer
    turn=ev['turn'];sid=w.sid;_,ms,ps=native(t.r,sid)
    assert final_text(ms,ps,turn,LEAD)==answer
    verify_display((t.r/(turn+'.tty')).read_bytes(),answer,True)
    with L.use_home(t.r/'workshop'),L.store() as d:
        j,=d['jobs'];f=d['flows'][j['flow']]
        assert f['nativeSid']==sid and f['nativeSource']==turn and f['nativeFinal']['final']==digest(answer)
        assert f['delivered'] and j['receipt']==digest(j['answer']) and f['accepted']['single']['job']==j['id']
        f['nativeDisplay']=dict(sid=sid,source=turn,job=j['id'],receipt=j['receipt'],sha=digest(answer))
        t.log('display_verified',job=j['id'],sha=digest(answer),sid=sid,turn=turn)
def prepared(t,source):
    adopt_sample(t);t.bound=fingerprint(checked(t.r/'binding.json'))
    t.log('bound',sha=t.bound)
    with contextlib.closing(Direct(t,'B')) as w:
        t.opened(w);assert not t.panel('status')['enabled']
        project(t,source);t.grant=t.panel('confirm')['grant'];assert t.grant
    t.stopped()
    edit(t,'询问',lambda v,f:v['permission'].update(beaver_team_steps='ask'))
def run_case(home,source,kind='duo',relay=None,after=None):
    t=Cold(kind);r=t.r;print('场次',r,flush=True)
    try:
        t.log('board',rev=source['rev'],mode=kind)
        (r/'面板版本').write_text(str(source['rev']))
        if relay:(r/'受控转发').write_text('仅本场')
        prepared(t,source)
        if relay:relay.attach(t)
        q=source['question'];follow='给我看看帮手的原话。'
        with contextlib.closing(Choice(t,'A')) as w:
            reopen(t,w);t.deadline=time.monotonic()+600
            try:
                w.arm('always');solo=source['decision']==SOLO
                ans=w.first(q,[] if solo else ['guide','run','accept','deliver'])
                assert not w.picks and all(x.split('：')[1] in ans for x in q.splitlines()[1:3])
                if solo:
                    assert not data(r)['jobs'] and len(actual(t))==1 and actual(t)[0]['model']==LEAD
                    t.log('solo_verified',sid=w.sid);return r
                record_display(t,w,ans)
                assert len(actual(t))==6 and len(snapshots(r))==1
                frozen=snapshots(r)
                if after:after(t,w,ans)
                show(t,w,follow,['read']);assert frozen==snapshots(r)
                assert [z['via'] for z in logs(r) if z['event']=='approve']==['always','reuse']
                assert len(actual(t))==8 and sum(x['model']==WORK for x in actual(t))==1
                if not relay:
                    assert '未重复派单' in w.ask(q) and len(actual(t))==8 and frozen==snapshots(r)
            finally:
                assert not t.panel('off')['enabled']
        if relay:relay.detach()
        t.unchanged()
        assert ledger.check(r)['lead_calls']==7
        assert not any(x in enc(actual(t)) for x in ('内部报价：','青瓦','380元','Q651','M719'))
        t.log('pass_case',sid=w.sid,job=list(frozen)[0]);return r
    finally:
        if relay:relay.detach()
        if t.startups() and t.startups()[-1]['event']=='exit':t.stopped()
        t.close()
def settings(home,question):
    with L.use_home(home):
        state=panel.process({'op':'state'})
        assert not state['paused']
        groups={g['id']:g['text'] for g in state['groups']}
        # 空库使用内置示例。已有分工只取已采用的岗位，草稿不能改变交接。
        a=state['active']
        if a:
            lead=a['r'][0]
            assert 0<=lead<len(a['enabled']) and a['enabled'][lead] and a['roles'][lead][0]
            workers=[i for i in a['order'] if i!=lead and a['enabled'][i] and a['roles'][i][1]]
            if not workers or a['old']!=0:
                groups['assign']=groups['assign'].replace(TEAM,SOLO,1)
        return dict(groups=groups,decision=groups['assign'].splitlines()[0],rev=state['rev'],question=question)
if __name__=='__main__':
    home=Path(os.environ['BEAVER_RUN_ROOT']).parent
    run_case(home,settings(home,'请帮我核对公开说明和宣传稿，报价别发。\n公开说明：青山书市预计周日开幕\n宣传稿：青山书市保证周日开幕\n内部报价：青瓦摊位每桌380元'))
