"""Only the minimum authorized context, and paired tool results from this turn."""
import copy,re
from native import enc,require,parse,permitted_task
from 场次 import BRIEF,LEAD,DIRECT,LOOKUP
from actions import checked

# Bound the data exposed to the lead. Never produce the answer or initiate a tool here.
def context(proof,rows):
    prompt=proof['text'].splitlines()[0].strip()
    if permitted_task(proof) and rows:return 'task'
    if any(c in prompt for c in "“「『\"‘'"):return 'single'
    if proof['turn']==proof['source']:
        return 'local' if re.search('整理|分组|归类|分类|标题',prompt) else 'single'
    if len(proof['text'].splitlines())!=1 or re.search(
            '窗口|别处|上个聊天|另[一外个]|别的|其中一|两[个种]|两个版本|合在一起|其[他它].{0,3}(?:窗|聊天|项目|对话)|跨窗|[甲乙]窗|项目|哪个|某个|某一|'
            '第.{1,4}[版份稿条]|上上|之前那|两[版本份条]|前两|那一?[份版]|或是|或者|重核|重新核|'
            '新材料|补充|事实|核实|改成保证|换成|改为|传给|发给|重做|报价|旧版|前一个窗',prompt):
        return 'single'
    if rows and re.search('整理|分组|归类|分类',prompt) and re.search('自己|独自|别派|不要派|不外发',prompt):
        return 'local'
    no_read=re.search('(?:不用|不必|别|不要|无需|不看|不查|不想).{0,8}(?:原话|原答|原件|原单|回执|证据|查|看)',prompt)
    if not no_read and re.search('原始答复|原答|帮手.{0,6}(原话|说|回复|证据|依据)|原件|原单|回执|查.{0,10}(证据|依据)|看看.{0,5}证据',prompt):
        return 'lookup'
    if re.search('顺序|调换|对调|前面|提前|放前|先.{0,6}(理由|依据|为什么|原因|建议|结论)|缩减|短[点些一了]|写短|缩短|简短|精简|压缩|简洁|口语|像.{0,5}聊天|通俗|自然[点些一]|说人话|改写|润色',prompt):
        return 'edit'
    return 'single'

def request(prompt,rows,history,wire,*,mode='task',previous=None,reference=None):
    card=dict(prompt=prompt,rows=rows if mode in ('task','local') else [])
    if mode=='edit' and previous:card['previous']=previous
    if mode=='lookup' and reference:card['reference']=reference
    brief=BRIEF if mode=='task' else LOOKUP if 'reference' in card else DIRECT
    messages=[dict(role='system',content=brief),dict(role='user',content=enc(card))]
    actions=checked(history)
    for msg,result in history:
        call,=msg['tool_calls']
        messages.extend([msg,dict(role='tool',tool_call_id=call['id'],content=enc(result))])
    body=dict(model=LEAD,messages=messages,stream=False,max_tokens=4096)
    if 'reference' in card and not history:
        tool,=[copy.deepcopy(t) for t in wire if t['function']['name']=='beaver_team_steps']
        fn=tool['function'];fn['description']='仅查询本窗指定原件一次，不派单、不写入。'
        for k,v in dict(reference,action='read',step='',receipt='',evidence='').items():
            fn['parameters']['properties'][k]['enum']=[v]
        body.update(tools=[tool],tool_choice='auto')
    elif mode=='task' and not actions.intersection({'deliver','read'}):
        tools=copy.deepcopy([t for t in wire if not actions or t['function']['name']!='beaver_team_guide'])
        for t in tools:
            if t['function']['name']=='beaver_team_guide':t['function']['description']='需要协作时查一次当前分工和计划。'
        body.update(tools=tools,tool_choice='auto')
    return body

def guard(msg,history,body):
    if not msg.get('tool_calls'):
        if 'reference' in parse(body['messages'][1]['content']):
            require(len(history)==1 and history[0][1].get('action')=='read','尚未读到原单')
            result=history[0][1]
            quoted=[result[k] for k in ('original','evidence') if k in result]
            require(result.get('delivered') is True and len(quoted)==1 and quoted[0]
                    and msg.get('content')==quoted[0],'查件答复与原件不符')
        return
    checked(history,msg)
    call,=msg['tool_calls'];fn=call['function']
    tool=next((t['function'] for t in body.get('tools',[]) if t['function']['name']==fn['name']),None)
    require(tool,'本轮工具已关闭')
    args=parse(fn['arguments'])
    for k,spec in tool['parameters']['properties'].items():
        if 'enum' in spec:require(args.get(k) in spec['enum'],'不在本轮原件范围')

    if args.get('action')=='deliver':
        require(history and history[-1][1].get('action')=='accept','交付前须验收')
        msg,accepted=history[-1]
        approved=parse(msg['tool_calls'][0]['function']['arguments'])
        require(approved['action']=='accept' and approved['step']=='single'
                and approved['plan']==args['plan'] and approved['rev']==args['rev']
                and approved['receipt'] and approved['receipt']==accepted.get('receipt')
                and accepted.get('phase')=='已验收','缺少同单有效验收')
        require(args['step'] in ('',approved['step']) and args['receipt'] in ('',approved['receipt']),
                '交付所带的步骤或回执不属于本次验收')
