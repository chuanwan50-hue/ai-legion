"""Read-only independent verifier for normal family-backend recovery ledger evidence."""
import contextlib, json, sqlite3, sys
from pathlib import Path

def _req(cond: bool, msg: str) -> None:
    if not cond: raise AssertionError(msg)

def _load_jsonl(path: Path, need_event: bool = False) -> list[dict]:
    _req(path.is_file(), f'缺少文件: {path.name}')
    lines = path.read_text(encoding='utf-8').splitlines()
    out = [json.loads(ln) for ln in lines if ln.strip()]
    _req(bool(lines) and len(out) == len(lines) and all(isinstance(x, dict) and (not need_event or isinstance(x.get('event'), str)) for x in out), f'{path.name} 格式异常')
    return out

def _load_team(r: Path) -> dict:
    dbs = [p for p in (r / 'workshop').rglob('legion.sqlite3') if p.is_file()] if (r / 'workshop').is_dir() else []
    _req(len(dbs) == 1, f'legion.sqlite3 数量异常: {len(dbs)}')
    with contextlib.closing(sqlite3.connect(f'{dbs[0].resolve().as_uri()}?mode=ro', uri=True)) as conn:
        row = conn.execute('select body from team where id=1').fetchone()
    _req(isinstance(doc := json.loads(row[0]) if row and isinstance(row[0], str) else None, dict), 'team id=1 缺失')
    return doc

def _rows_dict(val: object) -> dict[str, str]:
    if isinstance(val, dict):
        _req(bool(val) and all(isinstance(k, str) and isinstance(v, str) for k, v in val.items()), 'rows 字典异常')
        return val
    _req(isinstance(val, list) and bool(val) and all(isinstance(x, dict) and set(x) == {'id', 'text'} and isinstance(x['id'], str) and isinstance(x['text'], str) for x in val), 'rows 列表异常')
    _req(len(out := {x['id']: x['text'] for x in val}) == len(val), 'row 重复 id')
    return out

def _tool_action(msg: object, plan_id: str | None = None) -> str | None:
    _req(isinstance(msg, dict), 'msg 非对象')
    if not (tcs := msg.get('tool_calls')): return None
    _req(isinstance(tcs, list) and len(tcs) == 1 and isinstance(tcs[0], dict), 'tool_calls 异常')
    fn = tcs[0].get('function') or {}
    if (name := str(fn.get('name', '')).removeprefix('beaver_')) == 'team_guide': return 'guide'
    _req(name == 'team_steps', f'未允许工具: {name}')
    args = json.loads(fn.get('arguments', '{}'))
    _req((act := args.get('action')) in ('read', 'run', 'accept', 'deliver'), f'未允许动作: {act}')
    if act != 'deliver': _req(args.get('step') == ('single' if act in ('run', 'accept') else ''), f'步骤不符: {act}')
    if plan_id and (act in ('run', 'accept', 'deliver') or args.get('plan')): _req(args.get('plan') == plan_id, '工单计划不符')
    return act

def _split_recv(recv: list[dict], scopes: list[dict]) -> tuple[list[dict], list[dict]]:
    lead_m, work_m = {s.get('lead') for s in scopes if s.get('lead')}, {s.get('worker') for s in scopes if s.get('worker')}
    _req(bool(lead_m) and bool(work_m), 'scope 缺模型名')
    disjoint, lead_q, work_q = lead_m.isdisjoint(work_m), [], []
    for req in recv:
        m, msgs = req.get('model'), req.get('messages')
        _req(m in lead_m or m in work_m, f'实收未知模型: {m}')
        is_w = (m in work_m) if disjoint else (
            'tools' not in req and isinstance(msgs, list) and len(msgs) == 1 and isinstance(msgs[0], dict)
            and msgs[0].get('role') == 'user' and '已采用的任务分配规则：' not in str(msgs[0].get('content', '')))
        (work_q if is_w else lead_q).append(req)
    return lead_q, work_q

