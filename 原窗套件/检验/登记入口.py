"""只供新建离线隔离场。原配置是模拟供应端，安装只登记手册与工坊。"""
from oc_host import HERE,PY_BIN
from entry import files,excerpt
from native import enc,parse,require,digest
from 启动 import G,C
import os
from pathlib import Path
def initial(r,port):
    cfg,work,manual=files(r)
    cfg.parent.mkdir(parents=True,mode=0o700)
    base={'$schema':'https://opencode.ai/config.json','provider':{'workbuddy':{'npm':'@ai-sdk/openai-compatible','name':'Local fixture','options':{'baseURL':f'http://127.0.0.1:{port}/v1','apiKey':'offline-only'},'models':{'deepseek-v4.1-flash':{'name':'Offline lead','tool_call':True}}}},
          'model':'workbuddy/deepseek-v4.1-flash','small_model':'workbuddy/deepseek-v4.1-flash','enabled_providers':['workbuddy'],
          'permission':{'*':'deny'},'share':'disabled','autoupdate':False}
    import json
    original=(json.dumps(base,ensure_ascii=False,indent=2)+'\n').encode()
    with cfg.open('xb') as f:f.write(original)
    return original
from merge_items import transition
from registry import apply, _validate_after_json
from fnmatch import fnmatchcase
from hashlib import sha256

def delta(r,team,guide):
    cfg,work,manual=files(r)
    changes={}
    if team:
        changes['mcp']={'beaver':{'type':'local','command':[str(PY_BIN),'-IB',str(HERE/'resume.py'),str(r)],'enabled':True}}
        changes['plugin']=[(HERE/'oc_plugin.mjs').as_uri()]
        changes['permission']={'beaver_team_guide':'allow','beaver_team_steps':'allow'}
    if team or guide:changes['instructions']=[str(p) for p,on in [(work,team),(manual,guide)] if on]
    return changes

def checked(p):
    require(p.resolve()==p and p.is_file() and p.stat().st_nlink==1,'文件来源不符')
    return p.read_bytes()

def compatible(r,base):
    cfg,work,manual=files(r)
    perm=base.get('permission')
    require(isinstance(perm,dict) and perm.get('*')=='deny','仅验默认禁用并明确选择工具的配置')
    for key in perm:
        if key!='*':
            require(not any(fnmatchcase(name,key) for name in delta(r,True,False)['permission']),'已有工具权限冲突')
    require(not any(k.lower().startswith('beaver') for k in base.get('mcp',{})),'工坊工具名已占用')
    for name in base.get('instructions',[]):
        p=Path(name)
        require(p.is_absolute() and str(p)==name and p.parent==cfg.parent and p not in (work,manual),'个人规则路径冲突')
        checked(p)
    # 仅接本场声明过的自造入口。登记阶段不探测、不运行插件和外部工具。
    if any(base.get(k) for k in ('plugin','instructions','mcp')):
        require(checked(r/'自造来源.sha256').decode()==digest(enc(base)),'未核实的组合，保留原件')

def render(r,original,team,guide):
    _validate_after_json(original)
    base=parse(original)
    result=transition(base,base,{},delta(r,team,guide))
    compatible(r,base)
    return enc(result).encode() if team or guide else original

def install(r,consent):
    require(consent is True,'须明确采用')
    cfg,work,manual=files(r)
    source=checked(cfg);backup=r/'before.json'
    assets={r/'tools.json':enc(G.available({'coord':{'enabled':True}})).encode(),work:C.BRIEF.encode(),manual:excerpt().encode()}
    if backup.exists():
        original=checked(backup)
        require(source==render(r,original,True,True) and all(checked(p)==v for p,v in assets.items()),'登记或改稿已变，保留现状')
        return
    after=render(r,source,True,True)
    require(all(not os.path.lexists(p) for p in [backup,*assets]),'已有同名文件，保留原件')
    apply(r/'user',source,source)
    for path,b in {**assets,backup:source}.items():
        with path.open('xb') as f:os.fchmod(f.fileno(),0o600);f.write(b)
    apply(r/'user',source,after)

def bind_sample(r,port,mp):
    import secrets,time
    from 续用 import marks
    cfg=checked(files(r)[0])
    require(cfg==render(r,checked(r/'before.json'),True,True),'采用基准不符')
    return dict(port=port,modelPort=mp,config=sha256(cfg).hexdigest(),snapshot=cfg.decode(),
                pinned=marks(r),until=time.time()+900,verify=secrets.token_hex(32))

def switch(r,oldteam,oldguide,team,guide):
    cfg,work,manual=files(r)
    original=checked(r/'before.json');source=checked(cfg)
    _validate_after_json(source)
    for p,needed,text in [(work,team,C.BRIEF),(manual,guide,excerpt())]:
        if needed:require(checked(p)==text.encode(),'保留改稿，拒绝覆盖')
    before=delta(r,oldteam,oldguide);after=delta(r,team,guide)
    live=parse(source);base=parse(original)
    result=transition(live,base,before,after)
    binding=r/'binding.json'
    refresh=binding.exists() and (team or guide)
    spec=parse(checked(binding)) if refresh else {}
    if team or guide:
        expected=render(r,original,oldteam,oldguide)
        baseline=render(r,original,team,guide)
        if 'pinned' in spec:
            from 续用 import validate_sample
            require(spec['snapshot'].encode()==expected,'之前的开关状态不符')
            validate_sample(r,spec,source)
            if team and guide and result['instructions'].index(str(work))>result['instructions'].index(str(manual)):
                result['instructions'].remove(str(work))
                result['instructions'].insert(result['instructions'].index(str(manual)),str(work))
            out=enc(result).encode()
            spec.update(config=sha256(baseline).hexdigest(),snapshot=baseline.decode())
            validate_sample(r,spec,out)
        else:
            require(source==expected,'其他设置变化，不自动启用')
            out=baseline
            if refresh:
                require(spec['config']==sha256(source).hexdigest(),'旧登记不匹配，不改绑定')
                spec['config']=sha256(out).hexdigest()
    elif source==enc(transition(base,base,{},before)).encode():
        out=original
    else:
        out=enc(result).encode()
    apply(r/'user',source,out)
    if refresh:
        import secrets
        tmp=r/('bind-'+secrets.token_hex(6))
        with tmp.open('x') as f:os.fchmod(f.fileno(),0o600);f.write(enc(spec))
        os.replace(tmp,binding)
