#!/usr/bin/env python3
"""河狸工坊 Windows 独立安装离线自检脚本。

说明：
- 供 Windows本机自检.cmd 通过包内 runtime/python.exe -I -B -X utf8 调用。
- 验证：包结构与运行时、空库初始化（含中文与空格路径）、草稿保存与重启读回、
  规则保存与重启读回、暂停状态重启读回、旧版本号冲突不覆盖、旧版/更高版 SQLite 保护、
  以及拒绝覆盖已有用户数据库。
- 仅使用虚构测试数据，不联网、不调用真实模型、不读取日用个人配置、不删除任何文件。
- 不启动 WebView2 图形窗口；不可替代完整图形界面与托盘真机验收。
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import platform
import secrets
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

REQUIRED_PE = (
    "runtime/python.exe",
    "WebView2Loader.dll",
    "BeaverWorkshop.exe",
    "Microsoft.Web.WebView2.WinForms.dll",
    "BeaverWorkshop.dll",
)

REQUIRED_FILES = (
    "panel.html",
    "AppIcon.ico",
    "Brand.png",
    "Lead.png",
    "Work.png",
    "Review.png",
    "core/panel.py",
    "core/legion.py",
    "core/rules.json",
    "bot-quick.html", "core/bot_session.py", "core/bot_roster.py", "core/bot_discuss.py", "core/bot_handoff.py",
    "runtime/LICENSE.txt",
    "WebView2-LICENSE.txt",
    "WebView2-NOTICE.txt",
)

FICTIONAL_TEAM = {
    "kinds": ["codex", "agy", "claude", "codebuddy"],
    "enabled": [True, False, False, False],
    "roles": [
        [True, False, False],
        [False, True, False],
        [False, False, False],
        [False, False, False],
    ],
    "catalog": [
        ["fixture-alpha-1"],
        ["fixture-beta-1"],
        ["fixture-gamma-1"],
        ["fixture-delta-1"],
    ],
    "model": [[[0, 2], [0, 3], [0, 1], [0, 0]] for _ in range(4)],
    "r": [0, -1, -1],
    "order": [1],
    "review": -1,
    "term": 0,
    "until": 0,
    "previous": [],
    "old": 0,
    "audits": [0, 0, 0, 1],
    "flags": [False, False, False, False, False, False],
}

STALE_TEAM = {
    **FICTIONAL_TEAM,
    "catalog": [
        ["fixture-stale-should-reject"],
        ["fixture-beta-1"],
        ["fixture-gamma-1"],
        ["fixture-delta-1"],
    ],
}

CUSTOM_RULE_TEXT = (
    "【虚构自测规则-非正式】仅用于验证离线保存与重启读回。\n"
    "第二行包含空格 A B C、中文与标点（测试）。"
)

DB_SUFFIXES = ("", "-journal", "-wal", "-shm")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def snapshot_dir(root: Path) -> dict[str, Any]:
    if not root.exists():
        return {"exists": False, "path": str(root), "files": {}}
    files: dict[str, dict[str, Any]] = {}
    for item in sorted(root.rglob("*"), key=lambda p: p.as_posix()):
        rel = item.relative_to(root).as_posix()
        if item.is_symlink():
            files[rel] = {"type": "symlink"}
        elif item.is_file():
            try:
                st = item.stat()
                files[rel] = {
                    "type": "file",
                    "size": st.st_size,
                    "sha256": sha256_file(item),
                }
            except OSError as exc:
                files[rel] = {"type": "file_unreadable", "error": str(exc)}
    return {"exists": True, "path": str(root), "files": files}


def has_existing_db(data_dir: Path) -> list[str]:
    hits: list[str] = []
    if not data_dir.exists():
        return hits
    for suffix in DB_SUFFIXES:
        p = data_dir / ("legion.sqlite3" + suffix)
        if p.exists() or p.is_symlink():
            hits.append(str(p))
    if data_dir.is_dir():
        for item in sorted(data_dir.iterdir(), key=lambda x: x.name):
            if item.suffix.lower() in (".sqlite3", ".db") and str(item) not in hits:
                hits.append(str(item))
    return hits


def is_app_dir(path: Path) -> bool:
    return (path / "core" / "panel.py").is_file() and (
        (path / "runtime" / "python.exe").is_file()
        or (path / "BeaverWorkshop.exe").is_file()
    )


def locate_app_dir(script_dir: Path, explicit: str | None) -> Path:
    if explicit:
        cand = Path(explicit).expanduser().resolve()
        if not is_app_dir(cand):
            raise FileNotFoundError(f"指定目录不是有效的河狸工坊 Windows 包: {cand}")
        return cand

    skip_prefixes = ("旧构建-", "暂存-", "自测运行-")
    exe_parent = Path(sys.executable).resolve().parent
    candidates = [
        script_dir,
        script_dir / "河狸工坊隔离版",
        script_dir / "Windows",
        script_dir / "构建" / "Windows",
    ]
    if exe_parent.name.lower() == "runtime" and not exe_parent.parent.name.startswith(skip_prefixes):
        candidates.append(exe_parent.parent)
    if script_dir.is_dir():
        for child in sorted(script_dir.iterdir(), key=lambda p: p.name):
            if child.is_dir() and not child.name.startswith(skip_prefixes):
                candidates.append(child)
        for child in sorted(script_dir.iterdir(), key=lambda p: p.name):
            if child.is_dir() and not child.name.startswith(skip_prefixes):
                for grand in sorted(child.iterdir(), key=lambda p: p.name):
                    if grand.is_dir() and not grand.name.startswith(skip_prefixes):
                        candidates.append(grand)

    seen: set[Path] = set()
    for cand in candidates:
        try:
            resolved = cand.resolve()
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        if is_app_dir(resolved):
            return resolved
    raise FileNotFoundError(
        f"未找到含 core/panel.py 与 runtime/python.exe 的程序目录（起始位置：{script_dir}）"
    )


def build_isolated_env(fake_home: Path, data_dir: Path, canary_home: Path) -> dict[str, str]:
    env: dict[str, str] = {}
    if os.name == "nt":
        for key in (
            "SystemRoot",
            "WINDIR",
            "SystemDrive",
            "ComSpec",
            "OS",
            "PROCESSOR_ARCHITECTURE",
            "PROCESSOR_ARCHITEW6432",
            "NUMBER_OF_PROCESSORS",
            "PATHEXT",
        ):
            val = os.environ.get(key)
            if val is not None:
                env[key] = val
    temp_dir = fake_home / "Temp"
    temp_dir.mkdir(parents=True, exist_ok=True)
    # 置空 PATH 并将用户目录指向隔离临时目录，防止读取个人配置或扫描日用工具
    env["PATH"] = ""
    env["HOME"] = str(fake_home)
    env["USERPROFILE"] = str(fake_home)
    env["APPDATA"] = str(fake_home / "AppData" / "Roaming")
    env["LOCALAPPDATA"] = str(fake_home / "AppData" / "Local")
    env["TEMP"] = str(temp_dir)
    env["TMP"] = str(temp_dir)
    env["TMPDIR"] = str(temp_dir)
    # 设置诱饵 LEGION_HOME，核实 panel.py 严格以 BEAVER_DATA 为准
    env["LEGION_HOME"] = str(canary_home)
    env["BEAVER_DATA"] = str(data_dir.resolve())
    # 与 Program.cs 保持一致（同时注意子进程使用 -I -B，不额外加 -X utf8）
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def call_panel(
    py_exe: Path,
    panel_py: Path,
    app_dir: Path,
    fake_home: Path,
    data_dir: Path,
    canary_home: Path,
    payload: dict[str, Any],
    timeout: int = 30,
) -> tuple[int, dict[str, Any] | None, str, str]:
    raw_in = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    env = build_isolated_env(fake_home, data_dir, canary_home)
    proc = subprocess.run(
        [str(py_exe), "-I", "-B", str(panel_py)],
        input=raw_in,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(app_dir),
        env=env,
        timeout=timeout,
    )
    stdout_text = proc.stdout.decode("utf-8", "replace").strip()
    stderr_text = proc.stderr.decode("utf-8", "replace").strip()
    parsed: dict[str, Any] | None = None
    if stdout_text:
        try:
            obj = json.loads(stdout_text)
            if isinstance(obj, dict):
                parsed = obj
        except json.JSONDecodeError:
            parsed = None
    return proc.returncode, parsed, stdout_text, stderr_text


def check_webview2_registry() -> dict[str, Any]:
    if os.name != "nt":
        return {"status": "SKIP", "detail": "非 Windows 环境，未检查注册表中的 WebView2 Runtime。"}
    try:
        import winreg  # type: ignore
    except ImportError:
        return {"status": "INFO", "detail": "当前运行时不含 winreg，跳过 WebView2 Runtime 探测。"}

    guid = "{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    locs = [
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{guid}", "HKLM-WOW6432"),
        (winreg.HKEY_LOCAL_MACHINE, rf"SOFTWARE\Microsoft\EdgeUpdate\Clients\{guid}", "HKLM"),
        (winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\EdgeUpdate\Clients\{guid}", "HKCU"),
    ]
    for hive, subkey, label in locs:
        try:
            with winreg.OpenKey(hive, subkey) as key:
                pv, _ = winreg.QueryValueEx(key, "pv")
                if pv and str(pv) != "0.0.0.0":
                    return {"status": "PASS", "detail": f"检测到 WebView2 Runtime {pv}（{label}）"}
        except OSError:
            continue
    return {
        "status": "INFO",
        "detail": "未在常规注册表路径检测到 Evergreen WebView2 Runtime；打开图形窗口前如提示缺失需先安装（本次未联网）。",
    }


def create_sqlite_team_db(db_path: Path, user_version: int, body: dict[str, Any]) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    try:
        conn.execute("CREATE TABLE team(id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        conn.execute(
            "INSERT INTO team(id, body) VALUES (1, ?)",
            (json.dumps(body, ensure_ascii=False, separators=(",", ":")),),
        )
        conn.execute(f"PRAGMA user_version = {int(user_version)}")
        conn.commit()
    finally:
        conn.close()


def read_sqlite_meta(db_path: Path) -> tuple[int, str, dict[str, Any]]:
    uri = db_path.resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        ver = int(conn.execute("PRAGMA user_version").fetchone()[0])
        ic = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
        row = conn.execute("SELECT body FROM team WHERE id=1").fetchone()
        body = json.loads(row[0]) if row else {}
        return ver, ic, body
    finally:
        conn.close()


def write_reports(out_dir: Path, stamp: str, report: dict[str, Any]) -> tuple[Path, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    txt_path = out_dir / f"Windows自检结果-{stamp}.txt"
    json_path = out_dir / f"Windows自检结果-{stamp}.json"

    lines = [
        "============================================================",
        "河狸工坊 · Windows 独立安装离线自检结果",
        "============================================================",
        f"总体结论: {report['overall']}",
        f"执行时间: {report['timestamp']}",
        f"运行平台: {report['platform']}",
        f"运行模式: {report['runtime_mode_note']}",
        f"程序目录: {report['app_dir']}",
        f"Python 路径: {report['python_exe']}",
        f"隔离运行目录: {report['run_dir'] or '（未创建）'}",
        f"验收边界: {report['scope_note']}",
        "------------------------------------------------------------",
    ]
    for item in report["checks"]:
        lines.append(f"[{item['status']}] {item['id']} {item['title']}")
        lines.append(f"       {item['detail']}")
    lines.extend(
        [
            "------------------------------------------------------------",
            f"JSON 详单: {json_path.name}",
            "提示：本脚本不删除任何文件；确认结果后可手动删除本次「自测运行-...」临时目录。",
            "",
        ]
    )

    with txt_path.open("x", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))
    with json_path.open("x", encoding="utf-8", newline="\n") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
    return txt_path, json_path


def find_group(groups: list[dict[str, Any]], key: str) -> dict[str, Any]:
    for g in groups:
        if g.get("id") == key:
            return g
    raise AssertionError(f"未找到规则分组: {key}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="河狸工坊 Windows 独立安装离线自检")
    parser.add_argument("positional_app_dir", nargs="?", help="可选：程序包目录（支持拖放目录到 .cmd）")
    parser.add_argument("--app-dir", help="显式指定程序包目录")
    parser.add_argument("--data-dir", help="显式指定空库测试目录（若已含数据库文件将直接拒绝退出）")
    parser.add_argument("--out-dir", help="验收结果输出目录（默认：当前用户的河狸工坊自检目录）")
    parser.add_argument("--work-dir", help="临时隔离运行目录所在父目录（默认：当前用户的河狸工坊自检目录）")
    parser.add_argument(
        "--python-override",
        help="仅用于非 Windows 宿主机校验脚本逻辑；默认严格使用包内 runtime/python.exe",
    )
    parser.add_argument("--no-pause", action="store_true", help="由 .cmd 使用，脚本本身忽略")
    args = parser.parse_args(argv)

    script_path = Path(__file__).resolve()
    script_dir = script_path.parent
    stamp = f"{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{secrets.token_hex(2)}"
    local = os.environ.get("LOCALAPPDATA", "")
    default_out = Path(local) / "河狸工坊" / "自检" if os.name == "nt" and Path(local).is_absolute() else script_dir
    out_dir = Path(args.out_dir).expanduser().resolve() if args.out_dir else default_out
    work_parent = Path(args.work_dir).expanduser().resolve() if args.work_dir else out_dir

    checks: list[dict[str, Any]] = []

    def add(cid: str, title: str, status: str, detail: str) -> None:
        checks.append({"id": cid, "title": title, "status": status, "detail": detail})
        print(f"[{status}] {cid} {title}: {detail}")

    using_override = bool(args.python_override)
    runtime_mode = "host_python_override_NOT_WINDOWS" if using_override else "bundled_runtime"
    runtime_mode_note = (
        "宿主机 Python 覆盖（非 Windows 包内运行时，仅验证脚本逻辑，不可当 Windows 真机验收）"
        if using_override
        else "包内 runtime/python.exe（离线独立运行）"
    )

    report: dict[str, Any] = {
        "overall": "FAIL",
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "runtime_mode": runtime_mode,
        "runtime_mode_note": runtime_mode_note,
        "scope_note": (
            "本自检通过包内 Python 以 -I -B 调用 core/panel.py，仅使用虚构数据，"
            "不联网、不调用真实模型、不启动 WebView2 图形界面，也不替代 Windows 真机界面验收。"
        ),
        "app_dir": "",
        "python_exe": "",
        "run_dir": "",
        "checks": checks,
    }

    try:
        # 若显式传入 --data-dir，先严格拒绝已有用户数据库（在创建任何目录前拦截）
        explicit_data_dir: Path | None = None
        if args.data_dir:
            explicit_data_dir = Path(args.data_dir).expanduser().resolve()
            if explicit_data_dir.name not in ("工坊数据", "自测数据"):
                add(
                    "00",
                    "校验指定数据目录名称",
                    "FAIL",
                    f"拒绝运行：--data-dir 末级目录名必须为「工坊数据」或「自测数据」，当前为 {explicit_data_dir}",
                )
                return _finish(out_dir, stamp, report, 3)
            hits = has_existing_db(explicit_data_dir)
            if hits:
                add(
                    "00",
                    "拒绝覆盖已有用户数据库",
                    "FAIL",
                    f"拒绝运行：目标目录已存在数据库文件，未做任何写入或覆盖：{', '.join(hits)}",
                )
                return _finish(out_dir, stamp, report, 4)

        app_dir = locate_app_dir(script_dir, args.app_dir or args.positional_app_dir)
        report["app_dir"] = str(app_dir)

        if explicit_data_dir is not None and explicit_data_dir in (
            (app_dir / "工坊数据").resolve(),
            (script_dir / "工坊数据").resolve(),
        ):
            hits = has_existing_db(explicit_data_dir)
            if hits:
                add("00", "拒绝覆盖已有用户数据库", "FAIL", f"拒绝写入已有用户库: {', '.join(hits)}")
                return _finish(out_dir, stamp, report, 4)

        if using_override:
            py_exe = Path(args.python_override).expanduser().resolve()
        else:
            py_exe = (app_dir / "runtime" / "python.exe").resolve()
        report["python_exe"] = str(py_exe)
        panel_py = (app_dir / "core" / "panel.py").resolve()

        # 预先快照可能存在的真实用户目录（只读，绝不写入）
        watch_dirs = []
        for cand in (app_dir / "工坊数据", script_dir / "工坊数据"):
            rc = cand.resolve()
            if rc not in watch_dirs:
                watch_dirs.append(rc)
        before_snaps = {str(d): snapshot_dir(d) for d in watch_dirs}

        # Step 1: 包结构与运行时核验
        missing_pe = [
            rel
            for rel in REQUIRED_PE
            if not (app_dir / rel).is_file() or (app_dir / rel).read_bytes()[:2] != b"MZ"
        ]
        missing_files = [rel for rel in REQUIRED_FILES if not (app_dir / rel).is_file()]
        ms_licenses = [
            p.name
            for p in sorted(app_dir.iterdir(), key=lambda x: x.name)
            if p.is_file()
            and p.name.lower().startswith("microsoft.")
            and ("LICENSE" in p.name.upper() or "NOTICES" in p.name.upper())
        ]
        dirty_items: list[str] = []
        for item in app_dir.rglob("*"):
            rel_parts = item.relative_to(app_dir).parts
            if rel_parts and (rel_parts[0] in ("工坊数据", "自测数据") or rel_parts[0].startswith("自测运行-")):
                continue
            if item.name in (".env", "panel.json", "__pycache__", ".DS_Store") or item.name.startswith("._"):
                dirty_items.append(item.relative_to(app_dir).as_posix())
            elif item.is_file() and item.suffix.lower() in (".log", ".sqlite3", ".db"):
                dirty_items.append(item.relative_to(app_dir).as_posix())

        if missing_pe or missing_files or not ms_licenses or dirty_items:
            detail_parts = []
            if missing_pe:
                detail_parts.append(f"缺/异常PE={missing_pe}")
            if missing_files:
                detail_parts.append(f"缺文件={missing_files}")
            if not ms_licenses:
                detail_parts.append("缺 Microsoft 许可文件")
            if dirty_items:
                detail_parts.append(f"含多余/敏感文件={dirty_items[:10]}")
            add("01", "包结构与许可检查", "FAIL", "；".join(detail_parts))
            return _finish(out_dir, stamp, report, 1)
        existing_notes = [
            f"{p}（{len(s['files'])} 文件，将保持只读不触碰）"
            for p, s in before_snaps.items()
            if s["exists"]
        ]
        extra_note = f"；检测到已有目录：{'、'.join(existing_notes)}" if existing_notes else "；未发现已有 工坊数据"
        add(
            "01",
            "包结构与许可检查",
            "PASS",
            f"5 个 PE 头为 MZ，必备文件齐全，Microsoft 许可 {len(ms_licenses)} 项{extra_note}",
        )

        # 验证运行时可执行
        if not py_exe.is_file():
            add("01b", "包内运行时探测", "FAIL", f"找不到 Python 可执行文件: {py_exe}")
            return _finish(out_dir, stamp, report, 1)
        try:
            probe = subprocess.run(
                [
                    str(py_exe),
                    "-I",
                    "-B",
                    "-c",
                    "import json, sqlite3, sys; print(json.dumps({'py': sys.version.split()[0], 'sqlite': sqlite3.sqlite_version}))",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                cwd=str(app_dir),
                timeout=15,
            )
        except OSError as exc:
            add("01b", "包内运行时探测", "FAIL", f"无法执行 {py_exe}: {type(exc).__name__}: {exc}")
            return _finish(out_dir, stamp, report, 1)
        if probe.returncode != 0:
            add(
                "01b",
                "包内运行时探测",
                "FAIL",
                f"退出码 {probe.returncode}: {probe.stderr.decode('utf-8', 'replace').strip()[:200]}",
            )
            return _finish(out_dir, stamp, report, 1)
        rt_info = json.loads(probe.stdout.decode("utf-8", "replace"))
        add(
            "01b",
            "包内运行时探测",
            "PASS",
            f"Python {rt_info['py']} / SQLite {rt_info['sqlite']}（模式：{runtime_mode}）",
        )

        wv2_info = check_webview2_registry()
        add("01c", "WebView2 Runtime 环境探测（信息项）", wv2_info["status"], wv2_info["detail"])

        # 创建唯一隔离运行目录（目录名自带空格、中文与括号，主动验证路径兼容性）
        work_parent.mkdir(parents=True, exist_ok=True)
        run_dir = work_parent / f"自测运行-{stamp} 中文 空格 (隔离)"
        run_dir.mkdir(exist_ok=False)
        report["run_dir"] = str(run_dir)

        fake_home = run_dir / "00 隔离 宿主HOME"
        fake_home.mkdir()
        canary_home = fake_home / "canary-legion-home"

        # Step 2: 空库初始化
        if explicit_data_dir is not None:
            empty_data = explicit_data_dir
            empty_data.mkdir(parents=True, exist_ok=True)
        else:
            empty_data = run_dir / "01 空库 测试 含空格与中文" / "自测数据"
        assert not (empty_data / "legion.sqlite3").exists(), "空库测试目录意外已含数据库"

        rc, ans0, out0, err0 = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 1, "op": "state"}
        )
        if rc != 0 or not ans0 or not ans0.get("ok"):
            add("02", "空库初始化（中空格路径）", "FAIL", f"rc={rc} out={out0[:200]} err={err0[:200]}")
            return _finish(out_dir, stamp, report, 1)
        d0 = ans0["data"]
        assert d0["rev"] == 0 and d0["seq"] == 0, f"初始版本异常: rev={d0['rev']} seq={d0['seq']}"
        assert d0["paused"] is False and d0["active"] is None and d0["draft"] is None, "空库初始字段非空"
        assert d0["jobs"] == [] and len(d0["groups"]) == 7, "空库工单或规则分组数量异常"
        assert all(g["origin"] == "default" for g in d0["groups"]), "空库规则 origin 非 default"
        db0 = empty_data / "legion.sqlite3"
        assert db0.is_file(), "未生成 legion.sqlite3"
        ver0, ic0, _ = read_sqlite_meta(db0)
        assert ver0 == 3 and ic0 == "ok", f"SQLite 元数据异常: version={ver0} integrity={ic0}"
        assert not canary_home.exists(), "违规写入了 LEGION_HOME 诱饵目录"
        add(
            "02",
            "空库初始化（中空格路径）",
            "PASS",
            f"在「{empty_data.parent.name}/自测数据」建库成功：rev=0 seq=0 规则7组 schema=v3 integrity=ok，未触碰 LEGION_HOME",
        )

        # Step 3: 草稿保存与重启读回（新进程）
        rc, ans1, out1, err1 = call_panel(
            py_exe,
            panel_py,
            app_dir,
            fake_home,
            empty_data,
            canary_home,
            {"id": 2, "op": "draft", "team": FICTIONAL_TEAM, "rev": d0["rev"], "seq": d0["seq"]},
        )
        assert rc == 0 and ans1 and ans1.get("ok"), f"草稿保存失败: rc={rc} out={out1[:200]} err={err1[:200]}"
        d1 = ans1["data"]
        assert d1["draft"] == FICTIONAL_TEAM and d1["active"] is None and d1["seq"] == 1, "草稿返回内容异常"

        rc, ans1r, out1r, err1r = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 3, "op": "state"}
        )
        assert rc == 0 and ans1r and ans1r.get("ok"), f"草稿重启读回失败: {out1r[:200]} {err1r[:200]}"
        d1r = ans1r["data"]
        assert d1r["draft"] == FICTIONAL_TEAM and d1r["active"] is None and d1r["seq"] == 1, "重启后草稿不一致"
        add("03", "草稿保存与重启读回", "PASS", "虚构分工草稿写入后 seq 0→1，active 保持为空，新进程重启读回一致")

        # Step 4: 规则保存与重启读回（state + guide 双口径）
        rc, ans2, out2, err2 = call_panel(
            py_exe,
            panel_py,
            app_dir,
            fake_home,
            empty_data,
            canary_home,
            {"id": 4, "op": "rule", "key": "lead", "text": CUSTOM_RULE_TEXT, "rev": d1r["rev"]},
        )
        assert rc == 0 and ans2 and ans2.get("ok"), f"规则保存失败: {out2[:200]} {err2[:200]}"
        d2 = ans2["data"]
        g2 = find_group(d2["groups"], "lead")
        assert g2["text"] == CUSTOM_RULE_TEXT and g2["origin"] == "user", "规则保存返回值不符"
        assert d2["rev"] > d1r["rev"] and d2["digest"] != d0["digest"], "规则保存未推进 rev 或摘要"

        rc, ans2r, out2r, err2r = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 5, "op": "state"}
        )
        assert rc == 0 and ans2r and ans2r.get("ok"), f"规则重启 state 读回失败: {out2r[:200]} {err2r[:200]}"
        d2r = ans2r["data"]
        g2r = find_group(d2r["groups"], "lead")
        assert g2r["text"] == CUSTOM_RULE_TEXT and g2r["origin"] == "user", "重启 state 规则不符"
        assert d2r["draft"] == FICTIONAL_TEAM, "保存规则后既有草稿被意外改动"

        rc, ans2g, out2g, err2g = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 6, "op": "guide"}
        )
        assert rc == 0 and ans2g and ans2g.get("ok"), f"规则重启 guide 读回失败: {out2g[:200]} {err2g[:200]}"
        g2g = find_group(ans2g["data"]["groups"], "lead")
        assert g2g["text"] == CUSTOM_RULE_TEXT, "重启 guide 规则不符"
        assert ans2g["data"]["snapshot"]["sha256"] == d2r["digest"], "state 与 guide 规则摘要不一致"
        add(
            "04",
            "规则保存与重启读回",
            "PASS",
            f"lead 规则写入后 rev 0→{d2r['rev']}，digest 已更新，新进程 state 与 guide 读回一致且保留草稿",
        )

        # Step 5: 暂停/恢复状态重启读回
        rc, ap1, _, _ = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 7, "op": "pause", "paused": True}
        )
        assert rc == 0 and ap1 and ap1.get("ok") and ap1["data"]["paused"] is True, "暂停失败"
        rc, ap1r, _, _ = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 8, "op": "state"}
        )
        assert rc == 0 and ap1r and ap1r.get("ok") and ap1r["data"]["paused"] is True, "暂停重启读回失败"
        rc, ap2, _, _ = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 9, "op": "pause", "paused": False}
        )
        assert rc == 0 and ap2 and ap2.get("ok") and ap2["data"]["paused"] is False, "恢复失败"
        rc, ap2r, _, _ = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 10, "op": "state"}
        )
        assert rc == 0 and ap2r and ap2r.get("ok") and ap2r["data"]["paused"] is False, "恢复重启读回失败"
        add("05", "暂停与恢复重启读回", "PASS", "pause=true 与 pause=false 经新进程重启读回均一致")

        # Step 6: 旧数据与冲突保护（乐观锁 + v2 备份迁移 + v99 拒绝 + 未结清 v2 拒绝）
        cur_state = ap2r["data"]
        rc, stale_d, _, _ = call_panel(
            py_exe,
            panel_py,
            app_dir,
            fake_home,
            empty_data,
            canary_home,
            {"id": 11, "op": "draft", "team": STALE_TEAM, "rev": 0, "seq": 0},
        )
        assert rc == 0 and stale_d and stale_d.get("ok") is False, f"过期草稿未被拒绝: {stale_d}"

        rc, stale_r, _, _ = call_panel(
            py_exe,
            panel_py,
            app_dir,
            fake_home,
            empty_data,
            canary_home,
            {"id": 12, "op": "rule", "key": "lead", "text": "应被拒绝的旧版覆盖", "rev": 0},
        )
        assert rc == 0 and stale_r and stale_r.get("ok") is False, f"过期规则未被拒绝: {stale_r}"

        rc, after_stale, _, _ = call_panel(
            py_exe, panel_py, app_dir, fake_home, empty_data, canary_home, {"id": 13, "op": "state"}
        )
        assert rc == 0 and after_stale and after_stale.get("ok"), "冲突后重读失败"
        assert after_stale["data"]["draft"] == FICTIONAL_TEAM, "冲突草稿污染了原草稿"
        assert find_group(after_stale["data"]["groups"], "lead")["text"] == CUSTOM_RULE_TEXT, "冲突规则污染了原规则"
        assert after_stale["data"]["rev"] == cur_state["rev"] and after_stale["data"]["seq"] == cur_state["seq"]

        # 6b: 旧版 schema v2 自动备份并保留内容
        v2_dir = run_dir / "02 旧版v2 备份保留" / "自测数据"
        v2_db = v2_dir / "legion.sqlite3"
        v2_body = {
            "members": [],
            "sources": [],
            "lead": "",
            "prefer": "",
            "review": "",
            "previous": "",
            "days": 0,
            "until": 0,
            "jobs": [],
            "tickets": [],
            "rev": 5,
            "panelSeq": 2,
            "paused": False,
            "projects": [],
            "workshopVersion": 2,
            "rules": {"lead": "旧版v2规则-必须保留"},
            "panelDraft": FICTIONAL_TEAM,
        }
        create_sqlite_team_db(v2_db, 2, v2_body)
        rc, v2_ans, v2_out, v2_err = call_panel(
            py_exe, panel_py, app_dir, fake_home, v2_dir, canary_home, {"id": 14, "op": "state"}
        )
        assert rc == 0 and v2_ans and v2_ans.get("ok"), f"旧版 v2 迁移失败: {v2_out[:200]} {v2_err[:200]}"
        assert find_group(v2_ans["data"]["groups"], "lead")["text"] == "旧版v2规则-必须保留"
        assert v2_ans["data"]["draft"] == FICTIONAL_TEAM
        assert v2_ans["data"]["rev"] == 5 and v2_ans["data"]["seq"] == 2
        v2_new_ver, v2_ic, _ = read_sqlite_meta(v2_db)
        assert v2_new_ver == 3 and v2_ic == "ok", "v2 升级后版本或完整性异常"
        backups = sorted(v2_dir.glob("team-*.backup"))
        assert len(backups) == 1, f"未生成唯一迁移前备份: {backups}"
        bk_ver, bk_ic, bk_body = read_sqlite_meta(backups[0])
        assert bk_ver == 2 and bk_ic == "ok" and bk_body["rules"]["lead"] == "旧版v2规则-必须保留"

        # 6c: 更高版 schema v99 拒绝读写且零字节修改
        v99_dir = run_dir / "03 更高版v99 拒绝" / "自测数据"
        v99_db = v99_dir / "legion.sqlite3"
        create_sqlite_team_db(v99_db, 99, {"rev": 99})
        v99_hash_before = sha256_file(v99_db)
        rc, v99_ans, _, _ = call_panel(
            py_exe, panel_py, app_dir, fake_home, v99_dir, canary_home, {"id": 15, "op": "state"}
        )
        assert rc == 0 and v99_ans and v99_ans.get("ok") is False, f"v99 未被拒绝: {v99_ans}"
        assert sha256_file(v99_db) == v99_hash_before, "v99 数据库字节发生变化"

        # 6d: 含未结清项的旧版 v2 拒绝升级且零字节修改
        busy_dir = run_dir / "03b 未结清v2 拒绝" / "自测数据"
        busy_db = busy_dir / "legion.sqlite3"
        create_sqlite_team_db(busy_db, 2, {**v2_body, "unresolved": [{"id": "fixture-open"}]})
        busy_hash_before = sha256_file(busy_db)
        rc, busy_ans, _, _ = call_panel(
            py_exe, panel_py, app_dir, fake_home, busy_dir, canary_home, {"id": 16, "op": "state"}
        )
        assert rc == 0 and busy_ans and busy_ans.get("ok") is False, f"未结清 v2 未被拒绝: {busy_ans}"
        assert sha256_file(busy_db) == busy_hash_before, "未结清 v2 数据库字节发生变化"

        add(
            "06",
            "旧数据与冲突不覆盖",
            "PASS",
            "过期 seq 草稿与过期 rev 规则均被拒绝；v2 旧库自动备份（team-*.backup）并保留规则/草稿；"
            "v99 与未结清 v2 均被拒绝且 SHA-256 逐字节未变",
        )

        # Step 7: 拒绝覆盖已有用户数据库 + 非隔离目录名拦截 + 真实工坊数据只读核验
        guard_data = run_dir / "04 已有用户库 防覆盖" / "工坊数据"
        guard_data.mkdir(parents=True)
        guard_db = guard_data / "legion.sqlite3"
        guard_db.write_bytes(b"SENTINEL-EXISTING-USER-DB-DO-NOT-OVERWRITE\n")
        guard_hash_before = sha256_file(guard_db)
        guard_out = run_dir / "04 已有用户库 防覆盖" / "拒绝回执"
        guard_cmd = [
            str(Path(sys.executable).resolve()),
            "-I",
            "-B",
            "-X",
            "utf8",
            str(script_path),
            "--app-dir",
            str(app_dir),
            "--data-dir",
            str(guard_data),
            "--out-dir",
            str(guard_out),
            "--no-pause",
        ]
        if using_override:
            guard_cmd.extend(["--python-override", str(py_exe)])
        guard_proc = subprocess.run(
            guard_cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            cwd=str(script_dir),
            timeout=30,
        )
        assert guard_proc.returncode == 4, (
            f"指定已有库未按预期拒绝（rc={guard_proc.returncode}）: "
            f"{guard_proc.stdout.decode('utf-8', 'replace')[:200]}"
        )
        assert sha256_file(guard_db) == guard_hash_before, "已有用户库哨兵文件被改动"

        # 7b: 非法末级目录名被 panel.py 拒绝
        bad_dir = run_dir / "05 非隔离目录名"
        rc, bad_ans, _, _ = call_panel(
            py_exe, panel_py, app_dir, fake_home, bad_dir, canary_home, {"id": 17, "op": "state"}
        )
        assert rc == 0 and bad_ans and bad_ans.get("ok") is False, f"非法目录名未被拒绝: {bad_ans}"
        assert not (bad_dir / "legion.sqlite3").exists(), "非法目录下意外生成了数据库"

        # 7c: 真实工坊数据目录与诱饵目录零变更
        after_snaps = {str(d): snapshot_dir(d) for d in watch_dirs}
        assert after_snaps == before_snaps, "真实 工坊数据 目录状态在自检前后发生变化"
        assert not canary_home.exists(), "诱饵 LEGION_HOME 目录被创建"
        assert not (fake_home / "AppData").exists(), "隔离 AppData 目录被意外写入"

        add(
            "07",
            "已有用户库防覆盖与隔离核验",
            "PASS",
            "对含已有 legion.sqlite3 的 --data-dir 拒绝退出（rc=4）且哨兵 SHA-256 未变；"
            "非「工坊数据/自测数据」目录被 panel.py 拦截；真实 工坊数据 与诱饵目录零改动",
        )

        report["overall"] = "PASS (HOST_PYTHON_OVERRIDE)" if using_override else "PASS"
        return _finish(out_dir, stamp, report, 0)

    except Exception as exc:
        add("99", "未捕获异常或断言失败", "FAIL", f"{type(exc).__name__}: {exc}")
        report["overall"] = "FAIL"
        return _finish(out_dir, stamp, report, 1)


def _finish(out_dir: Path, stamp: str, report: dict[str, Any], code: int) -> int:
    try:
        txt_path, json_path = write_reports(out_dir, stamp, report)
        print(f"验收结果已写入: {txt_path}")
        print(f"JSON 详单已写入: {json_path}")
    except OSError as exc:
        print(f"[警告] 无法写入验收结果文件到 {out_dir}: {exc}", file=sys.stderr)
        if code == 0:
            return 5
    return code


if __name__ == "__main__":
    raise SystemExit(main())