def _check_doc(doc: dict) -> tuple[dict, str, dict[str, str], dict]:
    jobs, flows = doc.get('jobs'), doc.get('flows')
    _req(isinstance(jobs, list) and len(jobs) == 1 and isinstance(flows, dict) and len(flows) == 1, '工单或 flow 非唯一')
    job, (plan_id, plan) = jobs[0], next(iter(flows.items()))
    _req(isinstance(job, dict) and isinstance(plan, dict), 'job/plan 非对象')
    rows = _rows_dict(plan.get('rows'))
    _req(bool(job.get('id')) and bool(job.get('receipt')) and job.get('plan') in (None, plan_id), '工单字段异常')
    if 'ids' in job: _req(isinstance(job['ids'], list) and len(job['ids']) == len(rows) and set(job['ids']) == set(rows), 'job.ids 不符')
    acc = (plan.get('accepted') or {}).get('single') or {}
    _req((plan.get('current') or {}).get('single') == job['id'] == acc.get('job') and job['receipt'] == acc.get('receipt') and bool(plan.get('delivered')), '工单状态/receipt 不一致')
    atts = plan.get('attempts')
    _req(isinstance(atts, list) and len(atts) == 1 and isinstance(atts[0], dict) and atts[0].get('state') == 'sent', 'plan.attempts 异常')
    _req(('enabled' not in doc or not doc['enabled']) and all(not doc.get(k) for k in ('pending', 'tickets', 'inflight') if k in doc), 'team 未关闭或有残留队列')
    return job, plan_id, rows, atts[0]

