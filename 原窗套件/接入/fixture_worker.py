"""Pure local fixture. No session, extra tools, files or previous turns in the request."""
import json
from lead import receive

def respond(prompt):
    rows=json.loads(prompt.splitlines()[-1])
    if '核对下列公开原文' in prompt:
        assert len(rows)==2
        original,draft=[row['text'].split('：',1)[1] for row in rows]
        # This fixture only flags when a stated estimate becomes a guarantee.
        diff='承诺过强' if '预计' in original and '保证' in draft else '需核对'
        result=[dict(id=rows[0]['id'],text=original),dict(id=rows[1]['id'],text=diff+'｜'+draft)]
    else:
        result=receive(rows)
    return json.dumps(result,ensure_ascii=False)
