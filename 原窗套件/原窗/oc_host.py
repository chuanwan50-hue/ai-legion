"""Persistent real OpenCode 1.19.6 host station wrapper.
Exports Host(r, port, tools, brief) with .start(), .new(project), .ask(project, sid, text), .close(), and .pid.
Runs a single persistent `opencode serve` process under an isolated temporary HOME (`<r>/user`),
strict environment whitelist, and macOS `sandbox-exec` policy (network denied except 127.0.0.1:<port>
and 127.0.0.1:<listen_port>; writes strictly confined to <r>).
"""
from pathlib import Path
import hashlib, base64, secrets
import http.client
import json
import os
import shlex
import signal
import socket
import subprocess
import time
import urllib.parse
import uuid

HERE = Path(__file__).resolve().parent
OLD_OC_BIN = HERE.parent / '宿主/bin/opencode'
import sys
PY_LINK = Path(sys.executable)
PY_BIN = PY_LINK.resolve()
PY_ROOT = PY_BIN.parents[1]



def _enc(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(',', ':'))


def _log(path: Path, kind: str, **kw) -> None:
    with path.open('a', encoding='utf-8') as f:
        f.write(_enc({'at': time.time_ns(), 'kind': kind, **kw}) + '\n')


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))
        return int(s.getsockname()[1])


def _normalize_tools(tools) -> list[dict]:
    if not isinstance(tools, list) or not tools:
        raise ValueError('tools 必须为非空列表')
    normalized = []
    for item in tools:
        if not isinstance(item, dict):
            raise ValueError(f'无效工具定义: {item!r}')
        if 'name' in item and 'inputSchema' in item:
            normalized.append(dict(item))
        elif item.get('type') == 'function' and isinstance(item.get('function'), dict):
            fn = item['function']
            normalized.append({
                'name': str(fn['name']).removeprefix('beaver_'),
                'description': fn['description'],
                'inputSchema': fn['parameters'],
            })
        else:
            raise ValueError(f'不支持的工具结构: {item!r}')
    return normalized


