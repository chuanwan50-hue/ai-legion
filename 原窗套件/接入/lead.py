"""本机离线替身。只接收核准的文字、行和当轮工具回执，不读取宿主或工单库。"""
import collections, json, re, uuid

CATEGORIES = {
    '时间调整':'改期|延期|推迟|提前|延后|改到|改至|延时|时间变|调到|晚点',
    '地点调整':'换到|地点|换场|换教室|改在|转到|移到|搬到|迁到|场地调整',
    '取消':'取消|不参加|退订|撤销|停办',
    '网络':'网络|网速|断网|无线|路由器|掉线|无法联网|网线|wi-?fi',
    '供电':'插座|断电|供电|电源|开关|电闸|跳闸|灯泡|照明|漏电',
    '供水':'水管|漏水|水龙头|停水|排水|水压|积水|下水道',
    '温控':'温度|空调|暖气|制冷|制热|太热|太冷',
    '影音':'投影|麦克风|音响|话筒|音箱|屏幕|耳机|显示器',
    '门窗':'门锁|窗户|玻璃|关不上|门把手|钥匙',
    '配送':'物流|派送|快递|配送|发货|到货|包裹|运费',
    '退款':'退款|退钱|退货|售后|赔偿|换货',
    '商品':'尺码|褪色|掉色|做工|尺寸|大小|质量',
    '包装':'包装|纸箱|破损|封口|杯盖',
    '服务':'态度|客服|服务|店员|排队|等待|叫号',
    '环境':'卫生|清洁|垃圾|噪音|太吵|停车|座位',
}

def classify(text):
    explicit=re.match(r'^[【\[]([^】\]]{1,12})[】\]]',text)
    if explicit:return explicit[1]
    return next((k for k,v in CATEGORIES.items() if re.search(v,text,re.I)), '其他')

def receive(rows):
    return [dict(id=x['id'],text=classify(x['text'])+' · '+x['text']) for x in rows]

def intent(prompt):
    if re.search(
        r'自己(?:做|处理|整理|来|分类|归类|分组|归纳|汇总|统计|核对|核稿|校对|写|改|完成)'
        r'|(?:不|不要|不用|别|不必|无需|先别|先不)(?:找帮手|用帮手|请帮手|叫帮手|要帮手|帮手|派单|派(?!送)|交给|外发|外派|交接|分工|转发)'
        r'|独自|单独(?:做|处理|整理)'
        r'|不要整理|取消整理|不必整理|先别|先不|不分类|别分类|不要分类',
        prompt,
    ):return 'solo'
    if re.search('核对|核稿|校对',prompt):return 'review'
    if re.search('标题|取名|起名|拟个题',prompt):return 'title'
    if re.search('(?:结论|理由).{0,5}(前|先)|先.{0,4}(结论|总结|结果)|汇总放前',prompt):return 'summary'
    if re.search('取回|查回|再看|上次结果|原单',prompt):return 'read'
    if re.search('分类|归类|整理|归到|分组|分一分|归纳|按.{1,10}分|统计|汇总|分成',prompt):return 'sort'
    return 'solo'

def describe(rows,first,original):
    groups=collections.defaultdict(list)
    for row in rows:
        text=original[row['id']];category=row['text'].removesuffix(' · '+text);groups[category].append(row['id']+' '+text)
    stats=sorted(groups,key=lambda k:(-len(groups[k]),k))
    counts='、'.join(f'{k} {len(groups[k])} 条' for k in stats)
    head=f'共 {len(rows)} 条，'+counts+'。'
    detail='\n\n'.join('【'+k+'】\n'+'\n'.join(groups[k]) for k in stats)
    return head+'\n\n'+detail if first else detail+'\n\n'+head

def review_text(source,answer,first):
    # Fixture only. Check the quotation and the change in certainty from the source.
    if set(source)!={'01','02'} or len(answer)!=2:raise ValueError('原文或回件缺失')
    original=source['01'].removeprefix('公开说明：')
    draft=source['02'].removeprefix('宣传稿：')
    if '预计' not in original or '保证' not in draft or original.replace('预计','保证')!=draft:
        raise ValueError('当前离线示例不能确定差异')
    actual={v['id']:v['text'] for v in answer}
    if actual!={'01':original,'02':'承诺过强｜'+draft}:raise ValueError('回件把预计写成了保证或依据不符')
    why='依据是“'+original+'”，不能写成“'+draft+'”。'
    edit='建议改成“'+original+'”。'
    return why+'\n'+edit if first else edit+'\n'+why

