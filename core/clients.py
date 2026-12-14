"""Local tools. Discovery never launches an executable."""

from pathlib import Path
import json, os, shutil, subprocess, re, signal, tempfile, time, sys, shlex

TOOLS = {
    "codex": ("Codex", "https://openai.com/codex/"),
    "agy": ("反重力", "https://antigravity.google/"),
    "claude": ("Claude Code", "https://claude.com/claude-code"),
    "codebuddy": ("CodeBuddy", "https://www.codebuddy.cn/"),
}
WIN = os.name == "nt"


def paths():
    home = Path.home()
    return [
        home / ".local/bin",
        home / "bin",
        home / ".antigravity/antigravity/bin",
        Path("/opt/homebrew/bin"),
        Path("/usr/local/bin"),
        Path("/Applications/ChatGPT.app/Contents/Resources/codex-cli/bin"),
        Path("/Applications/Codex.app/Contents/Resources"),
        home / "AppData/Roaming/npm",
        home / "AppData/Local/Microsoft/WindowsApps",
        home / "AppData/Local/Programs/Antigravity/bin",
    ]


def search(kind):
    found = shutil.which(kind)
    candidates = [Path(found)] if found else []
    candidates.extend(
        d / (kind + ext) for d in paths() for ext in ([".exe", ".cmd"] if WIN else [""])
    )
    for p in candidates:
        if p.is_absolute() and p.is_file() and os.access(p, os.X_OK):
            return str(p)
    return ""


def scan():
    return [
        dict(kind=k, name=n, path=search(k), url=url) for k, (n, url) in TOOLS.items()
    ]


def executable(kind, path):
    p = Path(path).expanduser()
    if (
        not p.is_absolute()
        or not p.is_file()
        or not os.access(p, os.X_OK)
        or p.stem.lower() != kind
    ):
        raise ValueError("请选取已安装的 " + kind + " 程序，确认完整路径")
    if WIN and p.suffix.lower() != ".exe":
        raise ValueError("请选择 .exe 程序。暂不执行命令脚本")
    return str(p)


def environment():
    e = os.environ.copy()
    e["PATH"] = os.pathsep.join(
        [e.get("PATH", os.defpath)] + [str(d) for d in paths() if d.is_dir()]
    )
    for key in (
        "ANTIGRAVITY_AGENT",
        "LEGION_LAUNCH",
        "CODEX_THREAD_ID",
        "CLAUDE_CODE_SESSION_ID",
        "CLAUDECODE",
        "CODEBUDDY_SESSION_ID",
    ):
        e.pop(key, None)
    return e


def discover(kind, path):
    executable(kind, path)
    if kind == "codebuddy":
        p = Path.home() / ".codebuddy/models.json"
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8-sig"))
            return [
                x["id"]
                for x in (data if isinstance(data, list) else data.get("models", []))
                if isinstance(x, dict) and x.get("id")
            ]
    if kind == "agy":
        r = subprocess.run(
            [path, "models"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env=environment(),
            timeout=16,
        )
        if r.returncode:
            raise ValueError("未能列出模型。检查登录或手动填写")
        return list(
            dict.fromkeys(
                re.findall(r"\bgemini-[\w.-]+", r.stdout.decode("utf8", "replace"))
            )
        )
    if kind == "codex":
        p = Path.home() / ".codex/models_cache.json"
        if p.exists():
            return [
                m["slug"]
                for m in json.loads(p.read_text(encoding="utf8")).get("models", [])
                if m.get("slug") and m.get("visibility") != "hide"
            ]
    return []


def model_option(kind, path, model):
    executable(kind, path)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_:@./+~-]{0,179}", model):
        raise ValueError("模型原名不合法")
    if kind == "codebuddy" and not model.startswith("custom-local:"):
        if model in {
            x.removeprefix("custom-local:")
            for x in discover(kind, path)
            if isinstance(x, str)
        }:
            return "custom-local:" + model
    return model


