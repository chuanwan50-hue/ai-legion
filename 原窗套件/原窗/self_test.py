"""Local isolated self-test for oc_host.py, oc_plugin.mjs, and oc_mcp.py.
All roles and fees are strictly local no-op simulation (本机模拟、0元).
Does NOT run the full 5-step product workflow and deletes zero files.

Verifies:
1. Single persistent OpenCode 1.19.6 `serve` pid under isolated HOME (`r/user`) and strict two-port `sandbox-exec`.
2. Same host, project `r/A` twice on the same `sid` across main-window disabled -> enabled transition (same pid, same session, plugin preloaded).
3. Same host, project `r/B` once on an independent `sid` (current-turn two-digit source without `01`, zero `r/A` history leakage).
4. Rejection via `/fault` when a tool is invoked with no two-digit numbered line in current or prior user turns.
5. Real behavior of `opencode run --attach` (server executes & persists, CLI stdout empty due to upstream 1.19.6 non-awaited SSE exit) vs working native interactive CLI `opencode attach --mini` via PTY on the same pid and `sid`.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import base64
import contextlib
import fcntl
import json
import os
import pty
import re
import select
import socket
import sqlite3
import struct
import subprocess
import sys
import termios
import threading
import time
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from oc_host import Host, OLD_OC_BIN, PY_BIN

BRIEF = (
    '改句、解释和起标题由你直接做。整理多份已获准的材料先查 team_guide 和本窗已有计划。'
    '保留个人习惯与项目限制，只从宿主已标明可交接的编号选材。按分工分别核读，先验内容再汇总。'
    '重放、失联或改顺序只查原单。原人最多补一次，第二次仍错交主导。禁止代用户同意、付费或换人。'
)

TOOLS = [
    {
        'name': 'team_guide',
        'description': BRIEF,
        'inputSchema': {
            'type': 'object',
            'properties': {},
            'required': [],
            'additionalProperties': False,
        },
        'annotations': {
            'title': 'team_guide',
            'readOnlyHint': True,
            'destructiveHint': False,
            'idempotentHint': True,
            'openWorldHint': False,
        },
    },
    {
        'name': 'team_steps',
        'description': (
            '仅限本窗已登记计划。先读 team_guide。action 取 run 派就绪项、read 查原单、'
            'accept 或 rework 按 step 和 receipt 写 evidence 验收或退回、deliver 核对后汇总、'
            'summary 只改顺序、urgency 改指定项分类、pause 暂停新单、stop 叫停。未用字段填空串。不得另传原文。'
        ),
        'inputSchema': {
            'type': 'object',
            'properties': {
                k: {'type': 'string'}
                for k in ('plan', 'action', 'rev', 'step', 'receipt', 'evidence')
            },
            'required': ['plan', 'action', 'rev', 'step', 'receipt', 'evidence'],
            'additionalProperties': False,
        },
        'annotations': {
            'title': 'team_steps',
            'readOnlyHint': False,
            'destructiveHint': False,
            'idempotentHint': False,
            'openWorldHint': True,
        },
    },
]


def need(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def msg_text(m: dict) -> str:
    c = m.get('content')
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return ''.join(p.get('text', '') for p in c if isinstance(p, dict))
    return ''


def check_live_running_in_db(r: Path, sid: str, cid: str) -> bool:
    db_path = r / 'user/.local/share/opencode/opencode.db'
    with contextlib.closing(sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)) as conn:
        parts = [
            json.loads(raw)
            for (raw,) in conn.execute('SELECT data FROM part WHERE session_id=?', (sid,)).fetchall()
        ]
    hits = [p for p in parts if p.get('type') == 'tool' and p.get('callID') == cid]
    return len(hits) == 1 and hits[0].get('state', {}).get('status') == 'running'


def run_self_test() -> dict:
    r = (HERE / '试验' / f'selftest-{uuid.uuid4().hex[:7]}').resolve()
    r.mkdir(parents=True, exist_ok=False)

    state = {
        'enabled': False,
        'completions': [],
        'stubs': [],
        'natives': [],
        'faults': [],
    }
    lock = threading.Lock()

    a_turn1 = '先给这批虚构报修起个短标题（本机模拟、0元）。\n02 投影仪亮度偏暗\n05 会议室麦克风杂音'
    a_turn2 = '请按本机模拟核对刚才这批记录（0元，不跑五步）。'
    b_turn1 = '按本机模拟核对本目录记录（0元，当前条自带编号且无01）。\n03 礼堂排练改期\n08 灯光检修顺延'
    c_no_num = '把“明早九点到大厅集合”改得客气一点（本机模拟无编号拒单核验）。'
    attach_run_msg = '原生run-attach附加探针（本机模拟、0元）'
    attach_tui_msg = '原生attach-mini交互探针（本机模拟、0元）'

    class MockMainOutlet(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _reply(self, body: str, ct: str = 'application/json; charset=utf-8', code: int = 200):
            raw = body.encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', ct)
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            raw_bytes = self.rfile.read(int(self.headers.get('Content-Length', '0')))
            payload = json.loads(raw_bytes.decode('utf-8'))

            if self.path == '/stub':
                nonce = 'stub-' + uuid.uuid4().hex
                with lock:
                    state['stubs'].append({'enabled': state['enabled'], 'nonce': nonce, **payload})
                return self._reply(nonce, 'text/plain; charset=utf-8')

            if self.path == '/native':
                live_running = check_live_running_in_db(r, payload['sid'], payload['cid'])
                with lock:
                    enabled = state['enabled']
                    state['natives'].append({'enabled': enabled, 'live_running': live_running, **payload})
                if not enabled:
                    return self._reply('RECEIPT[{"denied":true,"reason":"主窗未启用"}]', 'text/plain; charset=utf-8')
                return self._reply(
                    json.dumps(
                        {'sim': '本机模拟·0元', 'enabled': True, 'source': payload['source'], 'turn': payload['turn']},
                        ensure_ascii=False,
                    ),
                    'text/plain; charset=utf-8',
                )

            if self.path == '/fault':
                with lock:
                    state['faults'].append(payload)
                return self._reply(f"FAULT_ACK:{payload.get('reason', '')}", 'text/plain; charset=utf-8')

            if self.path.endswith('/chat/completions'):
                b64_meta = self.headers.get('x-flow-meta')
                meta = json.loads(base64.b64decode(b64_meta).decode('utf-8')) if b64_meta else None
                with lock:
                    enabled = state['enabled']
                    state['completions'].append({
                        'enabled': enabled,
                        'meta': meta,
                        'body': payload,
                    })

                agent = (meta or {}).get('agent')
                msgs = payload.get('messages') or []
                user_texts = [msg_text(m) for m in msgs if m.get('role') == 'user']
                last_user = user_texts[-1] if user_texts else ''
                tail_tools = []
                for m in reversed(msgs):
                    if m.get('role') == 'user':
                        break
                    if m.get('role') == 'tool':
                        tail_tools.append(msg_text(m))
                tail_tools.reverse()

                if agent == 'title':
                    res = {'role': 'assistant', 'content': '本机模拟短标题'}
                    finish = 'stop'
                elif attach_run_msg in last_user:
                    res = {'role': 'assistant', 'content': '[本机模拟·0元] RUN_ATTACH_SERVER_OK'}
                    finish = 'stop'
                elif attach_tui_msg in last_user:
                    res = {'role': 'assistant', 'content': '[本机模拟·0元] ATTACH_MINI_TTY_OK'}
                    finish = 'stop'
                elif a_turn1 in last_user and a_turn2 not in last_user:
                    # First turn in r/A while disabled: test that unauthorized tool call is blocked by main outlet
                    # OR direct answer works; here we even test unauthorized tool gate if no tool output yet!
                    if not tail_tools:
                        cid = 'call_sim_' + uuid.uuid4().hex[:12]
                        res = {
                            'role': 'assistant',
                            'tool_calls': [{
                                'index': 0,
                                'type': 'function',
                                'id': cid,
                                'function': {'name': 'beaver_team_guide', 'arguments': '{}'},
                            }],
                        }
                        finish = 'tool_calls'
                    else:
                        res = {'role': 'assistant', 'content': '[本机模拟·0元] 甲窗未启用阶段：已建历史且主窗已拦工单'}
                        finish = 'stop'
                elif a_turn2 in last_user:
                    if not tail_tools:
                        cid = 'call_sim_' + uuid.uuid4().hex[:12]
                        res = {
                            'role': 'assistant',
                            'tool_calls': [{
                                'index': 0,
                                'type': 'function',
                                'id': cid,
                                'function': {'name': 'beaver_team_guide', 'arguments': '{}'},
                            }],
                        }
                        finish = 'tool_calls'
                    else:
                        res = {'role': 'assistant', 'content': f'[本机模拟·0元] 甲窗启用后同会话完成：{tail_tools[-1]}'}
                        finish = 'stop'
                elif b_turn1 in last_user:
                    if not tail_tools:
                        cid = 'call_sim_' + uuid.uuid4().hex[:12]
                        res = {
                            'role': 'assistant',
                            'tool_calls': [{
                                'index': 0,
                                'type': 'function',
                                'id': cid,
                                'function': {'name': 'beaver_team_guide', 'arguments': '{}'},
                            }],
                        }
                        finish = 'tool_calls'
                    else:
                        res = {'role': 'assistant', 'content': f'[本机模拟·0元] 乙目录独立会话完成：{tail_tools[-1]}'}
                        finish = 'stop'
                elif c_no_num in last_user:
                    if not tail_tools:
                        cid = 'call_sim_' + uuid.uuid4().hex[:12]
                        res = {
                            'role': 'assistant',
                            'tool_calls': [{
                                'index': 0,
                                'type': 'function',
                                'id': cid,
                                'function': {'name': 'beaver_team_guide', 'arguments': '{}'},
                            }],
                        }
                        finish = 'tool_calls'
                    else:
                        res = {'role': 'assistant', 'content': f'[本机模拟·0元] 无编号拒绝核验：{tail_tools[-1]}'}
                        finish = 'stop'
                else:
                    res = {'role': 'assistant', 'content': '[本机模拟·0元] 默认无动作回复'}
                    finish = 'stop'

                common = {
                    'id': 'chatcmpl-' + uuid.uuid4().hex[:12],
                    'created': int(time.time()),
                    'model': payload.get('model', 'offline'),
                }
                usage = {'prompt_tokens': 24, 'completion_tokens': 12, 'total_tokens': 36}
                if payload.get('stream'):
                    chunks = [
                        {
                            **common,
                            'object': 'chat.completion.chunk',
                            'choices': [{'index': 0, 'delta': delta, 'finish_reason': reason}],
                        }
                        for delta, reason in ((res, None), ({}, finish))
                    ]
                    chunks[-1]['usage'] = usage
                    sse = ''.join('data: ' + json.dumps(c, ensure_ascii=False) + '\n\n' for c in chunks) + 'data: [DONE]\n\n'
                    return self._reply(sse, 'text/event-stream; charset=utf-8')
                return self._reply(
                    json.dumps(
                        {
                            **common,
                            'object': 'chat.completion',
                            'choices': [{'index': 0, 'message': res, 'finish_reason': finish}],
                            'usage': usage,
                        },
                        ensure_ascii=False,
                    )
                )

            self.send_error(404)

    srv = ThreadingHTTPServer(('127.0.0.1', 0), MockMainOutlet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_port

    proj_a = str(r / 'A')
    proj_b = str(r / 'B')
    host = Host(r, port, TOOLS, BRIEF)
    try:
        host.start()
        pid0 = host.pid
        need(isinstance(pid0, int) and pid0 > 0, f'无效常驻 pid: {pid0}')

        # Verify strict two-port sandbox: outbound to a 3rd localhost port must be blocked!
        with socket.socket() as probe_sock:
            probe_sock.bind(('127.0.0.1', 0))
            probe_sock.listen(1)
            forbidden_port = probe_sock.getsockname()[1]
            sb_check = subprocess.run(
                [
                    '/usr/bin/sandbox-exec',
                    '-p',
                    host._policy,
                    str(PY_BIN),
                    '-IB',
                    '-c',
                    f'import socket; socket.create_connection(("127.0.0.1", {forbidden_port}), timeout=1)',
                ],
                cwd=r / 'tmp',
                capture_output=True,
                text=True,
            )
            need(sb_check.returncode != 0 and 'PermissionError' in sb_check.stderr, '沙盒未阻断第三个本地端口')

        # 1) Project r/A Request 1 (disabled -> unauthorized plugin loaded, main outlet denies work order)
        sid_a = host.new(proj_a)
        ans_a1 = host.ask(proj_a, sid_a, a_turn1)
        need('未启用阶段' in ans_a1, f'甲窗首轮回复异常: {ans_a1!r}')
        need(host.pid == pid0 and host.running, '首轮后常驻 pid 变化或退出')

        # Enable main-window outlet WITHOUT restarting OpenCode host!
        with lock:
            state['enabled'] = True

        # 2) Project r/A Request 2 (enabled -> same pid, same sid_a, resolves Turn 1 numbered source without 01)
        ans_a2 = host.ask(proj_a, sid_a, a_turn2)
        need('甲窗启用后同会话完成' in ans_a2 and '"enabled": true' in ans_a2, f'甲窗次轮回复异常: {ans_a2!r}')
        need(host.pid == pid0 and host.running, '启用后常驻 pid 变化或退出')

        # 3) Project r/B Request 3 (another directory on same host pid, current-turn numbered source without 01)
        sid_b = host.new(proj_b)
        need(sid_b != sid_a, '不同项目目录返回了相同 sid')
        ans_b1 = host.ask(proj_b, sid_b, b_turn1)
        need('乙目录独立会话完成' in ans_b1 and '"enabled": true' in ans_b1, f'乙窗回复异常: {ans_b1!r}')
        need(host.pid == pid0 and host.running, '另目录请求后常驻 pid 变化或退出')

        # Cross-directory session misuse check: asking r/B with sid_a must fail cleanly
        cross_blocked = False
        try:
            host.ask(proj_b, sid_a, '跨目录误用检查')
        except ValueError:
            cross_blocked = True
        need(cross_blocked, '跨目录传入他窗 sid 未被拦截')

        # Missing two-digit numbered line check -> plugin must reject via /fault
        sid_b_nonum = host.new(proj_b)
        ans_nonum = host.ask(proj_b, sid_b_nonum, c_no_num)
        need('FAULT_ACK:missing-numbered-source' in ans_nonum, f'无两位数字行未触发 /fault: {ans_nonum!r}')

        # 4) Native `opencode run --attach` empirical check on same running host & sid_a
        run_attach_cmd = [
            '/usr/bin/sandbox-exec',
            '-p',
            host._policy,
            str(OLD_OC_BIN),
            'run',
            '--attach',
            host.url,
            '--dir',
            proj_a,
            '--session',
            sid_a,
            '--format',
            'json',
            '--model',
            'localfixture/offline',
            attach_run_msg,
        ]
        ra_proc = subprocess.run(
            run_attach_cmd,
            cwd=r / 'tmp',
            env=host._env,
            capture_output=True,
            text=True,
            timeout=25,
        )
        need(ra_proc.returncode == 0, f'run --attach 退出码非0: {ra_proc.returncode}, {ra_proc.stderr!r}')
        need(host.pid == pid0 and host.running, 'run --attach 后常驻 pid 变化')

        # 5) Working native interactive CLI `opencode attach --mini` empirical check via PTY on same pid & sid_a
        att_cmd, att_env = host.attach_command(proj_a, sid_a, mini=True)
        mfd, sfd = pty.openpty()
        fcntl.ioctl(sfd, termios.TIOCSWINSZ, struct.pack('HHHH', 32, 110, 0, 0))
        cli_proc = subprocess.Popen(
            att_cmd,
            cwd=proj_a,
            env=att_env,
            stdin=sfd,
            stdout=sfd,
            stderr=sfd,
            start_new_session=True,
        )
        os.close(sfd)
        pty_buf = bytearray()
        sent_in_pty = False
        deadline = time.monotonic() + 6.0
        try:
            while time.monotonic() < deadline:
                rlist, _, _ = select.select([mfd], [], [], 0.1)
                if rlist:
                    chunk = os.read(mfd, 8192)
                    if not chunk:
                        break
                    pty_buf.extend(chunk)
                    for _ in range(chunk.count(b'\x1b[6n')):
                        os.write(mfd, b'\x1b[1;1R')
                txt = pty_buf.decode('utf-8', errors='replace')
                if not sent_in_pty and 'RUN_ATTACH_SERVER_OK' in txt:
                    time.sleep(0.15)
                    os.write(mfd, (attach_tui_msg + '\r').encode('utf-8'))
                    sent_in_pty = True
                if 'ATTACH_MINI_TTY_OK' in txt:
                    break
        finally:
            cli_proc.terminate()
            try:
                cli_proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                cli_proc.kill()
            os.close(mfd)

        pty_text = pty_buf.decode('utf-8', errors='replace')
        need('RUN_ATTACH_SERVER_OK' in pty_text, 'attach --mini 未回放同会话既有历史')
        need(sent_in_pty and 'ATTACH_MINI_TTY_OK' in pty_text, 'attach --mini 未在同会话输出新回复')
        need(host.pid == pid0 and host.running, 'attach --mini 后常驻 pid 变化')
        attach_shell_sample = host.attach_shell(proj_a, sid_a, mini=True)
    finally:
        host.close()
        srv.shutdown()
        srv.server_close()

    need(not host.running and host.pid == pid0, 'close() 后进程未退出或 pid 属性丢失')

    # Verify HTTP & native SQLite evidence
    natives = state['natives']
    need(len(natives) == 3, f'/native 调用次数不符: {len(natives)}')
    n_a1, n_a2, n_b1 = natives
    need(n_a1['enabled'] is False and n_a1['sid'] == sid_a and n_a1['source'] == n_a1['turn'], '甲窗首轮 /native 记录不符')
    need(n_a1['live_running'] is True, '甲窗首轮 /native 时原生库非 running')
    need(
        n_a2['enabled'] is True
        and n_a2['sid'] == sid_a
        and n_a2['source'] == n_a1['turn']
        and n_a2['turn'] != n_a1['turn']
        and n_a2['original'] == a_turn1
        and n_a2['text'] == a_turn2
        and n_a2['live_running'] is True,
        '甲窗启用后次轮 /native 未回溯首轮非01材料',
    )
    need(
        n_b1['enabled'] is True
        and n_b1['sid'] == sid_b
        and n_b1['source'] == n_b1['turn']
        and n_b1['original'] == b_turn1
        and n_b1['text'] == b_turn1
        and n_b1['live_running'] is True,
        '乙目录 /native 未取当前条非01材料',
    )
    need(
        any(f.get('reason') == 'missing-numbered-source' for f in state['faults']),
        '缺少无两位数字行拒绝 /fault 记录',
    )

    # Verify x-flow-meta and zero cross-directory history leakage
    build_comps = [c for c in state['completions'] if (c.get('meta') or {}).get('agent') == 'build']
    need(len(build_comps) >= 6, f'build 请求数不足: {len(build_comps)}')
    seen_reqs = set()
    for c in build_comps:
        meta = c['meta']
        need(set(meta.keys()) == {'req', 'sid', 'turn', 'agent', 'model', 'system'}, f'x-flow-meta 字段异常: {meta}')
        need(meta['req'] not in seen_reqs and meta['model'] == 'localfixture/offline', 'req 重复或 model 异常')
        seen_reqs.add(meta['req'])
        need(any(BRIEF in s for s in meta['system']), 'x-flow-meta.system 未携带 BRIEF')
        fn_names = [t.get('function', {}).get('name') for t in (c['body'].get('tools') or [])]
        need(fn_names == ['beaver_team_guide', 'beaver_team_steps'], f'请求可见工具不符: {fn_names}')
        if meta['sid'] == sid_b:
            blob = json.dumps(c['body']['messages'], ensure_ascii=False)
            need('投影仪亮度偏暗' not in blob and '麦克风杂音' not in blob, '乙目录请求混入了甲窗历史')

    db_path = r / 'user/.local/share/opencode/opencode.db'
    with contextlib.closing(sqlite3.connect(db_path.as_uri() + '?mode=ro', uri=True)) as conn:
        sess_rows = dict(conn.execute('SELECT id, directory FROM session WHERE id IN (?, ?)', (sid_a, sid_b)).fetchall())
        a_parts = [
            json.loads(raw).get('text', '')
            for (raw,) in conn.execute('SELECT data FROM part WHERE session_id=?', (sid_a,)).fetchall()
            if json.loads(raw).get('type') == 'text'
        ]
    need(sess_rows == {sid_a: proj_a, sid_b: proj_b}, f'原生库会话目录归属不符: {sess_rows}')
    need(any('RUN_ATTACH_SERVER_OK' in t for t in a_parts), 'run --attach 消息未落入同会话原生库')
    need(any('ATTACH_MINI_TTY_OK' in t for t in a_parts), 'attach --mini 消息未落入同会话原生库')

    summary = {
        'status': 'PASS',
        'simulation': '本机模拟·0元',
        'trial_dir': str(r),
        'persistent_pid': pid0,
        'listen_port': host.listen_port,
        'outlet_port': port,
        'sid_A': sid_a,
        'sid_B': sid_b,
        'same_pid_across_all_steps': True,
        'same_sid_A_disabled_to_enabled': True,
        'run_attach': {
            'rc': ra_proc.returncode,
            'stdout': ra_proc.stdout,
            'persisted_in_same_session_db': True,
            'note': 'OpenCode 1.19.6 run 在 --attach 分支 u() 直接 return 未 await /event SSE，服务端已同pid同会话执行落库但CLI标准输出为空',
        },
        'attach_mini_tty': {
            'replayed_history': True,
            'live_reply_rendered': True,
            'shell_example': attach_shell_sample,
        },
    }
    (r / 'self_test_summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == '__main__':
    run_self_test()