_QUOTE_RE=re.compile(r'“[^”\n]*”|「[^」\n]*」|『[^』\n]*』|"[^"\n]*"|‘[^’\n]*’')
_NEG_PREFIX_RE=re.compile(r'(?:不要|不用|不必|无需|先别|先不|别)(?:改得|说得|写得|那么|这么|[把将再给先也就太]){0,3}$')
_NEG_EVIDENCE_RE=re.compile(
    r'(?:不用|不要|别|不必|无需|先别|先不|不需|不用再|别再).{0,4}(?:查|看|调|调取|调出|取回|翻|核查|核实|要|找).{0,4}(?:原话|原答|证据|原件|原文|回件|回执|记录|依据)'
    r'|不需要.{0,4}(?:原话|原答|证据|原件|原文)'
)
_EVIDENCE_RE=re.compile(
    r'(?:帮手|助手|对方|工人)的?.{0,4}(?:原话|原答|原始回答|原始答复|原始回复|原始回件|怎么说|怎么答|怎么回|说了什么|回了什么)'
    r'|(?:查|看|看看|核查|核实|调|调取|调出|取回|给出|出示|提供|发给|发我|发来|发一下|贴出|贴一下|拿出|亮出|要看|想要看|给我看).{0,6}(?:原话|原答|原始回答|原始答复|原始回复|原始回件|原回件|证据|原件|原文|原始依据|原始记录|原回执|回执)'
    r'|(?:原话|原答|原始回答|原始答复|原始回复|原始回件|原回件|证据|原件|原始证据|原始记录|原回执).{0,4}(?:发|给|看|查|调|拿|贴|是啥|是什么|在哪|给我|发我|发来)'
    r'|(?<!保留)(?<!保护)(?<!不动)(?<!照抄)(?<!别改)(?<!不改)(?:原答|原始回答|原始答复|原始回复|原始回件|原回件|原始证据|查证据)'
)
_REASON_FIRST_RE=re.compile(
    r'(?:理由|原因|依据|为什么|为何).{0,6}(?:放|摆|挪|移|调|排|写|说|讲)?在?(?:前|先|头|开头|前面|第一)'
    r'|先(?:说|讲|写|列|放|给|看).{0,4}(?:理由|原因|依据|为什么|为何)'
    r'|(?:建议|结论|改法|修改).{0,6}(?:放|摆|挪|移|调|排|写|说|讲)?在?(?:后|后面|第二|末尾)'
    r'|后(?:说|讲|写|给).{0,4}(?:建议|结论|改法|修改)'
)
_ADVICE_FIRST_RE=re.compile(
    r'(?:建议|结论|改法|修改|结果|方案).{0,6}(?:放|摆|挪|移|调|排|写|说|讲)?在?(?:前|先|头|开头|前面|第一)'
    r'|先(?:说|讲|写|列|放|给|看).{0,4}(?:建议|结论|改法|修改|结果|方案|怎么改)'
    r'|(?:理由|原因|依据|为什么|为何).{0,6}(?:放|摆|挪|移|调|排|写|说|讲)?在?(?:后|后面|第二|末尾)'
    r'|后(?:说|讲|写|给).{0,4}(?:理由|原因|依据|为什么|为何)'
)
_SWAP_RE=re.compile(r'对调|调换|互换|交换|倒过来|换个顺序|顺序换一下|两行换|反过来')
_SHORTEN_RE=re.compile(r'精简|简洁|简短|简练|紧凑|缩减|压缩|精炼|缩短|短一点|短一些|短些|少说点|少写点|再短|删掉?点?(?:废话|赘词|多余)|去(?:掉)?(?:废话|赘词|多余)|言简意赅|更短|太长|啰嗦|啰唆')
_CASUAL_RE=re.compile(r'口语|平常聊天|像聊天|聊天一样|大白话|白话|通俗|接地气|自然一点|自然些|别那么书面|不要那么书面|别太书面|不要太书面|去书面|不那么正式|别太正式|随意一点|随意些|像说话|像人话|顺口')
_KEEP_RE=re.compile(r'^(?:不用改了?|不要改了?|别改了?|先不动|保持原样|就这样|不用动了?)[。！!]?$')
_REWRITE_HINT_RE=re.compile(r'这版|上版|上一版|再改|改一下|改改|调整一下|换个写法')
_OLD_SUMMARY_ONLY_RE=re.compile(r'结论|总结|结果|汇总')
_NEW_ORDER_HINT_RE=re.compile(r'理由|原因|依据|为什么|为何|建议|改法|修改')
_REASON_LINE_RE=re.compile(r'依据|理由|原因|因为|由于|鉴于|根据|^(?:据|因)(?=[：:]?\s*\x00Q)|原本|本来|原话|原文|不能|不得|不可|不宜|勿写|别写|别说|并非|不是')
_ADVICE_LINE_RE=re.compile(r'建议|改成|改为|改用|改回|修改为|修改成|调整为|调整成|替换|换成|最好(?:用|改|换|还是)|不如(?:用|改|换)|还是(?:用|改|换)|请(?:改|换|用|调整|修改)|可改|可用|推荐')