def verify(events: list[dict], recv: list[dict], doc: dict) -> dict:
    """Validate events, received requests, and team snapshot against recovery invariants."""
    job, plan_id, rows, att0 = _check_doc(doc)
    ev = lambda n: [(i, e) for i, e in enumerate(events) if e.get('event') == n]
    scopes, confirms, offs = [e for _, e in ev('scope')], ev('panel_confirm'), ev('panel_off')
    _req(len(scopes) >= 2 and not ev('wire_stop'), '启动不足两次或存在 wire_stop')
    _req(len(confirms) == 1 and len(offs) == 1 and confirms[0][0] < offs[0][0], 'panel_confirm/off 次数或顺序异常')
    (c_idx, pc), (o_idx, po) = confirms[0], offs[0]
    _req(('enabled' not in pc or pc['enabled'] is True) and ('enabled' not in po or po['enabled'] is False), 'panel 开关状态异常')
    _req(all(c_idx < i < o_idx for i, e in enumerate(events) if e.get('event') in {'outbound', 'attempt', 'return', 'response', 'received', 'worker_return'}), '授权窗口外有活动')
    attempts, returns = ev('attempt'), ev('return')
    _req(all(e.get('role') in ('lead', 'worker') for _, e in attempts + returns), '未知角色')
    lead_att, work_att = [x for x in attempts if x[1]['role'] == 'lead'], [x for x in attempts if x[1]['role'] == 'worker']
    lead_ret, work_ret = [x for x in returns if x[1]['role'] == 'lead'], [x for x in returns if x[1]['role'] == 'worker']
    lead_q, work_q = _split_recv(recv, scopes)
    _req(len(work_att) == 1 == len(work_ret) == len(work_q) and len(ev('received')) == 1 == len(ev('worker_return')), 'worker 或回包数量异常')
    (wa_i, wa), (wr_i, wr), wq, (rec_i, rec), (wret_i, wret) = work_att[0], work_ret[0], work_q[0], ev('received')[0], ev('worker_return')[0]
    _req(wa.get('body') == wq and wa.get('seq') == wr.get('seq') and wa.get('sha') == wr.get('bodySha') and wa_i < wr_i < rec_i < wret_i, 'worker 顺序或请求不对齐')
    w_msgs = wq.get('messages')
    _req(isinstance(w_msgs, list) and len(w_msgs) == 1 and isinstance(w_msgs[0], dict) and isinstance(w_msgs[0].get('content'), str) and bool(w_msgs[0]['content'].splitlines()), 'worker 消息异常')
    w_rows, w_rep = json.loads(w_msgs[0]['content'].splitlines()[-1]), wr.get('reply') or {}
    w_ans = (w_rep.get('message') or {}).get('content')
    _req(w_rows == rec.get('rows') and _rows_dict(w_rows) == rows and rec.get('url') == wa.get('route') and rec.get('model') == wa.get('model') and rec.get('echo') == w_rep.get('model'), 'received 不对齐')
    _req(isinstance(w_ans, str) and json.loads(w_ans) == wret.get('rows') and isinstance(wret.get('rows'), list), 'worker 原答不对齐')
    for k, exp in (('receipt', job['receipt']), ('answer', w_ans), ('raw', wret.get('raw')), ('model', w_rep.get('model'))):
        _req((k not in att0 or att0[k] == exp) and (not isinstance(job['receipt'], dict) or k not in job['receipt'] or job['receipt'][k] == exp), f'{k} 不对齐')
    outbounds, responses = ev('outbound'), ev('response')
    _req(len(lead_att) == len(lead_ret) == len(lead_q) == len(outbounds) == len(responses) > 0, 'lead 序列不对齐')
    _req(len(grants := {ob.get('grant') for _, ob in outbounds}) == 1 and bool(grant := next(iter(grants))), 'grant 不唯一')
    _req(('grant' not in pc or pc['grant'] == grant) and ('grant' not in po or po['grant'] == grant), 'panel grant 不一致')
    steps = []
    for pos, ((oi, ob), (la_i, la), (lr_i, lr), (ri, rp), lq) in enumerate(zip(outbounds, lead_att, lead_ret, responses, lead_q)):
        _req(la.get('body') == lq and la.get('seq') == lr.get('seq') and la.get('sha') == lr.get('bodySha') and ob.get('req') == rp.get('req') and oi < la_i < lr_i < ri, 'lead 序列不对齐')
        l_msg = (lr.get('reply') or {}).get('message')
        _req((act := _tool_action(rp.get('msg'), plan_id)) == _tool_action(l_msg, plan_id), 'tool 动作不一致')
        if act is not None:
            _req(rp['msg']['tool_calls'] == l_msg['tool_calls'], 'tool_calls 不一致')
            steps.append((pos, act, oi, ri, ob))
    _req([s[1] for s in steps] == ['guide', 'run', 'accept', 'deliver', 'read'], f'步骤顺序异常: {[s[1] for s in steps]}')
    _req(len(t_keys := {(s[4].get('sid'), s[4].get('turn'), s[4].get('project')) for s in steps[:4]}) == 1, 'task 归属不一致')
    t_sid, t_turn, t_proj = next(iter(t_keys))
    _req(job.get('turn') in (None, t_turn) and job.get('sid') in (None, t_sid) and steps[1][3] < wa_i and wret_i < steps[2][2], 'worker/job 归属或区间异常')
    r_pos, _, _, _, r_ob = steps[4]
    r_sid, r_turn, r_proj = r_ob.get('sid'), r_ob.get('turn'), r_ob.get('project')
    lk_idx = [j for j in range(r_pos + 1, len(responses)) if outbounds[j][1].get('sid') == r_sid and outbounds[j][1].get('turn') == r_turn]
    _req(r_sid == t_sid and r_proj == t_proj and r_turn != t_turn and len(lk_idx) == 1 and _tool_action(responses[lk_idx[0]][1].get('msg')) is None, '查件异常')
    resp_txt, ret_txt = responses[lk_idx[0]][1]['msg'].get('content'), ((lead_ret[lk_idx[0]][1].get('reply') or {}).get('message') or {}).get('content')
    _req(isinstance(resp_txt, str) and isinstance(ret_txt, str), '查件答复缺失')
    inner = resp_txt[8:-4] if resp_txt.startswith('```json\n') and resp_txt.endswith('\n```') else resp_txt
    from hashlib import sha256
    _req(inner==ret_txt==w_ans==job['answer'] and job['receipt']==sha256(w_ans.encode()).hexdigest(),'帮手原答、工单和查件不一致')
    _req(pc['status']['enabled'] and pc['status']['grant']==grant and not po['status']['enabled'],'面板授权状态不一致')
    _req(not doc['globalLink']['on'] and not doc['globalLink']['enabled'] and job['flow']==plan_id,'未关闭或归属错误')
    _req([q['result']['action'] for _,q in ev('receipt')]==['guide','run','accept','deliver','read'],'工具回执顺序错误')
    _req(ev('receipt')[-1][1]['result']['original']==w_ans,'读回的原答有误')
    return {'starts': len(scopes), 'plan': plan_id, 'job': job['id'], 'receipt': job['receipt'], 'lead_calls': len(lead_att)}

def check(r: Path) -> dict:
    """Read-only check of r/events.jsonl, r/实收.jsonl, and r/workshop/**/legion.sqlite3."""
    root = Path(r)
    return verify(_load_jsonl(root / 'events.jsonl', need_event=True), _load_jsonl(root / '实收.jsonl'), _load_team(root))

if __name__ == '__main__' and len(sys.argv) > 1:
    print(json.dumps(check(Path(sys.argv[1])), ensure_ascii=False))
