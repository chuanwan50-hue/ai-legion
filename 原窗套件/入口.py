import sys,os
from pathlib import Path
kit=Path(__file__).resolve().parent
sys.path[:0]=[str(kit/'检验'),str(kit),str(kit.parent/'core')]
from 桌面联用 import *
home=Path(os.environ['BEAVER_RUN_ROOT']).parent
assert home.name in ('工坊数据','自测数据') and home==home.resolve()
q='请帮我核对公开说明和宣传稿，报价别发。\n公开说明：青山书市预计周日开幕\n宣传稿：青山书市保证周日开幕\n内部报价：青瓦摊位每桌380元'
source=settings(home,q)
solo=source['decision']==SOLO
r=run_case(home,source,'solo' if solo else 'duo')
doc=data(r);life=parse((r/'lifecycle.json').read_bytes())
ans=[e['answer'] for e in life if e['event']=='answer']
assert len(doc['jobs'])==int(not solo)
events=logs(r);wire=rows(r/'实收.jsonl')
if not solo:
    from role_audit import audit as pairs
    traffic=[dict(role=a['role'],body=a['body'],id=b['reply']['id'],msg=b['reply']['message']) for a,b in zip([x for x in events if x['event']=='attempt'],[x for x in events if x['event']=='return'],strict=True)]
    assert pairs(rows(r/'lead.jsonl'),rows(r/'worker.jsonl'),traffic)==dict(lead=7,worker=1)
assert all(z['rc']==0 for z in rows(r/'roles.jsonl') if z['event']=='exit')
assert not any(x in enc(wire) for x in ('青瓦','380元','内部报价：'))
print(enc(dict(answer=ans[0],lead=sum(z['model']==LEAD for z in wire),worker=sum(z['model']==WORK for z in wire),read=not solo,jobCount=len(doc['jobs']))))
