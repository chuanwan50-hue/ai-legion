"""Private, per-chat evidence. No requests or background observation."""
import hashlib
import json
import re


def book_key(book):
    return hashlib.sha256(json.dumps(book, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def prior(db, owner):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='beaver'").fetchone():
        return []
    return [json.loads(row[0]) for row in db.execute(
        "SELECT body FROM beaver WHERE json_extract(body,'$.owner')=? ORDER BY rowid DESC LIMIT 100", (owner,))]


def before(db, owner, text, team, grant):
    records=prior(db,owner)
    opened=[r['id'] for r in records if r.get('status') in ('pending','unknown','held')]
    short=[r['id'] for r in records if r.get('status') in ('received','accepted','manual')][:6]
    notes=[]
    if opened:
        notes.append('有在途或结果未明的原单，涉及同一事项先查：'+'、'.join(opened[:4]))
    if short:
        notes.append('本聊天最近可查工单（不自动转交）：'+'、'.join(short))
    if re.search('自己做|不派|独做|仅讨论|只讨论|不要发|停下',text):
        notes.append('本轮收窄了操作，按要求独做或停止。')
    elif re.search('分工|分别|并行|帮手|协作|评审|挑刺|核对两|分头',text):
        roles=[k for i,k in enumerate(team['kinds']) if i!=team['r'][0] and team['enabled'][i]
               and team['roles'][i][1] and k in grant['connections']]
        if not team['flags'][1] or grant['used']>=grant['calls']:
            notes.append('不能新派，先核权限和次数。')
        elif not roles:
            notes.append('执行岗未接通，有未覆盖工作时说明缺口。')
        else:
            notes.append('本轮可核对的执行岗：'+'、'.join(roles)+'。先对照在办、已验与本轮要求，只补未覆盖部分。')
    return '\n'.join(notes)


def author_families(db,who,part,material):
    from onboarding import family
    ids=part.get('source_jobs',[])
    if not isinstance(ids,list) or len(ids)>16 or not all(isinstance(i,str) and i for i in ids):
        raise ValueError('请给出本聊天原工单编号')
    found=set()
    exclude=set()
    for job in prior(db,who):
        if job.get('status') not in ('received','accepted','manual','replaced'): continue
        raw=(job.get('reply') or {}).get('text','').strip()
        if not raw or raw not in material: continue
        found.add(job['id'])
        model_family=family(job['model'])
        authors=job.get('authors',[])
        if not model_family or not authors or any(not v or v in ('unknown','other') for v in authors):
            raise ValueError('起草或合并者家族不明，暂不派独立评审')
        exclude.update(authors)
        exclude.add(model_family)
    if not found or set(ids)-found:
        raise ValueError('未核到同窗作者和对应原稿。请带上原单原文，来源不明不能派独立评审。')
    return exclude


def reminder(d,db,who,turn,text):
    """Store at most one unresolved request per chat, without storing its text."""
    if not d.get('coverageHints') or not who or not turn:
        return ''
    plans=d.setdefault('coveragePlans',{})
    key=hashlib.sha256(turn.encode()).hexdigest()
    previous=plans.get(who)
    plans.pop(who,None)
    if re.search('不派|不要派|独做|别发|仅讨论|只讨论|停止|停下|先不|撤回|取消|无需|不要发|不要.*协作',text):
        return ''
    warning=''
    if previous and previous!=key:
        warning='上次明确要求协作，但本聊天没查到对应派单。先核是否已独做、取消或另行完成，不要据此补发。'
    if re.search('请.{0,8}(分头|派给|找.{0,5}帮手|派单|派活|独立评审|并行核对)|让.{0,8}帮手',text):
        if not any(j.get('turn')==turn for j in prior(db,who)):
            plans[who]=key
    elif previous==key:
        plans[who]=previous
    while len(plans)>128:
        plans.pop(next(iter(plans)))
    return warning
