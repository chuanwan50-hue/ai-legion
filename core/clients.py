"""Local tools. Discovery never launches an executable."""

from pathlib import Path
import json, os, shutil, subprocess, re, signal, tempfile, time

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


def call(kind, path, model, prompt, cancel=lambda: False, timeout=480):
    executable(kind, path)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_:@./+~-]{0,179}", model):
        raise ValueError("模型原名不合法")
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
        m = (
            "custom-local:" + model
            if model in discover(kind, path) and not model.startswith("custom-local:")
            else model
        )
        cmd = [
            path,
            "-p",
            "--tools",
            "Read,Glob,Grep",
            "--allowedTools",
            "Read,Glob,Grep",
            "--model",
            m,
            "--output-format",
            "json",
        ]
    else:
        raise ValueError("不支持的工具")
    with tempfile.TemporaryDirectory(prefix="job-") as td:
        with subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=td,
            env=environment(),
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
    if kind != "codex":
        r = json.loads(answer)
        if r.get("is_error") or (kind == "agy" and r.get("status") != "SUCCESS"):
            raise ValueError("未收到成功回执")
        answer = r.get("response") or r.get("result") or ""
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("工具没有交回文字结果")
    return {"answer": answer.strip(), "served": ""}


def activate(kind, path):
    """Open an installed desktop client or a fresh terminal for the CLI."""
    executable(kind, path)
    if WIN:
        subprocess.Popen(
            [path], creationflags=subprocess.CREATE_NEW_CONSOLE, env=environment()
        )
        return
    import shlex

    desktop = {
        "codex": ["Codex", "ChatGPT"],
        "claude": ["Claude"],
        "agy": ["Antigravity"],
        "codebuddy": ["CodeBuddy"],
    }
    for app in desktop[kind]:
        for base in [Path("/Applications"), Path.home() / "Applications"]:
            target = base / (app + ".app")
            if target.is_dir():
                subprocess.run(
                    ["/usr/bin/open", str(target)],
                    check=True,
                    capture_output=True,
                    timeout=12,
                )
                return
    with tempfile.NamedTemporaryFile(
        mode="w", prefix="Legion-", suffix=".command", delete=False
    ) as f:
        f.write('#!/bin/sh\ncd "$HOME" || exit 1\nexec ' + shlex.quote(path) + "\n")
    os.chmod(f.name, 0o700)
    subprocess.run(
        ["/usr/bin/open", "-a", "Terminal", f.name],
        check=True,
        capture_output=True,
        timeout=12,
    )


def confirm(summary):
    """Interactive dispatch from a supported host, with a separate per-task prompt."""
    if WIN:
        import ctypes

        return (
            ctypes.windll.user32.MessageBoxW(None, summary, "AI 军团 · 确认派单", 0x124)
            == 6
        )
    script = 'on run argv\ndisplay dialog (item 1 of argv) with title "AI 军团 · 确认派单" buttons {"取消","仅发送本单"} default button "取消" cancel button "取消" giving up after 120\nif gave up of result then error number -128\nend run'
    return (
        subprocess.run(
            ["/usr/bin/osascript", "-e", script, "--", summary],
            capture_output=True,
            timeout=130,
        ).returncode
        == 0
    )
