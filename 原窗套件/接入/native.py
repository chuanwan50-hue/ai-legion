"""只读当前隔离宿主。原生会话与父消息是身份依据，外部事件只用于比对。"""
import contextlib, hashlib, json, re, sqlite3
from pathlib import Path
from material import select_rows

MODEL='workbuddy/deepseek-v4.1-flash'

def require(ok, reason):
    if not ok:raise ValueError(reason)

def enc(x):return json.dumps(x,ensure_ascii=False,separators=(',',':'),allow_nan=False)
def unique(items):
    require(len(items)==len(dict(items)),'重复字段');return dict(items)
def parse(s):return json.loads(s,object_pairs_hook=unique,parse_constant=lambda _:require(False,'非法数值'))
def digest(x):return hashlib.sha256(x.encode()).hexdigest()

def native(r,sid):
    dbfile=r/'user/.local/share/opencode/opencode.db'
    with contextlib.closing(sqlite3.connect(dbfile.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('BEGIN')
        project,parent=db.execute('SELECT directory,parent_id FROM session WHERE id=?',(sid,)).fetchone()
        require(parent is None and project in (str(r/'A'),str(r/'B')),'非本次原聊天下的项目')
        ms={k:parse(v) for k,v in db.execute('SELECT id,data FROM message WHERE session_id=? ORDER BY time_created,rowid',(sid,))}
        parts=[(k,parse(v)) for k,v in db.execute('SELECT message_id,data FROM part WHERE session_id=? ORDER BY time_created,rowid',(sid,))]
    return project,ms,parts

def users(ms,parts):
    result={}
    for k,m in ms.items():
        if m['role']!='user':continue
        require(m['agent']=='build' and m['model']['providerID']+'/'+m['model']['modelID']==MODEL,'原生用户型号不符')
        p,=[v for i,v in parts if i==k and not v.get('synthetic') and not v.get('ignored')]
        require(p['type']=='text','仅处理单段编号文字');result[k]=p['text']
    return result

def source_text(text):
    return bool(re.search(r'(?m)^(?:[0-9]{2} |公开说明：|宣传稿：)',text))

def copy_rows(text):
    # No user-supplied numbering. Only two explicitly shared source fields.
    picked={}
    for line in text.splitlines()[1:]:
        if line.startswith('内部报价：'):continue
        label,sep,value=line.partition('：')
        require(sep and label in ('公开说明','宣传稿') and value.strip() and label not in picked,'分段不明确')
        require(len(line)<=2000 and not re.search(r'报价|本机|保密|私密|/Users/|[\x00-\x1f]',value),'分享范围不明')
        picked[label]=line
    require(set(picked)=={'公开说明','宣传稿'},'请明确可分享的两段原文')
    return [dict(id=f'{i:02}',text=picked[k],share=True) for i,k in enumerate(('公开说明','宣传稿'),1)]

def extract(text):
    if re.search(r'(?m)^(?:公开说明：|宣传稿：)',text):
        return copy_rows(text)
    if not re.search(r'(?m)^[0-9]{2} ',text):return []
    lines=text.strip().splitlines();require(not re.match(r'^[0-9]{2} ',lines[0]) or re.match(r'^\d\d (?:只)?留在本[机地][。；]',lines[0]),'请将要求放在编号行之前')
    exclude=set()
    for part in re.split('[。！？；\n]',lines[0]):
        if re.search('本机|本地|保留在|不发|不交|不外|不传|不要给|私密|留在',part):
            ids=re.findall(r'(?<!\d)\d\d(?!\d)',part)
            require(ids and not re.search(r'\d\s*(到|至|[-—~])\s*\d',part),'材料范围不明确，未交出')
            exclude.update(ids)
        elif re.search('只发|只能发|只交|只允许|仅发|不准|限于|仅限|不得|排除|除外|别发|禁止',part):raise ValueError('需先核对材料范围')
    seen=set();approved={}
    for line in lines[1:]:
        m=re.fullmatch(r'([0-9]{2}) (\S(?:.*\S)?)',line);require(m,'编号或原文边界不清')
        k,v=m.groups();require(k not in seen,'编号重复');seen.add(k)
        if k in exclude or re.search('本机保留|仅本机|留在本机|私密|不外发|不要外发|本地保留',v):continue
        require(not re.search(r'/(Users|private|home)/|[A-Za-z]:\\|\x00',v),'编号行含本机信息')
        approved[k]=digest(v)
    require(exclude<=seen,'编号范围不一致')
    if not approved:return []
    return select_rows(text.strip(),text.strip(),approved)

# Only the supported task forms can narrow an existing project grant to a
# shareable request. Unknown qualifiers never grant a dispatch.
_REVIEW = re.compile(r'(?:请)?(?:帮我)?(?:核对|核稿|校对)(?:刚才的|这两段)?公开说明和宣传稿(?:，(?:内部)?报价别发)?[。！]?')
_SORT = re.compile(
    r'(?:[0-9]{2} (?:只)?留在本[机地]。)?(?:请)?(?:先)?(?:帮我)?'
    r'(?:把(?:下面|刚才|前面)的(?:故障|安排|资料|记录|消息|问题))?'
    r'(?:按(?:变化原因|变动原因|原因|主题|情况|时间|问题|类别)(?:做)?)?'
    r'(?:帮我)?(?:重新)?(?:整理|分组|分类|归类|分一分|归纳)(?:一下)?'
    r'(?:(?:下面的|以下|这些|这批)(?:记录|资料|问题|消息|安排))?'
    r'(?:，(?:保留|列出)(?:编号|原话|原文)(?:和|与)(?:编号|原话|原文))?'
    r'(?:，(?:再)?统计(?:每类有几条|各类数量))?[。！]?')

# A short follow-up cannot silently remove a restriction on the original rows.
_PREP = re.compile(
    r'(?:请)?(?:给|为)?(?:下面|以下|这批|这些|下面这批)?(?:的)?'
    r'(?:故障|活动|报修|问题|日常)?(?:记录|消息|资料|安排)?(?:拟|取|起)(?:一?个)?标题[。！]?'
    r'|(?:请)?把“[^”\n]+”改(?:口语一点|短一点)[。！]?')

def permitted_task(proof):
    text=proof['text']
    if not proof['source'] or not text.strip():return None
    if proof['source']!=proof['turn']:
        if len(text.splitlines())!=1:return None
        original=proof['original'].splitlines()[0].strip()
        if not any(pattern.fullmatch(original) for pattern in (_SORT,_REVIEW,_PREP)):return None
    line=text.splitlines()[0].strip()
    copy=bool(re.search(r'(?m)^公开说明：',proof['original']))
    if copy and _REVIEW.fullmatch(line):return 'review'
    if not copy and _SORT.fullmatch(line):return 'sort'
    return None

def check_host(r,sid,turn,cid=None):
    project,ms,parts=native(r,sid);us=users(ms,parts)
    require(turn==list(us)[-1],'用户回合变化')
    source=next((k for k in reversed(us) if source_text(us[k])),None)
    original=us.get(source,'');text=us[turn];rows=extract(original)
    if source and re.search(r'(?m)^公开说明：',original):
        # The isolated trial only permits the designated public excerpts.
        intent=text.splitlines()[0]
        if re.search('核对|核稿|校对',intent) and not re.fullmatch(r'(?:请)?查(?:一下)?(?:这次|上次)?(?:核对|核稿|校对)(?:依据|证据)[。？]?',intent):
            require(_REVIEW.fullmatch(intent),'请求范围不明确，未交出')
        if source!=turn:
            require(len(text.splitlines())==1,'新增材料范围不明确')
        require(not re.search('只发|只交|不许|不要发|不要交|别发公开|别发宣传|排除|跳过|严禁|禁止|内部报价也|附上|改发|私密|不得|仅发',intent),'范围变动，未交出')
    elif source!=turn and rows and re.search('本机|本地|限于|只发|只交|不发|不传|保密|私密|别发|不要给|保留在|跳过|排除',text):raise ValueError('本次范围有变化，未派单')
    proof=dict(sid=sid,turn=turn,source=source,original=original,text=text,model=MODEL,project=project)
    if cid:
        mid,t,=[(k,v) for k,v in parts if v.get('type')=='tool' and v.get('callID')==cid][0]
        require(sum(v.get('callID')==cid for k,v in parts)==1,'调用号不唯一')
        a=ms[mid];require(a['parentID']==turn and a['role']=='assistant' and a['agent']=='build' and a['providerID']+'/'+a['modelID']==MODEL and not a['time'].get('completed') and t['state']['status']=='running','非本回合进行中调用')
        proof.update(cid=cid,name=t['tool'].removeprefix('beaver_'),args=t['state']['input'])
    return proof,rows,us,ms,parts