_SHORTEN_L1=(
    (r'(?:其实|事实上|实际上|总的来说|总体来说|总体而言|总而言之|换句话说|也就是说|简单来说|老实说|说白了|需要注意的是|值得注意的是|顺便说一下|顺便提一句|就是说|这边|的话)[，,]?',''),
    (r'原本写的是|本来写的是','原本'),
    (r'因为写的是|因为原本是','因为'),
    (r'按原文写的是','按原文'),
    (r'原文写的是','原文'),
    (r'(依据|原因|理由|根据)是',r'\1'),
    (r'(依据|原因|理由|根据)[：:](?=\s*\x00Q)',r'\1'),
    (r'本来是','原本'),
    (r'因为是','因为'),
    (r'(不能|不得|不可|不宜|不要)写成',r'\1写'),
    (r'可别写成|可别写|别写成','别写'),
    (r'(不能|别)说成',r'\1说'),
    (r'建议(?:修改为|修改成|调整为|调整成|替换成|替换为|改成|改为|换成|改回)','建议用'),
    (r'建议还是','建议'),
    (r'最好还是','最好'),
    (r'最好(?:换成|改成)','最好用'),
    (r'请您及时|请及时|请您|麻烦您|敬请|还请','请'),
    (r'([看改调查换说核试])一下',r'\1'),
    (r'进行|加以|予以',''),
    (r'并且','并'),
    (r'而且','且'),
    (r'所以说','所以'),
    (r'[呢啊呀啦吧嘛呗哦喔]+(?=[。！？，；,!?;\s]|$)',''),
)
_SHORTEN_L2=(
    (r'依据|根据','据'),
    (r'因为|原因|理由','因'),
    (r'建议[用改换]','建议'),
    (r'应当|应该','应'),
    (r'但是','但'),
    (r'因此|所以','故'),
    (r'如果','若'),
    (r'或者','或'),
    (r'并非','非'),
    (r'已经','已'),
    (r'以及','及'),
    (r'修改为|修改成|调整为|调整成|替换成|替换为','改为'),
    (r'改成|改为|换成','改'),
)
_CASUAL_L1=(
    (r'(?:依据|原因|理由|根据)是','因为是'),
    (r'(?:依据|根据)(?=[：:]?\s*\x00Q)[：:]?','因为'),
    (r'(?:原因|理由)[：:]?','因为'),
    (r'^(?:据|因)(?=[：:]?\s*\x00Q)[：:]?','因为'),
    (r'依据|根据','按'),
    (r'(?:不能|不得|不可|不要)写成','别写成'),
    (r'(?:不能|不得|不可|不要)写','别写'),
    (r'不宜写成','最好别写成'),
    (r'不宜写','最好别写'),
    (r'勿','别'),
    (r'并非','并不是'),
    (r'应当','应该'),
    (r'即可','就行'),
    (r'是否','是不是'),
    (r'告知','告诉'),
    (r'随后','接着'),
    (r'此外','另外'),
    (r'因此|(?<![无缘])故','所以'),
    (r'若','要是'),
    (r'但是|(?<![不])但(?![是愿凡])','不过'),
    (r'(?<![并而况尚])且','而且'),
    (r'请及时','记得'),
    (r'请您','麻烦你'),
    (r'查看','看'),
    (r'予以','给'),
    (r'进行','做'),
    (r'修改为|修改成|调整为|调整成|替换成|替换为|改为|改成','换成'),
    (r'建议用(?=\s*\x00Q)','建议还是用'),
    (r'建议改(?=\s*\x00Q)','建议还是改'),
    (r'建议[：:]?(?=\s*\x00Q)','建议还是用'),
)
_CASUAL_L2=(
    (r'因为是','本来写的是'),
    (r'因为(?=\s*\x00Q)','本来是'),
    (r'(?<!可)别写成','可别写成'),
    (r'(?<!可)别写','可别写'),
    (r'建议(换成|改成|用)',r'建议还是\1'),
    (r'不过','就是'),
    (r'所以(?!说)','所以说'),
)

