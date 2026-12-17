"""双模拟实操的子进程入口，沿用原先的离线回答逻辑。"""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parent))
from 场次 import LEAD,WORK
from role_pipe import serve

def lead_reply(body):
    from lead import respond
    from adopted import TEAM,SOLO
    messages=body['messages']
    rule=messages[0]['content'].splitlines()[-1]
    assert rule in ['已采用的任务分配规则：'+x for x in (TEAM,SOLO)]
    card=json.loads(messages[1]['content'])
    card['receipts']=[json.loads(m['content']) for m in messages if m['role']=='tool']
    if rule.endswith(SOLO):
        assert not card['receipts'] and 'tools' not in body
        a,b=[x['text'].split('：',1)[1] for x in card['rows']]
        return dict(role='assistant',content=f'建议改成“{a}”。\n“{b}”把预计写成了保证。')
    return respond(dict(card,enabled=True))

def worker_reply(body):
    import fixture_worker
    msg,=body['messages']
    assert msg['role']=='user' and 'tools' not in body
    return dict(role='assistant',content=fixture_worker.respond(msg['content']))

if __name__=='__main__':
    role=sys.argv[1]
    model,respond={'lead':(LEAD,lead_reply),'worker':(WORK,worker_reply)}[role]
    with open(role+'.jsonl','x',encoding='utf-8') as sink:
        serve(role,model,respond,sink,sys.stdin,sys.stdout)