class Host:
    def __init__(self, r, port: int, tools, brief: str):
        if not OLD_OC_BIN.is_file():
            raise FileNotFoundError(f'未找到既有隔离 OpenCode 二进制: {OLD_OC_BIN}')
        if not PY_BIN.is_file():
            raise FileNotFoundError(f'未找到指定 Python 3.12: {PY_LINK}')
        if not isinstance(brief, str):
            raise ValueError('brief 必须为字符串')

        self.r = Path(r).resolve()
        self.port = int(port)
        if not (1 <= self.port <= 65535):
            raise ValueError(f'无效主窗端口: {self.port}')
        self.tools = _normalize_tools(tools)
        self.brief = brief

        self.listen_port: int | None = None
        self.url: str | None = None
        self._pid: int | None = None
        self._password = secrets.token_urlsafe(24)
        self._auth = {'Authorization': 'Basic '+base64.b64encode(('opencode:'+self._password).encode()).decode()}
        self._proc: subprocess.Popen | None = None
        self._out_f = None
        self._err_f = None
        self._cfg_file: Path | None = None
        self._policy: str | None = None
        self._env: dict[str, str] | None = None
        self._seq = 0

    @property
    def pid(self) -> int | None:
        return self._pid

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None

    def __enter__(self):
        return self.start()

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def _prepare_files(self) -> Path:
        r = self.r
        for sub in (
            'A',
            'B',
            'user/.config/opencode',
            'user/.local/share',
            'user/.local/state',
            'user/.cache',
            'tmp',
        ):
            (r / sub).mkdir(parents=True, exist_ok=True)

        default_dir = r / 'user/.config/opencode'
        if default_dir.stat().st_mode & 0o200:
            default_dir.chmod(0o555)

        port_file = r / 'port'
        if port_file.exists():
            recorded = int(port_file.read_text(encoding='utf-8').strip())
            if recorded != self.port:
                raise ValueError(f'r/port ({recorded}) 与 Host port ({self.port}) 不一致')
        else:
            port_file.write_text(str(self.port), encoding='utf-8')

        (r / 'tools.json').write_text(_enc(self.tools), encoding='utf-8')
        inst_file = r / 'instructions.md'
        inst_file.write_text(self.brief, encoding='utf-8')

        base_url = f'http://127.0.0.1:{self.port}/v1'
        cfg = {
            'provider': {
                'workbuddy': {
                    'npm': '@ai-sdk/openai-compatible',
                    'name': 'Beaver single trial',
                    'options': {'baseURL': base_url, 'apiKey': 'offline-only'},
                    'models': {'deepseek-v4.1-flash': {'name': 'DeepSeek V4.1 Flash', 'tool_call': True}},
                }
            },
            'model': 'workbuddy/deepseek-v4.1-flash',
            'small_model': 'workbuddy/deepseek-v4.1-flash',
            'enabled_providers': ['workbuddy'],
            'mcp': {
                'beaver': {
                    'type': 'local',
                    'command': [str(PY_BIN), '-IB', str(HERE / 'oc_mcp.py'), str(r)],
                    'enabled': True,
                }
            },
            'permission': {
                '*': 'deny',
                'beaver_team_guide': 'allow',
                'beaver_team_steps': 'allow',
            },
            'instructions': [str(inst_file)] if bool(self.brief) else [],
            'share': 'disabled',
            'autoupdate': False,
            'plugin': [(HERE / 'oc_plugin.mjs').as_uri()],
        }
        raw_cfg = _enc(cfg)
        digest = hashlib.sha256(raw_cfg.encode('utf-8')).hexdigest()[:8]
        cfg_dir = r / f'cfg-{digest}'
        cfg_file = cfg_dir / 'opencode.json'
        if not cfg_file.exists():
            cfg_dir.mkdir(parents=True, exist_ok=True)
            cfg_file.write_text(raw_cfg, encoding='utf-8')
            cfg_file.chmod(0o444)
            cfg_dir.chmod(0o555)
        return cfg_file

    def _build_sandbox(self, cfg_file: Path, listen_port: int) -> tuple[str, dict[str, str]]:
        r = self.r
        h = r / 'user'
        base_url = f'http://127.0.0.1:{self.port}/v1'
        env = {
            'HOME': str(h),
            'CFFIXED_USER_HOME': str(h),
            'USER': 'offline',
            'LOGNAME': 'offline',
            'TMPDIR': str(r / 'tmp'),
            'XDG_CONFIG_HOME': str(h / '.config'),
            'XDG_DATA_HOME': str(h / '.local/share'),
            'XDG_CACHE_HOME': str(h / '.cache'),
            'XDG_STATE_HOME': str(h / '.local/state'),
            'PATH': '/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin',
            'LANG': 'en_US.UTF-8',
            'NO_PROXY': '127.0.0.1,localhost',
            'no_proxy': '127.0.0.1,localhost',
            'DO_NOT_TRACK': '1',
            'CI': '1',
            'NO_COLOR': '1',
            'OPENCODE_DISABLE_AUTOUPDATE': '1',
            'OPENCODE_DISABLE_MODELS_FETCH': '1',
            'OPENCODE_DISABLE_DEFAULT_PLUGINS': '1',
            'OPENCODE_DISABLE_CLAUDE_CODE': '1',
            'OPENCODE_DISABLE_CLAUDE_CODE_SKILLS': '1',
            'OPENCODE_DISABLE_PROJECT_CONFIG': '1',
            'OPENCODE_CONFIG': str(cfg_file),
            'OPENCODE_CONFIG_DIR': str(cfg_file.parent),
            'NPM_CONFIG_OFFLINE': 'true',
            'npm_config_offline': 'true',
            'NPM_CONFIG_FETCH_RETRIES': '0',
            'npm_config_fetch_retries': '0',
            'NPM_CONFIG_REGISTRY': base_url + '/',
            'npm_config_registry': base_url + '/',
            'BEAVER_ROOT': str(r),
            'OPENCODE_SERVER_PASSWORD': self._password,
        }

        read_roots = (r, HERE, OLD_OC_BIN.parents[2], PY_ROOT)
        allow_reads = ''.join(f'(subpath "{p}")' for p in read_roots) + f'(literal "{PY_LINK}")'
        meta_ancestors = {
            anc
            for leaf in (*read_roots, PY_LINK)
            for anc in (leaf, *leaf.parents)
            if str(anc).startswith('/Users')
        }
        allow_meta = ''.join(
            f'(allow file-read-metadata (literal "{p}"))'
            for p in sorted(meta_ancestors, key=str)
        )
        policy = (
            f'(version 1)(allow default)(deny network*)'
            f'(allow network-bind (local ip "localhost:{listen_port}"))'
            f'(allow network-inbound (local ip "localhost:{listen_port}"))'
            f'(allow network-outbound (remote ip "localhost:{self.port}")(remote ip "localhost:{listen_port}"))'
            f'(allow network* (local unix-socket)(remote unix-socket))'
            f'(deny file-write* (subpath "/Users"))(allow file-write* (subpath "{r}"))'
            f'(deny file-read* (subpath "/Users"))(allow file-read* {allow_reads}){allow_meta}'
        )
        return policy, env

    def start(self):
        if self.running:
            return self
        if self._proc is not None:
            raise RuntimeError(f'常驻 OpenCode 进程已退出 (pid={self._pid}, rc={self._proc.returncode})，禁止静默重建')

        cfg_file = self._prepare_files()
        listen_file = self.r / 'listen'
        if listen_file.exists():
            cand = int(listen_file.read_text(encoding='utf-8').strip())
            listen_port = cand if 1 <= cand <= 65535 else _free_port()
        else:
            listen_port = _free_port()
        listen_file.write_text(str(listen_port), encoding='utf-8')

        policy, env = self._build_sandbox(cfg_file, listen_port)
        self._cfg_file = cfg_file
        self._policy = policy
        self._env = env
        self.listen_port = listen_port
        self.url = f'http://127.0.0.1:{listen_port}'

        self._out_f = (self.r / 'host.log').open('a', encoding='utf-8')
        self._err_f = (self.r / 'host.err').open('a', encoding='utf-8')
        cmd = [
            '/usr/bin/sandbox-exec',
            '-p',
            policy,
            str(OLD_OC_BIN),
            'serve',
            '--hostname',
            '127.0.0.1',
            '--port',
            str(listen_port),
        ]
        # Start in r/tmp so server cwd is neither r/A nor r/B (never infer project ownership from cwd).
        self._proc = subprocess.Popen(
            cmd,
            cwd=self.r / 'tmp',
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self._out_f,
            stderr=self._err_f,
            start_new_session=True,
        )
        self._pid = self._proc.pid
        _log(self.r / 'host.jsonl', 'spawn', pid=self._pid, port=self.port, listen=listen_port)

        for _ in range(120):
            if self._proc.poll() is not None:
                err_tail = (self.r / 'host.err').read_text(encoding='utf-8', errors='replace')[-400:]
                self.close()
                raise RuntimeError(f'常驻 OpenCode 启动即退出 (rc={self._proc.returncode}): {err_tail!r}')
            conn = http.client.HTTPConnection('127.0.0.1', listen_port, timeout=1.0)
            try:
                conn.request('GET', '/global/health',headers=self._auth)
                resp = conn.getresponse()
                raw = resp.read()
                if resp.status == 200:
                    data = json.loads(raw.decode('utf-8'))
                    if data.get('healthy') is True:
                        _log(
                            self.r / 'host.jsonl',
                            'ready',
                            pid=self._pid,
                            listen=listen_port,
                            version=data.get('version'),
                        )
                        return self
            except OSError:
                time.sleep(0.08)
            finally:
                conn.close()

        err_tail = (self.r / 'host.err').read_text(encoding='utf-8', errors='replace')[-400:]
        self.close()
        raise RuntimeError(f'本机常驻 OpenCode 宿主未就绪: {err_tail!r}')

    def _ensure_running(self) -> None:
        if self._proc is None:
            raise RuntimeError('Host 尚未调用 .start() 启动常驻进程')
        if self._proc.poll() is not None:
            raise RuntimeError(f'常驻 OpenCode 进程已异常退出 (pid={self._pid}, rc={self._proc.returncode})')

    def _normalize_project(self, project) -> str:
        if not isinstance(project, (str, os.PathLike)) or not str(project).strip():
            raise ValueError(f'无效项目路径: {project!r}')
        raw = Path(project)
        if not raw.is_absolute():
            raise ValueError(f'project 必须传绝对路径字符串: {project!r}')
        proj = raw.resolve()
        if not proj.is_relative_to(self.r) or proj in (self.r, self.r / 'user', self.r / 'tmp'):
            raise ValueError(f'project 必须为本场 r 下独立工作目录 (如 r/A 或 r/B): {proj}')
        proj.mkdir(parents=True, exist_ok=True)
        return str(proj)

    def _request(self, method: str, path: str, project_str: str, payload=None, *, timeout: float = 75.0):
        self._ensure_running()
        assert self.listen_port is not None
        query = urllib.parse.urlencode({'directory': project_str})
        sep = '&' if '?' in path else '?'
        full_path = f'{path}{sep}{query}'
        body_bytes = _enc(payload).encode('utf-8') if payload is not None else None
        headers = {'Content-Type': 'application/json'} if body_bytes is not None else {}
        conn = http.client.HTTPConnection('127.0.0.1', self.listen_port, timeout=timeout)
        try:
            conn.request(method, full_path, body_bytes, {**headers,**self._auth})
            resp = conn.getresponse()
            raw = resp.read().decode('utf-8', errors='replace')
            if resp.status != 200:
                raise RuntimeError(f'OpenCode HTTP {method} {path} 状态 {resp.status}: {raw[:240]!r}')
            return json.loads(raw)
        finally:
            conn.close()

    def _wait_session_idle(self, project_str: str, sid: str, timeout: float = 3.0) -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                statuses = self._request('GET', '/session/status', project_str, timeout=2.0)
            except Exception:
                return
            if not isinstance(statuses, dict):
                return
            st = statuses.get(sid)
            if not isinstance(st, dict) or st.get('type') in (None, 'idle'):
                return
            time.sleep(0.04)

    def new(self, project: str) -> str:
        proj = self._normalize_project(project)
        data = self._request('POST', '/session', proj, {})
        sid = data.get('id')
        actual_dir = data.get('directory')
        if not isinstance(sid, str) or not sid.strip():
            raise RuntimeError(f'OpenCode 未返回有效原生 sid: {data!r}')
        if not isinstance(actual_dir, str) or str(Path(actual_dir).resolve()) != proj:
            raise RuntimeError(f'OpenCode 会话目录归属不符: 期望 {proj}, 实际 {actual_dir!r}')
        _log(self.r / 'driver.jsonl', 'new', pid=self._pid, project=proj, sid=sid)
        return sid

    def ask(self, project: str, sid: str, text: str) -> str:
        proj = self._normalize_project(project)
        if not isinstance(sid, str) or not sid.strip():
            raise ValueError(f'无效的原生 sid: {sid!r}')
        if not isinstance(text, str) or not text:
            raise ValueError('text 必须为非空字符串')

        quoted_sid = urllib.parse.quote(sid, safe='')
        sess = self._request('GET', f'/session/{quoted_sid}', proj)
        sess_dir = sess.get('directory')
        if sess.get('id') != sid or not isinstance(sess_dir, str) or str(Path(sess_dir).resolve()) != proj:
            raise ValueError(f'会话 {sid} 不属于项目目录 {proj} (实际归属: {sess_dir!r})')

        self._seq += 1
        seq = self._seq
        key = f'{seq:02d}-{uuid.uuid4().hex[:8]}'
        _log(self.r / 'driver.jsonl', 'launch', seq=seq, key=key, pid=self._pid, project=proj, sid=sid, text=text)

        response = self._request(
            'POST',
            f'/session/{quoted_sid}/message',
            proj,
            {
                'parts': [{'type': 'text', 'text': text}],
                'model': {'providerID': 'workbuddy', 'modelID': 'deepseek-v4.1-flash'},
            },
        )
        self._wait_session_idle(proj, sid)
        self._ensure_running()

        out_path = self.r / f'{key}.out'
        out_path.write_text(_enc(response), encoding='utf-8')

        info = response.get('info') or {}
        if info.get('sessionID') != sid:
            raise RuntimeError(f'OpenCode 会话漂移: 期望 {sid}, 实际 {info.get("sessionID")!r}')
        if info.get('error'):
            raise RuntimeError(f'OpenCode 原生回合返回错误: {info.get("error")!r}')

        parts = response.get('parts') or []
        answer = ''.join(p.get('text', '') for p in parts if isinstance(p, dict) and p.get('type') == 'text')
        _log(
            self.r / 'driver.jsonl',
            'result',
            seq=seq,
            key=key,
            pid=self._pid,
            project=proj,
            sid=sid,
            answer=answer,
            out=out_path.name,
        )
        if not answer.strip():
            raise RuntimeError(f'OpenCode 助手最终文字为空 (key={key}, out={out_path})')

        db_path = self.r / 'user/.local/share/opencode/opencode.db'
        if not db_path.is_file():
            raise RuntimeError(f'未发现宿主原生持久化数据库: {db_path}')

        return answer

    def attach_command(self, project: str, sid: str, *, mini: bool = True) -> tuple[list[str], dict[str, str]]:
        """Return (cmd, env) for a local user to enter the native interactive CLI
        attached to the exact same persistent `opencode serve` process and session `sid`.
        """
        self._ensure_running()
        assert self._policy is not None and self._env is not None and self.url is not None
        proj = self._normalize_project(project)
        if not isinstance(sid, str) or not sid.strip():
            raise ValueError(f'无效的原生 sid: {sid!r}')
        cmd = ['/usr/bin/sandbox-exec', '-p', self._policy, str(OLD_OC_BIN), 'attach', self.url]
        if mini:
            cmd.append('--mini')
        cmd.extend(['--dir', proj, '--session', sid])
        term = os.environ.get('TERM') or ''
        if not term or term == 'dumb':
            term = 'xterm-256color'
        env = dict(self._env, TERM=term)
        env.pop('CI', None)
        return cmd, env

    def close(self) -> None:
        proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait(timeout=3)
            _log(self.r / 'host.jsonl', 'exit', pid=proc.pid, rc=proc.returncode)
        for fh_name in ('_out_f', '_err_f'):
            fh = getattr(self, fh_name, None)
            if fh is not None:
                try:
                    fh.close()
                except Exception:
                    pass
                setattr(self, fh_name, None)