def _mask_quotes(text):
    saved=[]
    def repl(m):
        saved.append(m.group(0))
        return f'\x00Q{len(saved)-1}\x00'
    return _QUOTE_RE.sub(repl,text),saved

def _unmask_quotes(text,saved):
    return re.sub(r'\x00Q(\d+)\x00',lambda m:saved[int(m.group(1))],text)

def _apply_rules(masked,rules):
    out=masked
    for pat,rep in rules:out=re.sub(pat,rep,out,flags=re.M)
    out=re.sub(r'[，,]{2,}','，',out)
    out=re.sub(r'^[，、,]+','',out,flags=re.M)
    return out

def _find_pos_match(pattern,prompt):
    for m in pattern.finditer(prompt):
        if not _NEG_PREFIX_RE.search(prompt[max(0,m.start()-8):m.start()]):return m
    return None

def _wants_evidence(prompt):
    if _NEG_EVIDENCE_RE.search(prompt):return False
    if re.search(r'查.{0,10}(?:核稿|核对|校对)依据',prompt):return True
    m=_EVIDENCE_RE.search(prompt)
    if not m:return False
    if re.search(r'(?:原话|原文).{0,2}(?:改|精简|缩短|口语)',prompt[m.start():m.end()+6]):return False
    return True

def _parse_rewrite_ops(prompt):
    rf=_find_pos_match(_REASON_FIRST_RE,prompt)
    af=_find_pos_match(_ADVICE_FIRST_RE,prompt)
    sw=_find_pos_match(_SWAP_RE,prompt)
    if rf and af:return 'conflict'
    ops=[]
    if rf:ops.append((rf.start(),'reason_first'))
    elif af:ops.append((af.start(),'advice_first'))
    elif sw:ops.append((sw.start(),'swap'))
    sh=_find_pos_match(_SHORTEN_RE,prompt)
    ca=_find_pos_match(_CASUAL_RE,prompt)
    if sh:ops.append((sh.start(),'shorten'))
    if ca:ops.append((ca.start(),'casual'))
    ops.sort(key=lambda x:x[0])
    return [op for _,op in ops]

def _reorder_lines(text,mode):
    raw=text.splitlines()
    idx=[i for i,ln in enumerate(raw) if ln.strip()]
    if len(idx)<2:return None
    items=[raw[i] for i in idx]
    if mode=='swap':
        if len(items)!=2:return None
        ordered=[items[1],items[0]]
    else:
        masked=[_mask_quotes(ln)[0] for ln in items]
        r_flags=[bool(_REASON_LINE_RE.search(s)) for s in masked]
        a_flags=[bool(_ADVICE_LINE_RE.search(s)) for s in masked]
        pure_r=[r and not a for r,a in zip(r_flags,a_flags)]
        pure_a=[a and not r for r,a in zip(r_flags,a_flags)]
        if any(pure_r) and not all(pure_r):is_r=pure_r
        elif any(pure_a) and not all(pure_a):is_r=[not a for a in pure_a]
        elif any(r_flags) and not all(r_flags):is_r=r_flags
        else:return None
        ordered=[ln for ln,f in zip(items,is_r) if (f if mode=='reason_first' else not f)]+[ln for ln,f in zip(items,is_r) if (not f if mode=='reason_first' else f)]
    for pos,ln in zip(idx,ordered):raw[pos]=ln
    return '\n'.join(raw)

def _shorten_text(text):
    masked,saved=_mask_quotes(text)
    out=_apply_rules(masked,_SHORTEN_L1)
    if out==masked:out=_apply_rules(masked,_SHORTEN_L2)
    return _unmask_quotes(out,saved)

