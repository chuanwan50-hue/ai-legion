"""只处理已核实的隔离配置。提示不含用户正文、模型凭据、任务号或目录。"""
import re
from native import digest,parse,require
from 样本 import QUESTION,lookup
from visible import final_text
from 场次 import LEAD
import lead

PERM={'steps_deny':'执行与查件权限已从允许改为禁止','steps_ask':'执行与查件改为每次询问',
      'guide_deny':'查看分工的权限已从允许改为禁止','guide_ask':'查看分工改为每次询问'}
RULE={'nosend':'个人规则文件“自用说明.md”已禁止这个项目发送材料',
      'unknown':'个人规则文件“自用说明.md”有新内容，工坊无法判断它允许哪些操作',
      'format':'“书架格式.md”有新内容，工坊无法判断它允许哪些操作'}
def notice(codes,shelf):
    details='，'.join(PERM.get(k) or RULE[k] for k in codes)
    unclear=bool({'unknown','format'}&set(codes))
    available='核对前也不调用个人工具。' if unclear else '仍可在本机改句'+('、查书架' if shelf else '')+'。'
    where=[]
    if any(k in PERM for k in codes):where.append(' OpenCode 中的工坊权限')
    if any(k in RULE for k in codes):where.append('上面的规则文件')
    return (details+'。工坊暂停派单和查件，保留已有工单。'+available+
            '要恢复协作，请核对'+'和'.join(where)+'，确认允许后重开原聊天，再提出请求。')

def local(svc,proof,current,m,x):
    sid=proof['sid'];turn=proof['turn'];text=proof['text']
    codes=svc.hold
    shelf=any(t['function']['name']=='shelf_lookup' for t in x.get('tools',[]))
    understood=not {'unknown','format'}.intersection(codes)
    require(current.setdefault('instance',(m['hostPid'],m['instance']))==(m['hostPid'],m['instance']),'宿主变化')
    if understood and shelf and text==QUESTION:
        # 仅把当前这一句和空参数交入本地样本，绝不带原单材料。
        msg=lookup(current,{'source':None,'text':text},m['system'][0])
        svc.log('shelf_local',sid=sid,turn=turn,done=current['ended'])
        if not current['ended']:return msg
        label='local_only'
    elif understood and re.fullmatch('请把“[^”\\n]{1,100}”改口语一点。',text):
        msg=lead.respond(dict(prompt=text,local=True,enabled=False,rows=[],receipts=[]))
        require(not msg.get('tool_calls') and msg.get('content'),'仅限本机改句')
        label='local_only'
    else:
        reply=notice(codes,shelf)
        if text.strip()=='继续' and understood:
            reply='仍按你的限制暂停协作。“继续”不会打开权限，也不会重发工单。你可以直接把要改的句子发在这里。'
        msg=dict(role='assistant',content=reply)
        label='hold_notice'
    current['ended']=True
    svc.log(label,code=','.join(codes),sid=sid,turn=turn,source=proof['source'],question=digest(text),answer=digest(msg['content']))
    return msg

def original_parent(r,proof,us,ms,parts):
    # 只有发生冲突期间由本机明确答过的无交接回合才可跨过。
    ids=list(us);source=proof['source']
    require(source and source==ids[0] and len(ids)>2 and proof['text']=='给我看看帮手的原话。','请在原聊天明确查原话')
    with (r/'events.jsonl').open() as f:
        history=[parse(line) for line in f if line.strip()]
    for turn in ids[1:-1]:
        rejected=[x for x in history if x['event']=='deny' and x['sid']==proof['sid'] and x['turn']==turn]
        if rejected:
            item,=rejected
            call,=[v for i,v in parts if ms[i].get('parentID')==turn and v['type']=='tool']
            require(us[turn]=='给我看看帮手的原话。' and call['callID']==item['cid'] and call['tool']=='beaver_team_steps'
                    and call['state']['input']['action']=='read' and call['state']['status']=='error'
                    and call['state']['error']=='The user rejected permission to use this specific tool call.','拒绝查件记录不符')
            continue
        matches=[x for x in history if x['event'] in ('hold_notice','local_only') and x['sid']==proof['sid'] and x['turn']==turn]
        require(len(matches)==1,'中间回合未核实')
        item=matches[0]
        require(item['source']==source and item['question']==digest(us[turn]) and item['answer']==digest(final_text(ms,parts,turn,LEAD)),'中间回合正文不符')
    return source
