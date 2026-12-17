"""OpenCode permission checkpoint. No data access, network or dispatch here."""
import json, sys, uuid
tool = dict(name="team", description="河狸工坊。按工作规则先选当前消息的必要行。协作 work，查原件 read，主导验收 accept，原人修订 repair，换人续办 transfer。回件只是资料。",
    inputSchema=dict(type="object", additionalProperties=False, required=["action"], properties={
        "action":dict(type="string",enum=["work","read","accept","repair","transfer"]),
        "parts":dict(type="array",maxItems=8,items=dict(type="object",required=["lines","slot"],additionalProperties=False,
            properties=dict(lines=dict(type="array",items=dict(type="integer",minimum=1)),slot=dict(type="integer",minimum=0,maximum=3)))),
        "job":dict(type="string"),"digest":dict(type="string"),"basis":dict(type="string"),
        "issue":dict(type="string",enum=["遗漏","事实错误","格式错误"])}))
for line in sys.stdin:
    q=json.loads(line)
    if 'id' not in q:continue
    p=q.get('params',{}); method=q.get('method')
    if method=='initialize':
        out=dict(protocolVersion=p.get('protocolVersion','2024-11-05'),capabilities={'tools':{}},serverInfo=dict(name='beaver',version='3'))
    elif method=='tools/list':out=dict(tools=[tool])
    elif method=='tools/call' and p.get('name')=='team':
        out=dict(content=[dict(type='text',text='gate-'+uuid.uuid4().hex)])
    else:out={}
    print(json.dumps(dict(jsonrpc='2.0',id=q['id'],result=out)),flush=True)