def call(kind, path, model, prompt, cancel=lambda: False, timeout=480, *, probe=False):
    model = model_option(kind, path, model)
    if kind == "agy":
        cmd = [
            path,
            "--mode",
            "plan",
            "--model",
            model,
            "--output-format",
            "json",
            "-p",
            prompt,
        ]
    elif kind == "codex":
        cmd = [
            path,
            "exec",
            "--ephemeral",
            "--skip-git-repo-check",
            "--sandbox",
            "read-only",
            "--model",
            model,
            "-",
        ]
    elif kind == "claude":
        cmd = [
            path,
            "-p",
            "--tools",
            "",
            "--model",
            model,
            "--output-format",
            "json",
            "--no-session-persistence",
        ]
    elif kind == "codebuddy":
        cmd = [
            path,
            "-p",
            "--tools",
            "",
            "--strict-mcp-config",
            "--mcp-config",
            '{"mcpServers":{}}',
            "--no-session-persistence",
            "--model",
            model,
            "--output-format",
            "json",
        ]
    else:
        raise ValueError("不支持的工具")
    if probe or kind in ("agy", "claude"):
        if kind == "agy":
            cmd[1:1] = [
                "--disable-slash-commands",
                "--settings",
                json.dumps(
                    {
                        "permissions": {
                            "allow": [],
                            "deny": [
                                "command(*)",
                                "read_file(*)",
                                "write_file(*)",
                                "mcp(*)",
                            ],
                        }
                    }
                ),
            ]
        elif kind == "claude":
            cmd += ["--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}']
        elif kind != "codebuddy":
            raise ValueError("该工具不支持受限短测")
    worker_env = environment()
    worker_env["LEGION_WORKER"] = "1"
    with tempfile.TemporaryDirectory(prefix="job-") as td:
        with subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=td,
            env=worker_env,
            start_new_session=not WIN,
            creationflags=subprocess.CREATE_NO_WINDOW if WIN else 0,
        ) as proc:
            data = None if kind == "agy" else prompt.encode()
            deadline = time.monotonic() + timeout
            try:
                while True:
                    if cancel() or time.monotonic() > deadline:
                        raise TimeoutError("已中断，需核查")
                    try:
                        buf, err = proc.communicate(data, timeout=0.8)
                        break
                    except subprocess.TimeoutExpired:
                        data = None
            finally:
                if proc.poll() is None:
                    if WIN:
                        proc.kill()
                    else:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    proc.communicate()
    if proc.returncode:
        if re.search(rb"(401|not logged in|login required|unauthorized)", err, re.I):
            raise ValueError("请先在原工具登录")
        raise ValueError("工具调用失败，请核对模型、登录和额度")
    answer = buf.decode("utf-8", "replace").strip()
    served = ""
    if kind != "codex":
        r = json.loads(answer)
        if isinstance(r.get("served_model"), str):
            served = r["served_model"].strip()
        if r.get("is_error") or (kind == "agy" and r.get("status") != "SUCCESS"):
            raise ValueError("未收到成功回执")
        answer = r.get("response") or r.get("result") or ""
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("工具没有交回文字结果")
    result = {"answer": answer.strip(), "served": served}
    if kind != "codex":
        # Link only the receipt for this subprocess. Never read private client logs.
        ref = r.get("session_id") or r.get("conversation_id")
        if isinstance(ref, str) and re.fullmatch(r"[a-zA-Z0-9_.:-]{1,160}", ref):
            result["receiptId"] = ref
        usage = r.get("usage")
        if isinstance(usage, dict):
            result["usage"] = {
                k: usage[k]
                for k in ("input_tokens", "output_tokens")
                if type(usage.get(k)) is int and usage[k] >= 0
            }
    return result


ROUTINE_OPS = ("guidance", "state", "create_project", "assess", "accept_project")


def bundled_entry():
    return Path(__file__).resolve().parents[1] / ("legion-open.cmd" if WIN else "legion-open")


def routine_settings(entry):
    # Match the executable AND the verb. Never trust an entire shell, directory,
    # interpreter or user-supplied LEGION_BIN override.
    if entry != bundled_entry() or entry.is_symlink() or not entry.is_file():
        return []
    path = str(entry)
    if not entry.is_absolute() or any(c in path for c in "\r\n\t*?[]()$`'\";&|<>"):
        return []
    # A pattern token must not be split at a space in an installation path.
    if WIN or " " in path:
        escaped = "".join(
            ch if not ch.isascii() or ch.isalnum() or ch in "/_:-" else rf"\x{ord(ch):02x}"
            for ch in path
        )
        prefix = "regex:" + escaped
    else:
        prefix = path
    rules = [f"command({prefix} {op})" for op in ROUTINE_OPS]
    return ["--settings", json.dumps({"permissions": {"allow": rules}}, ensure_ascii=False)]