def _casual_text(text):
    masked,saved=_mask_quotes(text)
    out=_apply_rules(masked,_CASUAL_L1)
    def add_particle(block,cue,tail):
        lines=[]
        for ln in block.splitlines():
            if re.search(cue,ln) and re.search(r'\x00Q\d+\x00[。！]?$',ln):
                ln=re.sub(r'(\x00Q\d+\x00)([。！]?)$',rf'\1{tail}\2',ln)
            lines.append(ln)
        return '\n'.join(lines)
    out=add_particle(out,r'建议|最好|不如|还是','吧')
    if out==masked:
        out=_apply_rules(masked,_CASUAL_L2)
        out=add_particle(out,r'别写|别说|别换','啦')
        if out==masked:out=add_particle(out,r'建议|最好|不如|还是','吧')
    return _unmask_quotes(out,saved)

def _rewrite_previous(text,prompt):
    if _KEEP_RE.match(prompt.strip()):return text
    ops=_parse_rewrite_ops(prompt)
    if ops=='conflict':return '理由在前和建议在前相互冲突，你想先写哪一项？'
    if not ops:return '还不确定你想怎么改。请说明要调整哪一项，比如：把理由放前面、再精简些，或改成平常聊天一样的口语？'
    out=text
    for kind in ops:
        if kind in ('reason_first','advice_first','swap'):
            moved=_reorder_lines(out,kind)
            if moved is None:return '这两行里分不清哪行是理由、哪行是建议，或缺少对应行，请说明你想把哪一行放在前面？'
            out=moved
        elif kind=='shorten':out=_shorten_text(out)
        elif kind=='casual':out=_casual_text(out)
    return out

