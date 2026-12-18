"""Join desktop selections to the approved chat routes without creating local binaries."""
import time

import legion as L
from legion import require


def channel_list(home):
    import channel_book
    home=channel_book._validate_home(home,create=False)
    with channel_book._open_ro(home) as db:
        return channel_book._read_channels(db,time.time())


def summary(home):
    import video_jobs
    items=channel_list(home)
    video=video_jobs.panel(home,{'cmd':'list'})
    return dict(online=sorted({c['kind'] for c in items if c['enabled']}),
                alerts=sorted({str(c['name'])+' · '+str(c['warning']) for c in items if c.get('warning') and c['enabled']}),
                videoName=next((c['name'] for c in video['channels'] if c['id']==video['default'] and c['enabled']),'未选择'),
                waiting=sum(j['status']=='pending' for j in video['jobs']))


def endpoint(c):
    return c['base'].rstrip('/')+'/chat/completions'


def assigned(home,team,ids):
    import onboarding
    rows={c['id']:c for c in channel_list(home)}
    require(type(ids) is list and 0<len(ids)<=4 and all(isinstance(i,str) for i in ids),'请勾选已启用的来源')
    connections={}
    for cid in ids:
        c=rows.get(cid)
        require(c and c['enabled'],'渠道已关闭或不存在')
        k=c['kind']
        i=team['kinds'].index(k)
        require(i!=team['r'][0] and team['enabled'][i] and k not in connections,'同一岗位只能选一个已启用的帮手来源，不能选主导')
        levels=onboarding.slots(team,i)
        require(levels and set(levels)<=set(c['models']),'请先将这位帮手各任务的型号设置为该渠道已选型号并采用分工')
        families={onboarding.family(m) for m in levels}
        require(len(families)==1,'同一岗位的不同型号需属于同一家族')
        family=families.pop() or 'unknown'
        require(family!='unknown' or not team['roles'][i][2],'未知家族不能承担独立评审，请关闭该岗位的评审资格')
        url=endpoint(c)
        key=onboarding._canon_url(onboarding._parse_url(url))[:3]
        entry=dict(url=url,source=onboarding.digest(key),family=family,models=levels,
                   remaining=c['remaining'],allow_unknown=True,limit=1)
        if c['key_env']:entry['key_env']=c['key_env']
        connections[k]=entry
    return connections


def web_commit(d,team,local):
    """Keep web-only roles out of the old local CLI registry."""
    import board,setup_flow
    remote={c['kind'] for c in channel_list(L.home()) if c['enabled']}
    missing={k for i,k in enumerate(team['kinds']) if team['enabled'][i] and k not in local}
    if not missing:
        return board.commit(d,team,local)
    require(missing <= remote,'有岗位既无本机程序也未启用网站渠道')
    board._guard_active_bindings(d,require)
    require(not d.get('batch') and not d.get('unresolved'),'请先处理验证记录')
    board._validate_team(team,set(local)|remote,setup_flow.ROLES,require)
    require(team['kinds'][team['r'][0]] in local,'主导需能在本机原聊天接收结果，请选择已识别的主导')
    require(not d.get('beaverGrant') and not d.get('nativeGrants'),'请先撤销原聊天登记，避免旧来源仍获授权')
    d['until']=time.time()+board.TERM_DAYS[team['term']]*86400 if team['term'] else 0
    setup_flow.invalidate(d)


def handle(home,request):
    section=request.get('section')
    a={k:v for k,v in request.items() if k not in ('id','op','section')}
    if section=='summary':return summary(home)
    if section=='channels':
        import channel_book
        return channel_book.panel(home,a)
    if section=='video':
        import video_jobs
        return video_jobs.panel(home,a)
    require(section=='hosts','未知接入类型')
    import native_hosts
    ids=a.pop('channel_ids',[])
    if a['cmd'] in ('preview','connect'):
        a['manual']=True
        with L.store() as d:
            team=d.get('panelActive')
            require(team and not d['paused'],'请先采用分工并恢复新单')
            a['connections']=assigned(home,team,ids)
    result=native_hosts.panel(home,a)
    if a['cmd']=='connect':
        with L.store() as d:
            grant=d['nativeGrants'][a['client']]
            require(grant['id']==result['token'],'登记已变，请核对')
            grant['channel_ids']=ids
    return result