def lead_start(kind, folder, routine=False):
    # Never put private, editable rules on the command line.
    entry = bundled_entry()
    override = os.getenv("LEGION_BIN")
    if override and Path(override).is_absolute() and Path(override).is_file():
        entry = Path(override)
    argv = [str(entry)] if entry.is_file() else [sys.executable, "-IB", str(Path(__file__).with_name("legion.py"))]
    command = subprocess.list2cmdline(argv) if WIN else shlex.join(argv)
    guide = (
        f"你是河狸工坊当前主导。工坊命令示例：{command} guidance。"
        "首次处理任务先使用此入口的 guidance 命令读取七组现行规则、分工版本和操作说明，"
        "再用 state 核对已有任务。简单事直接完成，有独立成果才拆分。"
        "只通过工坊申请派单，由用户逐单确认。核对实际交回，登记验收依据或退回缺口，交付合稿。"
        "不自行批准、切换派单工具、增加费用或发布。绑定失效时保留成果并说明原因。"
    )
    if kind in ("claude", "codebuddy"):
        return ["--append-system-prompt", guide]
    flags = routine_settings(entry) if kind == "agy" and routine else []
    if flags:
        guide += (
            "读取规则和状态时，直接单独运行上述绝对路径加 guidance 或 state，不拼接其他命令。"
            "创建计划、验收及合稿时同样直接调用该入口，按说明从标准输入传入 JSON。"
            "若客户端提示确认，保留该提示。"
        )
    # Workspace instructions wait for user input. Do not trigger a paid initial turn.
    names = ("AGENTS.md",) if kind == "codex" else ("GEMINI.md", "AGENTS.md")
    for name in names:
        (folder / name).write_text(guide + "\n", encoding="utf8")
    return flags


def activate(kind, path, model, launch, data_root=None, routine=False):
    """Open a separately bound CLI, never infer served model from startup."""
    option = model_option(kind, path, model)
    root = Path(data_root or os.environ["LEGION_HOME"]).resolve()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    workspace = Path(tempfile.mkdtemp(prefix="lead-", dir=root))
    cmd = [path, "--model", option, *lead_start(kind, workspace, routine)]
    env = environment()
    env["LEGION_LAUNCH"] = launch
    env["LEGION_HOME"] = str(root)
    if WIN:
        proc = subprocess.Popen(
            cmd, creationflags=subprocess.CREATE_NEW_CONSOLE, env=env, cwd=workspace
        )
        try:
            proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            return
        raise ValueError("主导会话提前退出")
    # Terminal owns its environment. Pass the model and one-time binding explicitly.
    with tempfile.TemporaryDirectory(prefix="legion-session-") as td:
        script = Path(td) / "open.command"
        marker = Path(td) / "started"
        body = [
            "#!/bin/sh",
            "cd " + shlex.quote(str(workspace)) + " || exit 1",
            "export LEGION_HOME=" + shlex.quote(str(root)),
            "unset CODEX_THREAD_ID CLAUDE_CODE_SESSION_ID CLAUDECODE CODEBUDDY_SESSION_ID ANTIGRAVITY_AGENT",
            "export LEGION_LAUNCH=" + shlex.quote(launch),
            "export PATH=" + shlex.quote(env["PATH"]),
            "printf '%s' $$ > " + shlex.quote(str(marker)) + " || exit 1",
            "exec " + shlex.join(cmd),
        ]
        script.write_text(chr(10).join(body) + chr(10), encoding="utf-8")
        script.chmod(0o700)
        subprocess.run(
            ["/usr/bin/open", "-a", "Terminal", str(script)],
            check=True,
            capture_output=True,
            timeout=12,
        )
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if marker.exists() and marker.read_text().isdigit():
                break
            time.sleep(0.08)
        else:
            raise ValueError("新会话没有启动回执")
        pid = int(marker.read_text())
        for _ in range(20):
            time.sleep(0.1)
            os.kill(pid, 0)


def confirmation_pages(summary):
    # Keep each OS dialog readable, including text with many short lines.
    remaining = summary
    while remaining:
        chunk = remaining[:520]
        end = len(chunk)
        if chunk.count("\n") > 14:
            end = sum(len(line) for line in chunk.splitlines(keepends=True)[:14])
        yield remaining[:end]
        remaining = remaining[end:]


def confirm(summary):
    """Display the exact pending material. Paging never sends a request."""
    pages = list(confirmation_pages(summary))
    page = 0
    while pages:
        title = f"河狸工坊 · 确认派单 {page+1}/{len(pages)}"
        more = "下一页" if page+1 < len(pages) else "回到首页"
        if WIN:
            import ctypes
            note = f"是：仅发送本单    否：{more}    取消：不发送\n\n"
            decision = ctypes.windll.user32.MessageBoxW(None, note + pages[page], title, 0x223)
            if decision != 7:
                return decision == 6
        else:
            script = '''on run argv
set picked to display dialog (item 1 of argv) with title (item 2 of argv) buttons {"取消", (item 3 of argv), "仅发送本单"} default button "取消" cancel button "取消" giving up after 120
if gave up of picked then return "取消"
return button returned of picked
end run'''
            result = subprocess.run(
                ["/usr/bin/osascript", "-e", script, "--", pages[page], title, more],
                capture_output=True, timeout=130,
            )
            if result.returncode:
                return False
            picked = result.stdout.decode("utf8").strip()
            if picked != more:
                return picked == "仅发送本单"
        page = (page + 1) % len(pages)
    return False