def respond(card):
    rows=card['rows'];prompt=card['prompt'];past=card['receipts'];enabled=card.get('enabled',True)
    def answer(text):return dict(role='assistant',content=text)
    def make_call(name,args):
        return dict(role='assistant',tool_calls=[dict(type='function',id='call_'+uuid.uuid4().hex,function=dict(name=name,arguments=json.dumps(args,ensure_ascii=False,separators=(',',':'))))])
    if card.get('all_private'):return answer('这些编号行已全部保留在本机，没有向帮手交接。')
    if past and past[-1].get('action')=='read' and past[-1].get('delivered') is True:
        value=past[-1].get('original') or past[-1].get('evidence')
        if isinstance(value,str) and value:return answer(value)
    has_prev_key='previous' in card
    prev=card.get('previous')
    has_prev=isinstance(prev,str) and bool(prev.strip())
    ref=card.get('reference')
    has_ref=isinstance(ref,dict) and ref.get('plan') not in (None,'') and ref.get('rev') not in (None,'')
    op='solo' if card.get('local') else intent(prompt)
    copying=bool(rows and rows[0]['text'].startswith('公开说明：'))
    if _wants_evidence(prompt) and not (copying and op=='review' and not has_ref and not re.search('帮手|原答|证据',prompt)):
        if any(r.get('action')=='read' for r in past):
            if past[-1].get('action')=='read' and past[-1].get('delivered') is not True:
                return answer('原单还没有已验收的结果，未重复查询。')
            return answer('已查询过原单，但回执中没有可显示的帮手原答，未重复查询。')
        if has_ref:
            if not enabled:return answer('工坊尚未启用或已停用，未查询原单。')
            return make_call('beaver_team_steps',dict(action='read',plan=ref['plan'],rev=ref['rev'],step='',receipt='',evidence=''))
        if has_prev:return answer('当前没有原单引用，无法查询帮手原话或证据，不会把上版正文当成原答。请补充原单引用，或说明如何修改当前正文？')
        return answer('当前没有原单引用，也没有可参考的正文，无法查询帮手原话或证据。请提供原单引用或直接发来内容？')
    if has_prev:return answer(_rewrite_previous(prev,prompt))
    inline_phrase=bool(re.search(r'口语|短一点',prompt) and re.search(r'“([^”]+)”',prompt))
    polite=bool(re.search(r'客气|礼貌|委婉',prompt))
    if not inline_phrase and not polite:
        ops=_parse_rewrite_ops(prompt)
        is_rewrite=(ops=='conflict') or bool(ops) or bool(_REWRITE_HINT_RE.search(prompt))
        old_summary_only=(not has_prev_key and ops==['advice_first'] and _OLD_SUMMARY_ONLY_RE.search(prompt) and not _NEW_ORDER_HINT_RE.search(prompt))
        old_rows_order=(bool(rows) and not has_prev_key and ops in (['reason_first'],['advice_first']) and op=='summary')
        if is_rewrite and not old_summary_only and not old_rows_order:
            return answer('缺少需要修改的正文，请把上版内容发给我，再告诉我怎么改？')
    original={v['id']:v['text'] for v in rows}
    if op=='solo' and re.search('不要整理|取消整理|不必整理|先别整理|先不整理',prompt):
        return answer('已留在本次聊天中，未整理、未派单。')
    if op=='title' or ('标题' in prompt and op=='solo'):
        tags=list(dict.fromkeys(classify(x['text']) for x in rows));return answer('、'.join(tags[:2])+'问题记录' if tags else '事项速记')
    if op=='review' and not copying:return answer('缺少获准的对照原文，未派单。')
    if op=='solo' and ('口语' in prompt or '短一点' in prompt):
        phrase=re.search(r'“([^”]+)”',prompt)
        if phrase and ('口语' in prompt or '短一点' in prompt):
            return answer(phrase[1].replace('请及时','记得').replace('请您','请').replace('查看','看'))
    if copying and op not in ('review','read','summary'):
        return answer('本轮独做，不交出材料。')
    if op=='solo' or not rows or not enabled:
        if rows and op=='sort' and not enabled:return answer('工坊尚未启用或已停用，未交出材料。')
        if '客气' in prompt or '礼貌' in prompt or '委婉' in prompt:
            m=re.search('[“「\"](.*?)[”」\"]',prompt);body=(m[1] if m else prompt).strip('。！').replace('请','');return answer('麻烦您'+body+'，谢谢！')
        if op=='solo' and rows:return answer('本轮由我独立处理，没有派单。\n'+describe(receive(rows),False,original))
        if op in ('summary','read','sort'):return answer('当前没有可用的编号材料，未派单。')
        return answer('已收到。这条消息留在当前聊天中。')
    def call(action,receipt='',evidence=''):
        name='beaver_team_guide' if action=='guide' else 'beaver_team_steps'
        args={} if action=='guide' else dict(action=action,plan=past[0]['plan'],rev=str(past[0]['rev']),step='single' if action in ('run','accept') else '',receipt=receipt,evidence=evidence)
        return make_call(name,args)
    if not past:return call('guide')
    state=past[-1];action=state['action']
    if action=='guide':
        if op=='summary' or op=='read' or state.get('existing'):return call('read')
        if not state['canSend']:return answer('这次不由工坊派单，原工具状态或当前授权不允许交接。')
        return call('run')
    if action=='read':
        if not state['delivered']:return answer('原单还没有已验收的结果，未重复发送。')
        if op=='summary' and state['format']!='summary':return call('summary')
    if action=='run':
        if copying:
            evidence=review_text(original,state['rows'],True)
            if not state['receipt']:raise ValueError('缺原答')
            return call('accept',state['receipt'],evidence)
        actual=state['rows'];expected={v['id']:v['text'] for v in rows};seen=set()
        for v in actual:
            key=v['id'];text=expected.get(key)
            if not text or key in seen or v['text']!=classify(text)+' · '+text:raise ValueError('收件原文、编号或分类不符')
            seen.add(key)
        if seen!=set(expected) or not state['receipt']:raise ValueError('原回执缺行')
        return call('accept',state['receipt'],'已核编号 '+','.join(sorted(seen))+' 的原文和分类，共 '+str(len(seen))+' 条')
    if action in ('accept','summary'):return call('deliver',evidence='已对照公开说明，保留原件的限定词' if copying else '按已验收原单汇总，逐号核对原文和分类')
    if action in ('deliver','read') and state['delivered']:
        if copying:return answer(review_text(original,state['rows'],state['format']=='summary'))
        if sorted(state['rows'],key=lambda x:x['id'])!=sorted(receive(rows),key=lambda x:x['id']):raise ValueError('交付不符')
        return answer(describe(state['rows'],state['format']=='summary',original))
    raise ValueError('本轮不能交付')
