"""Offline isolated verification for native_hosts, host_context, host_stdio, and host_hook.

- Uses ONLY workspace-local `验证/iso_native_hosts/` (never system temp dirs).
- Never deletes any file or directory (leave temp artifacts for caller cleanup).
- Never touches real user configs, real sessions, or non-loopback network hosts.
- Run with: `python3.12 -B -m unittest -v 验证/test_native_hosts.py`
"""

from __future__ import annotations

import contextlib
import copy
import json
import os
import socket
import subprocess
import sys
import threading
import time
import unittest
import uuid
from pathlib import Path
from typing import Any
from unittest import mock

WORK_ROOT = Path(__file__).resolve().parent.parent
VERIFY_DIR = WORK_ROOT / "验证"
CORE_DIR = WORK_ROOT / "源码" / "core"

if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

ISO_ROOT = (VERIFY_DIR / "iso_native_hosts").resolve()
ISO_ROOT.mkdir(parents=True, exist_ok=True)
RUN_ROOT = ISO_ROOT / f"run_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}_{uuid.uuid4().hex[:6]}"
RUN_ROOT.mkdir(parents=True, exist_ok=False)

# Guard against accidental non-loopback outbound sockets during the test run.
_ORIG_CREATE_CONN = socket.create_connection


def _loopback_only_connect(address: Any, *args: Any, **kwargs: Any) -> Any:
    host = address[0] if isinstance(address, tuple) and address else ""
    if host not in ("127.0.0.1", "::1"):
        raise AssertionError(f"Blocked non-loopback connection attempt to {address!r}")
    return _ORIG_CREATE_CONN(address, *args, **kwargs)


socket.create_connection = _loopback_only_connect  # type: ignore[assignment]

import channel_book  # noqa: E402
import clients as _clients  # noqa: E402
import extension_bridge  # noqa: E402
import host_context as HC  # noqa: E402
import legion as L  # noqa: E402
import native_hosts as NH  # noqa: E402
import video_jobs  # noqa: E402

KEY_ENV = "BEAVER_KEY_SYNTH_TEST"
FAKE_KEY = "synth-token-not-real-998877"
SECRET_LINE = "INTERNAL-SECRET-DO-NOT-SEND-445566"

_CASE_SEQ = 0


def _next_dir(label: str) -> Path:
    global _CASE_SEQ
    _CASE_SEQ += 1
    safe = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in label)[:40]
    p = RUN_ROOT / f"{_CASE_SEQ:03d}_{safe}"
    p.mkdir(parents=True, exist_ok=False)
    return p.resolve()


class LoopbackLLM:
    """Minimal raw-socket 127.0.0.1:0 OpenAI-compatible chat/completions responder."""

    def __init__(self, handler=None, *, rate_left: int | None = None) -> None:
        self._handler = handler
        self._rate_left = rate_left
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(16)
        self._sock.settimeout(0.1)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self._threads: list[threading.Thread] = []
        self._accept = threading.Thread(target=self._serve, daemon=True)
        self._accept.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1/chat/completions"

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            t = threading.Thread(target=self._handle, args=(conn,), daemon=True)
            t.start()
            self._threads.append(t)

    def _handle(self, conn: socket.socket) -> None:
        try:
            conn.settimeout(3.0)
            buf = bytearray()
            while b"\r\n\r\n" not in buf:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
            head_b, _, rest = bytes(buf).partition(b"\r\n\r\n")
            lines = head_b.decode("latin-1", errors="replace").split("\r\n")
            headers: dict[str, str] = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            cl = int(headers["content-length"]) if headers.get("content-length", "").isdigit() else 0
            body = bytearray(rest)
            while len(body) < cl:
                chunk = conn.recv(min(65536, cl - len(body)))
                if not chunk:
                    break
                body.extend(chunk)
            parsed = json.loads(bytes(body).decode("utf-8")) if body else {}
            req = {"line": lines[0] if lines else "", "headers": headers, "json": parsed, "raw": bytes(body)}
            with self._lock:
                idx = len(self.requests)
                self.requests.append(req)
            if self._handler:
                status, payload = self._handler(req, idx)
            else:
                model = parsed.get("model", "unknown")
                payload = {
                    "id": f"resp-{idx}",
                    "object": "chat.completion",
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {"role": "assistant", "content": f"ok-reply-{idx} from {model}"},
                        }
                    ],
                }
                status = "200 OK"
            out = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            extra = f"X-RateLimit-Remaining-Requests: {self._rate_left}\r\n" if self._rate_left is not None else ""
            frame = (
                f"HTTP/1.1 {status}\r\n"
                "Content-Type: application/json; charset=utf-8\r\n"
                f"{extra}"
                f"Content-Length: {len(out)}\r\n"
                "Connection: close\r\n\r\n"
            ).encode("latin-1") + out
            conn.sendall(frame)
        except Exception:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def close(self) -> None:
        self._stop.set()
        try:
            self._sock.close()
        except OSError:
            pass
        self._accept.join(timeout=1.0)
        for t in self._threads:
            t.join(timeout=1.0)

    def __enter__(self) -> LoopbackLLM:
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()


def _make_team(
    lead_kind: str = "codebuddy",
    lead_model: str = "deepseek-v4.1-flash",
    *,
    helper_kinds: tuple[str, ...] = ("codex",),
    helper_models: dict[str, str] | None = None,
    reviewer_kind: str | None = None,
    reviewer_model: str = "gemini-2.5-pro",
    flags: list[bool] | None = None,
    old: int = 0,
) -> dict[str, Any]:
    kinds = ["codex", "agy", "claude", "codebuddy"]
    defaults = {
        "codex": "gpt-5.4",
        "agy": "gemini-2.5-pro",
        "claude": "claude-sonnet-4-5",
        "codebuddy": "deepseek-v4.1-flash",
    }
    if helper_models:
        defaults.update(helper_models)
    defaults[lead_kind] = lead_model
    if reviewer_kind:
        defaults[reviewer_kind] = reviewer_model

    lead_idx = kinds.index(lead_kind)
    order = [kinds.index(k) for k in helper_kinds]
    enabled = [False] * 4
    roles = [[False, False, False] for _ in range(4)]
    enabled[lead_idx] = True
    roles[lead_idx][0] = True
    for k in helper_kinds:
        idx = kinds.index(k)
        enabled[idx] = True
        roles[idx][1] = True
    rev_idx = -1
    if reviewer_kind:
        rev_idx = kinds.index(reviewer_kind)
        enabled[rev_idx] = True
        roles[rev_idx][2] = True
    catalog = [[defaults[k]] for k in kinds]
    model = [[[0, 0]] * 4 for _ in range(4)]
    return {
        "kinds": kinds,
        "r": [lead_idx, order[0] if order else -1, rev_idx],
        "enabled": enabled,
        "roles": roles,
        "catalog": catalog,
        "model": model,
        "audits": [0, 0, 0, 0],
        "flags": list(flags) if flags is not None else [True, True, True, True, True, True],
        "order": order,
        "review": rev_idx,
        "old": old,
        "term": 0,
        "previous": [],
        "until": 0,
    }


def _snapshot(root: Path) -> dict[str, tuple[str, bytes | str]]:
    if not os.path.lexists(root):
        return {}
    snap: dict[str, tuple[str, bytes | str]] = {}
    for cur, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        files.sort()
        cp = Path(cur)
        for name in dirs:
            p = cp / name
            if p.is_symlink():
                snap[p.relative_to(root).as_posix()] = ("symlink", os.readlink(p))
        for name in files:
            p = cp / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                snap[rel] = ("symlink", os.readlink(p))
            else:
                snap[rel] = ("file", p.read_bytes())
    return snap


class McpClient:
    """Line-delimited JSON-RPC 2.0 subprocess client."""

    def __init__(self, cmd: list[str], env: dict[str, str], cwd: Path) -> None:
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
            cwd=str(cwd),
        )

    def send(self, obj: dict[str, Any]) -> None:
        assert self.proc.stdin is not None
        raw = (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
        self.proc.stdin.write(raw)
        self.proc.stdin.flush()

    def recv(self) -> dict[str, Any]:
        assert self.proc.stdout is not None
        line = self.proc.stdout.readline()
        if not line:
            err = self.proc.stderr.read().decode("utf-8", "replace") if self.proc.stderr else ""
            raise AssertionError(f"MCP server closed stdout unexpectedly; stderr={err!r}")
        return json.loads(line.decode("utf-8"))

    def request(self, req_id: Any, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        self.send(msg)
        return self.recv()

    def call_tool(self, req_id: Any, name: str, arguments: dict[str, Any], meta: dict[str, Any] | None = None) -> dict[str, Any]:
        params: dict[str, Any] = {"name": name, "arguments": arguments}
        if meta is not None:
            params["_meta"] = meta
        return self.request(req_id, "tools/call", params)

    def close(self) -> tuple[int, str]:
        if self.proc.stdin:
            try:
                self.proc.stdin.close()
            except OSError:
                pass
        rc = self.proc.wait(timeout=5)
        err = ""
        if self.proc.stderr and not self.proc.stderr.closed:
            err = self.proc.stderr.read().decode("utf-8", "replace")
            self.proc.stderr.close()
        if self.proc.stdout and not self.proc.stdout.closed:
            self.proc.stdout.close()
        return rc, err

    def __enter__(self) -> McpClient:
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()


class Sandbox:
    def __init__(self, label: str, team: dict[str, Any] | None = None) -> None:
        self.root = _next_dir(label)
        self.fake_home = self.root / "user"
        self.home = self.root / "workshop"
        self.project = self.root / "project"
        self.other_project = self.root / "other_project"
        self.fake_bin = self.root / "bin"
        self.tmp = self.root / "tmp"
        self.codex_home = self.fake_home / ".codex"
        self.qwen_home = self.fake_home / ".qwen"
        for p in (self.fake_home, self.home, self.project, self.other_project, self.fake_bin, self.tmp):
            p.mkdir(parents=True, exist_ok=True)
        (self.project / "note.txt").write_text("demo\n", encoding="utf-8")
        if team is not None:
            with L.use_home(self.home), L.store() as d:
                d["panelActive"] = copy.deepcopy(team)
                d["panelBook"] = 2
                d["paused"] = False
                d["rev"] = 1

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        e = {
            "PATH": str(self.fake_bin),
            "HOME": str(self.fake_home),
            "TMPDIR": str(self.tmp),
            "XDG_CONFIG_HOME": str(self.fake_home / ".config"),
            "CODEX_HOME": str(self.codex_home),
            "QWEN_HOME": str(self.qwen_home),
            "LEGION_HOME": str(self.home),
            "LANG": "en_US.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if extra:
            e.update(extra)
        return e

    @contextlib.contextmanager
    def isolated_env(self, extra: dict[str, str] | None = None):
        with (
            mock.patch.dict(os.environ, self.env(extra), clear=True),
            mock.patch.object(_clients, "paths", return_value=[]),
            mock.patch.object(NH, "_extra_bin_candidates", return_value={}),
        ):
            yield

    def connect(
        self,
        client: str,
        model: str,
        connections: dict[str, dict[str, Any]],
        *,
        calls: int = 5,
        hours: int = 1,
        scope: str | None = None,
        manual: bool | None = None,
    ) -> dict[str, Any]:
        req: dict[str, Any] = {
            "cmd": "preview",
            "client": client,
            "project": str(self.project),
            "model": model,
            "calls": calls,
            "hours": hours,
            "connections": copy.deepcopy(connections),
        }
        if scope is not None:
            req["scope"] = scope
        if manual is not None:
            req["manual"] = manual
        with self.isolated_env():
            prev = NH.panel(self.home, req)
            assert "token" in prev and "summary" in prev
            req["cmd"] = "connect"
            req["token"] = prev["token"]
            return NH.panel(self.home, req)

    def run_hook(self, host: str, grant: str, event: dict[str, Any], *, extra_env: dict[str, str] | None = None) -> dict[str, Any]:
        proc = subprocess.run(
            [
                sys.executable,
                "-IB",
                str(CORE_DIR / "host_hook.py"),
                "--home",
                str(self.home),
                "--host",
                host,
                "--grant",
                grant,
                "--project",
                str(self.project),
            ],
            input=json.dumps(event, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            env=self.env(extra_env),
            cwd=str(self.project),
            timeout=15,
        )
        if proc.returncode != 0:
            raise AssertionError(f"hook exited {proc.returncode}: stderr={proc.stderr.decode('utf-8', 'replace')}")
        return json.loads(proc.stdout.decode("utf-8"))

    def start_stdio(self, host: str, grant: str, *, extra_env: dict[str, str] | None = None) -> McpClient:
        cmd = [
            sys.executable,
            "-IB",
            str(CORE_DIR / "host_stdio.py"),
            "--home",
            str(self.home),
            "--host",
            host,
            "--grant",
            grant,
            "--project",
            str(self.project),
        ]
        return McpClient(cmd, self.env(extra_env), self.project)


def _conn(url: str, model: str, family: str, *, source: str = "src-1", key_env: str | None = None) -> dict[str, Any]:
    c: dict[str, Any] = {
        "url": url,
        "source": source,
        "family": family,
        "models": {model: ["default"]},
        "remaining": None,
        "allow_unknown": True,
        "limit": 1,
    }
    if key_env is not None:
        c["key_env"] = key_env
    return c


class TestNativeHosts(unittest.TestCase):
    def test_panel_list_preview_connect_revoke_and_isolation(self) -> None:
        sb = Sandbox("panel_lifecycle", _make_team("codebuddy", "deepseek-v4.1-flash"))
        # Place only codex and codebuddy fake executables; OpenCode is NOT installed.
        for name in ("codex", "codebuddy"):
            b = sb.fake_bin / name
            b.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            b.chmod(0o755)

        proj_before = _snapshot(sb.project)
        home_before = _snapshot(sb.fake_home)
        conns = {"codex": _conn("http://127.0.0.1:29991/v1/chat/completions", "gpt-5.4", "gpt", key_env=KEY_ENV)}

        with sb.isolated_env({KEY_ENV: FAKE_KEY}):
            listed = NH.panel(sb.home, {"cmd": "list"})
            ids = [c["id"] for c in listed["clients"]]
            self.assertEqual(ids, ["codex", "codebuddy", "qwen", "claude", "agy", "opencode"])
            for c in listed["clients"]:
                self.assertEqual(set(c.keys()), {"id", "name", "detected", "connected", "detail"})
            by_id = {c["id"]: c for c in listed["clients"]}
            self.assertTrue(by_id["codex"]["detected"])
            self.assertTrue(by_id["codebuddy"]["detected"])
            self.assertFalse(by_id["opencode"]["detected"])
            self.assertFalse(by_id["qwen"]["detected"])
            self.assertFalse(by_id["agy"]["connected"])

            # Unsupported / wrong clients rejected.
            for bad_client in ("agy", "opencode", "unknown"):
                with self.assertRaises(ValueError):
                    NH.panel(sb.home, {"cmd": "preview", "client": bad_client, "project": str(sb.project), "model": "deepseek-v4.1-flash", "calls": 3, "hours": 1, "connections": conns})

            # Mismatched client vs adopted lead kind (adopted is codebuddy, try codex).
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {"cmd": "preview", "client": "codex", "project": str(sb.project), "model": "deepseek-v4.1-flash", "calls": 3, "hours": 1, "connections": conns})

            # Mismatched model rejected.
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {"cmd": "preview", "client": "codebuddy", "project": str(sb.project), "model": "wrong-model", "calls": 3, "hours": 1, "connections": conns})

            # Plaintext key / bad key_env / non-loopback http rejected.
            bad_env_conns = {"codex": _conn("http://127.0.0.1:29991/v1/chat/completions", "gpt-5.4", "gpt", key_env="OPENAI_API_KEY")}
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {"cmd": "preview", "client": "codebuddy", "project": str(sb.project), "model": "deepseek-v4.1-flash", "calls": 3, "hours": 1, "connections": bad_env_conns})
            bad_url_conns = {"codex": _conn("http://example.com/v1/chat/completions", "gpt-5.4", "gpt")}
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {"cmd": "preview", "client": "codebuddy", "project": str(sb.project), "model": "deepseek-v4.1-flash", "calls": 3, "hours": 1, "connections": bad_url_conns})
            extra_field_conns = {"codex": {**conns["codex"], "apiKey": "sk-bad"}}
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {"cmd": "preview", "client": "codebuddy", "project": str(sb.project), "model": "deepseek-v4.1-flash", "calls": 3, "hours": 1, "connections": extra_field_conns})

            # Preview succeeds without mutating DB or leaking secret value.
            req = {
                "cmd": "preview",
                "client": "codebuddy",
                "project": str(sb.project),
                "model": "deepseek-v4.1-flash",
                "calls": 3,
                "hours": 2,
                "connections": conns,
            }
            prev = NH.panel(sb.home, req)
            self.assertIn("token", prev)
            self.assertIn("summary", prev)
            self.assertIn("clients", prev)
            self.assertIn(KEY_ENV, prev["summary"])
            self.assertNotIn(FAKE_KEY, prev["summary"])
            self.assertIn("可发：", prev["summary"])
            with L.use_home(sb.home), L.store() as d:
                self.assertFalse(d.get("nativeGrants"))

            # Tampered calls or rev invalidates preview token.
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {**req, "cmd": "connect", "calls": 9, "token": prev["token"]})
            with L.use_home(sb.home), L.store() as d:
                d["rev"] = 2
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {**req, "cmd": "connect", "token": prev["token"]})
            prev2 = NH.panel(sb.home, req)

            # Connect returns instructions and unique grant id; does NOT touch global config or project.
            res = NH.panel(sb.home, {**req, "cmd": "connect", "token": prev2["token"]})
            gid = res["token"]
            self.assertTrue(gid.startswith("nh-codebuddy-"))
            self.assertIn("instructions", res)
            self.assertIn("UserPromptSubmit", res["instructions"])
            self.assertIn(gid, res["instructions"])
            self.assertIn(KEY_ENV, res["instructions"])
            self.assertNotIn(FAKE_KEY, res["instructions"])
            self.assertTrue({c["id"]: c for c in res["clients"]}["codebuddy"]["connected"])

            # Stored in nativeGrants, not beaverGrant; secret value not in SQLite.
            with L.use_home(sb.home), L.store() as d:
                self.assertIsNone(d.get("beaverGrant"))
                g = d["nativeGrants"]["codebuddy"]
                self.assertEqual(g["id"], gid)
                self.assertEqual(g["projects"][str(sb.project)]["scope"], "marked")
                self.assertEqual(g["used"], 0)
                self.assertNotIn(FAKE_KEY, json.dumps(d))

            # Duplicate connect rejected; replay preview token rejected.
            with self.assertRaises(ValueError):
                NH.panel(sb.home, req)
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {**req, "cmd": "connect", "token": prev2["token"]})

            # Seed fake beaver job row to confirm revoke preserves history.
            with L.use_home(sb.home), L.store(with_db=True) as (_d, db):
                db.execute("CREATE TABLE IF NOT EXISTS beaver (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
                db.execute("INSERT INTO beaver VALUES (?, ?)", ("a" * 32, json.dumps({"id": "a" * 32, "status": "accepted"})))

            # Revoke rejects wrong or empty token; accepts exact token (and omitted token via UI).
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {"cmd": "revoke", "client": "codebuddy", "token": "wrong"})
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {"cmd": "revoke", "client": "codebuddy", "token": ""})
            rev_res = NH.panel(sb.home, {"cmd": "revoke", "client": "codebuddy", "token": gid})
            self.assertFalse({c["id"]: c for c in rev_res["clients"]}["codebuddy"]["connected"])

            # Re-connect and revoke with omitted token (extensions.html contract).
            prev3 = NH.panel(sb.home, req)
            NH.panel(sb.home, {**req, "cmd": "connect", "token": prev3["token"]})
            rev_ui = NH.panel(sb.home, {"cmd": "revoke", "client": "codebuddy"})
            self.assertFalse({c["id"]: c for c in rev_ui["clients"]}["codebuddy"]["connected"])

            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                self.assertNotIn("codebuddy", d.get("nativeGrants", {}))
                self.assertIsNotNone(db.execute("SELECT 1 FROM beaver WHERE id=?", ("a" * 32,)).fetchone())

            # Old preview token still cannot connect even after revoke (nativeEpoch bumped).
            with self.assertRaises(ValueError):
                NH.panel(sb.home, {**req, "cmd": "connect", "token": prev2["token"]})

        self.assertEqual(_snapshot(sb.project), proj_before)
        self.assertEqual(_snapshot(sb.fake_home), home_before)

    def test_panel_rejects_old_tool_and_paused_and_unknown_reviewer_family(self) -> None:
        sb_empty = Sandbox("no_team", None)
        conns = {"codex": _conn("http://127.0.0.1:29991/v1/chat/completions", "gpt-5.4", "gpt")}
        with sb_empty.isolated_env():
            with self.assertRaises(ValueError):
                NH.panel(sb_empty.home, {"cmd": "preview", "client": "codebuddy", "project": str(sb_empty.project), "model": "deepseek-v4.1-flash", "calls": 2, "hours": 1, "connections": conns})

        sb_old = Sandbox("old_tool", _make_team("codebuddy", "deepseek-v4.1-flash", old=1))
        with sb_old.isolated_env():
            with self.assertRaises(ValueError):
                NH.panel(sb_old.home, {"cmd": "preview", "client": "codebuddy", "project": str(sb_old.project), "model": "deepseek-v4.1-flash", "calls": 2, "hours": 1, "connections": conns})

        sb_paused = Sandbox("paused_panel", _make_team("codebuddy", "deepseek-v4.1-flash"))
        with L.use_home(sb_paused.home), L.store() as d:
            d["paused"] = True
        with sb_paused.isolated_env():
            with self.assertRaises(ValueError):
                NH.panel(sb_paused.home, {"cmd": "preview", "client": "codebuddy", "project": str(sb_paused.project), "model": "deepseek-v4.1-flash", "calls": 2, "hours": 1, "connections": conns})

        # Unknown lead family with reviewer present is rejected.
        sb_unk = Sandbox("unk_fam_rev", _make_team("codebuddy", "mystery-x1", helper_kinds=("codex",), reviewer_kind="agy"))
        conns_rev = {
            "codex": _conn("http://127.0.0.1:29991/v1/chat/completions", "gpt-5.4", "gpt"),
            "agy": _conn("http://127.0.0.1:29992/v1/chat/completions", "gemini-2.5-pro", "gemini", source="src-2"),
        }
        with sb_unk.isolated_env():
            with self.assertRaises(ValueError):
                NH.panel(sb_unk.home, {"cmd": "preview", "client": "codebuddy", "project": str(sb_unk.project), "model": "mystery-x1", "calls": 2, "hours": 1, "connections": conns_rev})

    def test_authorized_checks_and_real_object_mutation(self) -> None:
        sb = Sandbox("auth_checks", _make_team("codex", "gpt-5.4", helper_kinds=("agy",), flags=[True, True, True, True, False, True]))
        conns = {"agy": _conn("http://127.0.0.1:29993/v1/chat/completions", "gemini-2.5-pro", "gemini")}
        res = sb.connect("codex", "gpt-5.4", conns, calls=4, hours=1, manual=True)
        gid = res["token"]
        base_x = {
            "host": "codex",
            "grant": gid,
            "project": str(sb.project),
            "model": "codex/gpt-5.4",
            "sid": "s1",
            "turn": "t1",
            "cid": "c1",
            "instance": "i1",
        }
        with L.use_home(sb.home), L.store() as d:
            g, p, t = NH.authorized(d, base_x)
            self.assertIs(g, d["nativeGrants"]["codex"])
            self.assertIs(p, g["projects"][str(sb.project)])
            # manual=True forces flags[5] False.
            self.assertEqual(t["flags"], [True, True, True, True, False, False])
            # Narrowing panelActive flags intersects cleanly.
            d["panelActive"]["flags"][1] = False
            _, _, t2 = NH.authorized(d, base_x)
            self.assertFalse(t2["flags"][1])
            d["panelActive"]["flags"][1] = True

            # Bare model without provider/ rejected.
            with self.assertRaises(ValueError):
                NH.authorized(d, {**base_x, "model": "gpt-5.4"})
            # Wrong host / wrong grant / missing host.
            for bad in (
                {**base_x, "host": "codebuddy"},
                {**base_x, "host": "agy"},
                {**base_x, "host": ""},
                {**base_x, "grant": "nh-codex-" + "0" * 32},
                {**base_x, "project": str(sb.other_project)},
            ):
                with self.assertRaises(ValueError):
                    NH.authorized(d, bad)

            # Symlink project rejected.
            sym = sb.root / "proj_link"
            sym.symlink_to(sb.project)
            with self.assertRaises(ValueError):
                NH.authorized(d, {**base_x, "project": str(sym)})

            # Paused rejected.
            d["paused"] = True
            with self.assertRaises(ValueError):
                NH.authorized(d, base_x)
            d["paused"] = False

            # Expired rejected.
            orig_exp = g["expires"]
            g["expires"] = time.time() - 1
            with self.assertRaises(ValueError):
                NH.authorized(d, base_x)
            g["expires"] = orig_exp

            # Old tool enabled rejected (原工具重复发送).
            d["panelActive"]["old"] = 1
            with self.assertRaises(ValueError):
                NH.authorized(d, base_x)
            d["panelActive"]["old"] = 0

            # Legacy Codex globalLink/chatLink rejected.
            d["globalLink"] = {"on": True}
            with self.assertRaises(ValueError):
                NH.authorized(d, base_x)
            d["globalLink"] = {"on": False}
            d["chatLink"] = {"on": True}
            with self.assertRaises(ValueError):
                NH.authorized(d, base_x)
            d["chatLink"] = {"on": False}

            # Lead switched rejected (换主导).
            d["panelActive"]["catalog"][0][0] = "gpt-5.5"
            with self.assertRaises(ValueError):
                NH.authorized(d, base_x)
            d["panelActive"]["catalog"][0][0] = "gpt-5.4"

            # Grant ID collision with beaverGrant rejected.
            d["beaverGrant"] = {"id": gid}
            with self.assertRaises(ValueError):
                NH.authorized(d, base_x)
            d.pop("beaverGrant")

            # Handbook (bookKey) change rejected.
            orig_book = d["panelBook"]
            d["panelBook"] = 0
            with self.assertRaises(ValueError):
                NH.authorized(d, base_x)
            d["panelBook"] = orig_book

            # Missing window credentials rejected when not guide.
            with self.assertRaises(ValueError):
                NH.authorized(d, {k: v for k, v in base_x.items() if k != "sid"})

            # Mutating g persists via store().
            g["used"] = 2

        with L.use_home(sb.home), L.store() as d:
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 2)

    def test_host_stdio_isolated_mode_protocol(self) -> None:
        sb = Sandbox("stdio_iso", _make_team("codex", "gpt-5.4", helper_kinds=("agy",)))
        conns = {"agy": _conn("http://127.0.0.1:29993/v1/chat/completions", "gemini-2.5-pro", "gemini")}
        gid = sb.connect("codex", "gpt-5.4", conns)["token"]

        with sb.start_stdio("codex", gid) as mcp:
            init = mcp.request(1, "initialize", {"protocolVersion": "2024-11-05"})
            self.assertEqual(init["result"]["protocolVersion"], "2024-11-05")
            self.assertIn("tools", init["result"]["capabilities"])
            # Notification produces no response.
            mcp.send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            self.assertEqual(mcp.request(2, "ping")["result"], {})
            tl = mcp.request(3, "tools/list")["result"]["tools"]
            self.assertEqual(len(tl), 1)
            self.assertEqual(tl[0]["name"], "team")
            actions = tl[0]["inputSchema"]["properties"]["action"]["enum"]
            self.assertEqual(actions, ["guide", "work", "bot_discuss", "bot_read", "read", "accept", "repair", "transfer", "video", "video_status"])
            self.assertIs(tl[0]["inputSchema"]["additionalProperties"], False)
            self.assertEqual(mcp.request(4, "resources/list")["result"], {"resources": []})
            self.assertEqual(mcp.request(5, "prompts/list")["result"], {"prompts": []})
            unk = mcp.request(6, "no/such")
            self.assertEqual(unk["error"]["code"], -32601)
            dup = mcp.request(6, "ping")
            self.assertEqual(dup["error"]["code"], -32600)
            # Malformed JSON returns -32700 and server stays alive.
            assert mcp.proc.stdin is not None
            mcp.proc.stdin.write(b"{not-json\n")
            mcp.proc.stdin.flush()
            bad = mcp.recv()
            self.assertEqual(bad["error"]["code"], -32700)
            self.assertEqual(mcp.request(7, "ping")["result"], {})
        rc, _ = mcp.close()
        self.assertEqual(rc, 0)

        # LEGION_WORKER refuses to start.
        proc = subprocess.run(
            [sys.executable, "-IB", str(CORE_DIR / "host_stdio.py"), "--home", str(sb.home), "--host", "codex", "--grant", gid, "--project", str(sb.project)],
            env=sb.env({"LEGION_WORKER": "1"}),
            capture_output=True,
            timeout=5,
        )
        self.assertNotEqual(proc.returncode, 0)

    def test_codebuddy_end_to_end_and_negatives(self) -> None:
        with LoopbackLLM() as llm1, LoopbackLLM() as llm2:
            team = _make_team(
                "codebuddy",
                "deepseek-v4.1-flash",
                helper_kinds=("codex", "claude"),
                helper_models={"codex": "gpt-5.4", "claude": "claude-sonnet-4-5"},
            )
            sb = Sandbox("codebuddy_e2e", team)
            conns = {
                "codex": _conn(llm1.url, "gpt-5.4", "gpt", source="s-codex", key_env=KEY_ENV),
                "claude": _conn(llm2.url, "claude-sonnet-4-5", "claude", source="s-claude"),
            }
            gid = sb.connect("codebuddy", "deepseek-v4.1-flash", conns, calls=3, hours=1)["token"]
            prompt = f"第一行背景 {SECRET_LINE}\n可发：请帮我总结河狸筑坝\n第三行内部备注"
            meta_t1 = {
                "workbuddy.ai/conversationId": "conv-A",
                "workbuddy.ai/requestId": "gen-1",
                "modelId": "deepseek-v4.1-flash",
            }
            meta_t1_c = lambda cid: {**meta_t1, "workbuddy.ai/toolCallId": cid}

            with sb.start_stdio("codebuddy", gid, extra_env={KEY_ENV: FAKE_KEY}) as mcp:
                # Without UserPromptSubmit hook, guide is rejected.
                r0 = mcp.call_tool(1, "team", {"action": "guide"}, meta_t1)["result"]
                self.assertTrue(r0["isError"])

                # Subagent hook is ignored (not recorded).
                self.assertEqual(
                    sb.run_hook("codebuddy", gid, {"hook_event_name": "UserPromptSubmit", "session_id": "conv-A", "generation_id": "gen-1", "model": "deepseek-v4.1-flash", "prompt": prompt, "cwd": str(sb.project), "agent_id": "sub-1"}),
                    {},
                )
                self.assertTrue(mcp.call_tool(2, "team", {"action": "guide"}, meta_t1)["result"]["isError"])

                # Wrong cwd hook is ignored.
                self.assertEqual(
                    sb.run_hook("codebuddy", gid, {"hook_event_name": "UserPromptSubmit", "session_id": "conv-A", "generation_id": "gen-1", "model": "deepseek-v4.1-flash", "prompt": prompt, "cwd": str(sb.other_project)}),
                    {},
                )
                self.assertTrue(mcp.call_tool(3, "team", {"action": "guide"}, meta_t1)["result"]["isError"])

                # Valid UserPromptSubmit hook.
                sb.run_hook("codebuddy", gid, {"hook_event_name": "UserPromptSubmit", "session_id": "conv-A", "generation_id": "gen-1", "model": "deepseek-v4.1-flash", "prompt": prompt, "cwd": str(sb.project)})

                # Conflicting overwrite for same (session_id, generation_id) rejected.
                with self.assertRaises(ValueError):
                    HC.record_prompt(sb.home, "codebuddy", gid, str(sb.project), {"hook_event_name": "UserPromptSubmit", "session_id": "conv-A", "generation_id": "gen-1", "model": "deepseek-v4.1-flash", "prompt": "可发：篡改", "cwd": str(sb.project)})

                # Work before guide rejected.
                rw0 = mcp.call_tool(4, "team", {"action": "work", "parts": [{"slot": 0, "lines": [2]}]}, meta_t1)["result"]
                self.assertTrue(rw0["isError"])
                self.assertEqual(len(llm1.requests), 0)

                # Mismatched modelId vs hook model rejected.
                bad_meta = {**meta_t1, "modelId": "glm-5.3-flash"}
                self.assertTrue(mcp.call_tool(5, "team", {"action": "guide"}, bad_meta)["result"]["isError"])

                # Model smuggling sid/text in arguments rejected.
                self.assertTrue(mcp.call_tool(6, "team", {"action": "guide", "sid": "conv-A"}, meta_t1)["result"]["isError"])

                # Valid guide (with no explicit callId -> rpc fallback works).
                rg = mcp.call_tool(7, "team", {"action": "guide"}, meta_t1)["result"]
                self.assertFalse(rg["isError"], rg)
                g_body = json.loads(rg["content"][0]["text"])
                self.assertEqual(g_body["rev"], 1)
                self.assertIn("[2]", g_body["guide"])

                # Work with non-可发 line rejected (0 HTTP).
                rw_bad = mcp.call_tool(8, "team", {"action": "work", "parts": [{"slot": 0, "lines": [1]}]}, meta_t1_c("cb-1"))["result"]
                self.assertTrue(rw_bad["isError"])
                self.assertEqual(len(llm1.requests), 0)

                # Valid work dispatches to llm1 with Bearer key and NO secret line.
                rw = mcp.call_tool(9, "team", {"action": "work", "parts": [{"slot": 0, "lines": [2]}]}, meta_t1_c("cb-2"))["result"]
                self.assertFalse(rw["isError"], rw)
                jobs = json.loads(rw["content"][0]["text"])
                self.assertEqual(len(jobs), 1)
                j1 = jobs[0]
                self.assertEqual(j1["status"], "received")
                self.assertEqual(j1["model"], "gpt-5.4")
                self.assertEqual(len(llm1.requests), 1)
                self.assertEqual(llm1.requests[0]["headers"].get("authorization"), f"Bearer {FAKE_KEY}")
                sent_text = llm1.requests[0]["json"]["messages"][0]["content"]
                self.assertIn("可发：请帮我总结河狸筑坝", sent_text)
                self.assertNotIn(SECRET_LINE, sent_text)
                self.assertNotIn("第三行内部备注", sent_text)

                # Replaying same toolCallId rejected even with fresh JSON-RPC id.
                r_dup = mcp.call_tool(10, "team", {"action": "read", "job": j1["id"]}, meta_t1_c("cb-2"))["result"]
                self.assertTrue(r_dup["isError"])

                # Different window (conv-B) cannot read conv-A's job (错窗).
                sb.run_hook("codebuddy", gid, {"hook_event_name": "UserPromptSubmit", "session_id": "conv-B", "generation_id": "gen-B1", "model": "deepseek-v4.1-flash", "prompt": "查单", "cwd": str(sb.project)})
                meta_b = {"workbuddy.ai/conversationId": "conv-B", "workbuddy.ai/requestId": "gen-B1", "modelId": "deepseek-v4.1-flash"}
                self.assertFalse(mcp.call_tool(11, "team", {"action": "guide"}, meta_b)["result"]["isError"])
                self.assertTrue(mcp.call_tool(12, "team", {"action": "read", "job": j1["id"]}, meta_b)["result"]["isError"])

                # Repair in same turn (used -> 2).
                rr = mcp.call_tool(13, "team", {"action": "repair", "job": j1["id"], "digest": j1["digest"], "issue": "遗漏"}, meta_t1_c("cb-3"))["result"]
                self.assertFalse(rr["isError"], rr)
                j2 = json.loads(rr["content"][0]["text"])[0]
                self.assertEqual(j2["status"], "received")

                # Transfer in same turn (used -> 3, moves to llm2 / claude-sonnet-4-5).
                rt = mcp.call_tool(14, "team", {"action": "transfer", "job": j2["id"], "digest": j2["digest"]}, meta_t1_c("cb-4"))["result"]
                self.assertFalse(rt["isError"], rt)
                j3 = json.loads(rt["content"][0]["text"])[0]
                self.assertEqual(j3["model"], "claude-sonnet-4-5")
                self.assertEqual(len(llm2.requests), 1)

                # Accept with wrong digest rejected; valid digest accepted.
                self.assertTrue(mcp.call_tool(15, "team", {"action": "accept", "job": j3["id"], "digest": "bad", "basis": "已逐项核对原答一致"}, meta_t1_c("cb-5"))["result"]["isError"])
                ra = mcp.call_tool(16, "team", {"action": "accept", "job": j3["id"], "digest": j3["digest"], "basis": "已逐项核对原答与要求一致"}, meta_t1_c("cb-6"))["result"]
                self.assertFalse(ra["isError"], ra)
                self.assertEqual(json.loads(ra["content"][0]["text"])["status"], "accepted")

                # Calls exhausted (used == 3): new turn work fails, read still works.
                sb.run_hook("codebuddy", gid, {"hook_event_name": "UserPromptSubmit", "session_id": "conv-A", "generation_id": "gen-2", "model": "deepseek-v4.1-flash", "prompt": "可发：再来一条", "cwd": str(sb.project)})
                meta_t2 = {"workbuddy.ai/conversationId": "conv-A", "workbuddy.ai/requestId": "gen-2", "modelId": "deepseek-v4.1-flash"}
                self.assertFalse(mcp.call_tool(17, "team", {"action": "guide"}, meta_t2)["result"]["isError"])
                self.assertTrue(mcp.call_tool(18, "team", {"action": "work", "parts": [{"slot": 0, "lines": [1]}]}, meta_t2)["result"]["isError"])
                r_read = mcp.call_tool(19, "team", {"action": "read"}, meta_t2)["result"]
                self.assertFalse(r_read["isError"], r_read)
                self.assertEqual(json.loads(r_read["content"][0]["text"])["id"], j3["id"])

                # Rev bump between guide and work fails.
                with L.use_home(sb.home), L.store() as d:
                    d["nativeGrants"]["codebuddy"]["calls"] = 10
                    d["rev"] = 2
                self.assertTrue(mcp.call_tool(20, "team", {"action": "read"}, meta_t2)["result"]["isError"])

                # Paused rejects even guide.
                with L.use_home(sb.home), L.store() as d:
                    d["paused"] = True
                self.assertTrue(mcp.call_tool(21, "team", {"action": "guide"}, meta_t2)["result"]["isError"])

                # Narrowing phrase (不要发) in user prompt blocks dispatch.
                with L.use_home(sb.home), L.store() as d:
                    d["paused"] = False
                sb.run_hook("codebuddy", gid, {"hook_event_name": "UserPromptSubmit", "session_id": "conv-A", "generation_id": "gen-3", "model": "deepseek-v4.1-flash", "prompt": "这次先不要发\n可发：草稿", "cwd": str(sb.project)})
                meta_t3 = {"workbuddy.ai/conversationId": "conv-A", "workbuddy.ai/requestId": "gen-3", "modelId": "deepseek-v4.1-flash"}
                self.assertFalse(mcp.call_tool(22, "team", {"action": "guide"}, meta_t3)["result"]["isError"])
                rn = mcp.call_tool(23, "team", {"action": "work", "parts": [{"slot": 0, "lines": [2]}]}, meta_t3)["result"]
                self.assertTrue(rn["isError"])
                self.assertIn("收窄", rn["content"][0]["text"])

            with L.use_home(sb.home), L.store() as d:
                self.assertEqual(d["nativeGrants"]["codebuddy"]["used"], 3)

    def test_codex_rollout_and_hook_paths(self) -> None:
        with LoopbackLLM() as llm:
            team = _make_team("codex", "gpt-5.4", helper_kinds=("agy",))
            sb = Sandbox("codex_e2e", team)
            gid = sb.connect("codex", "gpt-5.4", {"agy": _conn(llm.url, "gemini-2.5-pro", "gemini")})["token"]

            sid = "019c1234-5678-7abc-8def-0123456789ab"
            day_dir = sb.codex_home / "sessions" / "2026" / "12" / "18"
            day_dir.mkdir(parents=True, exist_ok=True)
            # Another window's corrupt & newer rollout file must NOT be opened or break lookup.
            other = day_dir / "rollout-2026-12-18T09-00-00-other-window-9999.jsonl"
            other.write_text("{corrupt-json-other-window\n", encoding="utf-8")

            rollout = day_dir / f"rollout-2026-12-18T08-00-00-{sid}.jsonl"
            prompt = f"背景 {SECRET_LINE}\n可发：检查这段文案"
            work_args = {"action": "work", "parts": [{"slot": 0, "lines": [2]}]}
            records = [
                {"type": "session_meta", "payload": {"id": sid, "cwd": str(sb.project), "source": "cli"}},
                {"type": "event_msg", "payload": {"type": "task_started", "turn_id": "turn-1"}},
                {"type": "turn_context", "payload": {"turn_id": "turn-1", "cwd": str(sb.project), "model": "gpt-5.4"}},
                {"type": "event_msg", "payload": {"type": "user_message", "message": prompt}},
            ]
            rollout.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")

            def _meta(cid: str, tid: str = "turn-1", s: str = sid, sess: str | None = None, model: str = "gpt-5.4") -> dict[str, Any]:
                return {
                    "threadId": s,
                    "sessionId": sess if sess is not None else s,
                    "callId": cid,
                    "x-codex-turn-metadata": {"thread_id": s, "session_id": s, "turn_id": tid, "model": model},
                }

            with sb.start_stdio("codex", gid) as mcp:
                # threadId != sessionId rejected.
                self.assertTrue(mcp.call_tool(1, "team", {"action": "guide"}, _meta("c0", sess="mismatch"))["result"]["isError"])

                # Valid guide.
                rg = mcp.call_tool(2, "team", {"action": "guide"}, _meta("c1"))["result"]
                self.assertFalse(rg["isError"], rg)

                # Append matching function_call and dispatch work.
                records.append({"type": "response_item", "payload": {"type": "function_call", "name": "mcp__beaver__team", "arguments": json.dumps(work_args), "call_id": "c2"}})
                rollout.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
                rw = mcp.call_tool(3, "team", work_args, _meta("c2"))["result"]
                self.assertFalse(rw["isError"], rw)
                self.assertEqual(len(llm.requests), 1)
                self.assertNotIn(SECRET_LINE, llm.requests[0]["json"]["messages"][0]["content"])

                # Mismatched function_call arguments rejected.
                records.append({"type": "response_item", "payload": {"type": "function_call", "name": "mcp__beaver__team", "arguments": json.dumps({"action": "read", "job": "x"}), "call_id": "c3"}})
                rollout.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
                self.assertTrue(mcp.call_tool(4, "team", {"action": "read"}, _meta("c3"))["result"]["isError"])

                # Existing function_call_output rejected.
                records.append({"type": "response_item", "payload": {"type": "function_call_output", "call_id": "c4", "output": "done"}})
                rollout.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
                self.assertTrue(mcp.call_tool(5, "team", {"action": "read"}, _meta("c4"))["result"]["isError"])

                # Closed turn (task_complete) rejected.
                records.append({"type": "event_msg", "payload": {"type": "task_complete", "turn_id": "turn-1"}})
                rollout.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
                self.assertTrue(mcp.call_tool(6, "team", {"action": "guide"}, _meta("c5"))["result"]["isError"])

                # Symlink rollout rejected.
                sid_sym = "019c1234-5678-7abc-8def-000000000001"
                real_f = sb.root / "outside.jsonl"
                real_f.write_text(json.dumps({"type": "session_meta", "payload": {"id": sid_sym, "cwd": str(sb.project)}}) + "\n", encoding="utf-8")
                (day_dir / f"rollout-2026-12-18T08-01-00-{sid_sym}.jsonl").symlink_to(real_f)
                self.assertTrue(mcp.call_tool(7, "team", {"action": "guide"}, _meta("c6", s=sid_sym))["result"]["isError"])

                # Subagent rollout rejected.
                sid_sub = "019c1234-5678-7abc-8def-000000000002"
                (day_dir / f"rollout-2026-12-18T08-02-00-{sid_sub}.jsonl").write_text(
                    "\n".join(
                        json.dumps(r)
                        for r in (
                            {"type": "session_meta", "payload": {"id": sid_sub, "cwd": str(sb.project), "source": {"subagent": "review"}}},
                            {"type": "turn_context", "payload": {"turn_id": "t1", "cwd": str(sb.project), "model": "gpt-5.4"}},
                            {"type": "event_msg", "payload": {"type": "user_message", "message": "可发：x"}},
                        )
                    )
                    + "\n",
                    encoding="utf-8",
                )
                self.assertTrue(mcp.call_tool(8, "team", {"action": "guide"}, _meta("c7", tid="t1", s=sid_sub))["result"]["isError"])

                # Wrong project cwd in session_meta rejected.
                sid_cwd = "019c1234-5678-7abc-8def-000000000003"
                (day_dir / f"rollout-2026-12-18T08-03-00-{sid_cwd}.jsonl").write_text(
                    "\n".join(
                        json.dumps(r)
                        for r in (
                            {"type": "session_meta", "payload": {"id": sid_cwd, "cwd": str(sb.other_project)}},
                            {"type": "turn_context", "payload": {"turn_id": "t1", "cwd": str(sb.other_project), "model": "gpt-5.4"}},
                            {"type": "event_msg", "payload": {"type": "user_message", "message": "可发：x"}},
                        )
                    )
                    + "\n",
                    encoding="utf-8",
                )
                self.assertTrue(mcp.call_tool(9, "team", {"action": "guide"}, _meta("c8", tid="t1", s=sid_cwd))["result"]["isError"])

                # Codex UserPromptSubmit hook path (no rollout needed when cwd verified).
                sid_hk = "019c1234-5678-7abc-8def-000000000004"
                sb.run_hook("codex", gid, {"hook_event_name": "UserPromptSubmit", "session_id": sid_hk, "turn_id": "ht-1", "prompt": "可发：钩子消息", "cwd": str(sb.project)})
                self.assertFalse(mcp.call_tool(10, "team", {"action": "guide"}, _meta("c9", tid="ht-1", s=sid_hk))["result"]["isError"])

    def test_codex_same_turn_question_reply_is_bound_to_beaver_choice(self) -> None:
        sb = Sandbox("codex_same_turn_question")
        sid = "019c1234-5678-7abc-8def-0123456789ac"
        rollout = sb.codex_home / "sessions" / "2026" / "12" / "18" / f"rollout-2026-12-18T08-10-00-{sid}.jsonl"
        rollout.parent.mkdir(parents=True, exist_ok=True)
        answer = "让当前 Codex 对话进入 BOT 模式"
        reply = "<send_user_message_question_reply>\n" + json.dumps(
            [{"questionItemId": "q1", "question": "选择", "answer": answer}], ensure_ascii=False
        ) + "\n</send_user_message_question_reply>"
        records = [
            {"type": "session_meta", "payload": {"id": sid, "cwd": str(sb.project), "source": "cli"}},
            {"type": "event_msg", "payload": {"type": "task_started", "turn_id": "turn-choice"}},
            {"type": "turn_context", "payload": {"turn_id": "turn-choice", "cwd": str(sb.project), "model": "gpt-5.4"}},
            {"type": "event_msg", "payload": {"type": "user_message", "message": "打开BOT模式。"}},
            {"type": "event_msg", "payload": {"type": "user_message", "message": reply}},
        ]
        rollout.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
        got = HC._read_codex_turn_text(
            rollout,
            sid,
            "turn-choice",
            "call-choice",
            "gpt-5.4",
            str(sb.project),
            {"action": "guide"},
        )
        self.assertEqual(got, answer)

        bad = reply.replace(answer, "打开另一个机器人")
        records[-1]["payload"]["message"] = bad
        rollout.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8")
        with self.assertRaises(ValueError):
            HC._read_codex_turn_text(
                rollout,
                sid,
                "turn-choice",
                "call-choice-2",
                "gpt-5.4",
                str(sb.project),
                {"action": "guide"},
            )

    def test_qwen_gate_and_three_hooks(self) -> None:
        with LoopbackLLM() as llm:
            team = _make_team("codebuddy", "qwen3-coder-plus", helper_kinds=("agy",))
            sb = Sandbox("qwen_e2e", team)
            gid = sb.connect("qwen", "qwen3-coder-plus", {"agy": _conn(llm.url, "gemini-2.5-pro", "gemini")})["token"]

            sid = "11111111-2222-3333-4444-555555555555"
            chats = sb.qwen_home / "projects" / "demo" / "chats"
            chats.mkdir(parents=True, exist_ok=True)
            tp = chats / f"{sid}.jsonl"
            prompt = f"私密 {SECRET_LINE}\n可发：千问帮手任务"

            # Unrelated tool returns {} without touching ledger.
            self.assertEqual(sb.run_hook("qwen", gid, {"hook_event_name": "PostToolUse", "tool_name": "read_file"}), {})

            sb.run_hook("qwen", gid, {"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt_id": "p1", "prompt": prompt, "cwd": str(sb.project), "transcript_path": str(tp)})

            with sb.start_stdio("qwen", gid) as mcp:
                # 1. guide
                g_args = {"action": "guide"}
                sb.run_hook("qwen", gid, {"hook_event_name": "PreToolUse", "session_id": sid, "prompt_id": "p1", "tool_call_id": "fc-1", "tool_use_id": "tu-1", "tool_name": "mcp__beaver__team", "tool_input": g_args, "cwd": str(sb.project)})
                gate1 = mcp.call_tool(1, "team", g_args)["result"]["content"][0]["text"]
                self.assertRegex(gate1, r"^gate-[0-9a-f]{32}$")
                self.assertEqual(len(llm.requests), 0)

                rows = [
                    {"uuid": "u-1", "sessionId": sid, "type": "user", "provenance": "real_user", "promptId": "p1", "cwd": str(sb.project), "executionContext": {"modelId": "qwen3-coder-plus"}, "message": {"parts": [{"text": prompt}]}},
                    {"uuid": "a-1", "parentUuid": "u-1", "sessionId": sid, "type": "assistant", "model": "qwen3-coder-plus", "message": {"parts": [{"functionCall": {"id": "fc-1", "name": "mcp__beaver__team", "args": g_args}}]}},
                ]
                tp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

                post1 = sb.run_hook(
                    "qwen",
                    gid,
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": sid,
                        "prompt_id": "p1",
                        "tool_call_id": "fc-1",
                        "tool_use_id": "tu-1",
                        "tool_name": "mcp__beaver__team",
                        "tool_input": g_args,
                        "transcript_path": str(tp),
                        "cwd": str(sb.project),
                        "tool_response": {"llmContent": [{"text": gate1}], "returnDisplay": gate1},
                    },
                )
                ctx1 = json.loads(post1["hookSpecificOutput"]["additionalContext"])
                self.assertEqual(ctx1["rev"], 1)

                # Replaying PostToolUse with same gate1 rejected.
                replay = sb.run_hook(
                    "qwen",
                    gid,
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": sid,
                        "prompt_id": "p1",
                        "tool_call_id": "fc-1",
                        "tool_use_id": "tu-1",
                        "tool_name": "mcp__beaver__team",
                        "tool_input": g_args,
                        "transcript_path": str(tp),
                        "tool_response": {"llmContent": [{"text": gate1}], "returnDisplay": gate1},
                    },
                )
                self.assertIn("stop", json.loads(replay["hookSpecificOutput"]["additionalContext"]))

                # 2. work
                w_args = {"action": "work", "parts": [{"slot": 0, "lines": [2]}]}
                sb.run_hook("qwen", gid, {"hook_event_name": "PreToolUse", "session_id": sid, "prompt_id": "p1", "tool_call_id": "fc-2", "tool_use_id": "tu-2", "tool_name": "mcp__beaver__team", "tool_input": w_args, "cwd": str(sb.project)})
                gate2 = mcp.call_tool(2, "team", w_args)["result"]["content"][0]["text"]
                self.assertEqual(len(llm.requests), 0)
                rows.extend([
                    {"uuid": "r-1", "parentUuid": "a-1", "sessionId": sid, "type": "user", "message": {"parts": [{"functionResponse": {"id": "fc-1", "response": {"ok": True}}}]}},
                    {"uuid": "a-2", "parentUuid": "r-1", "sessionId": sid, "type": "assistant", "model": "qwen3-coder-plus", "message": {"parts": [{"functionCall": {"id": "fc-2", "name": "mcp__beaver__team", "args": w_args}}]}},
                ])
                tp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

                # Mismatched tool_input against gate2 burns nonce and rejects (0 HTTP).
                gate_bad = mcp.call_tool(3, "team", {"action": "read"})["result"]["content"][0]["text"]
                bad_post = sb.run_hook(
                    "qwen",
                    gid,
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": sid,
                        "prompt_id": "p1",
                        "tool_call_id": "fc-2",
                        "tool_use_id": "tu-2",
                        "tool_name": "mcp__beaver__team",
                        "tool_input": w_args,
                        "transcript_path": str(tp),
                        "tool_response": {"llmContent": [{"text": gate_bad}], "returnDisplay": gate_bad},
                    },
                )
                # gate_bad was permanently burned even though args mismatched.
                self.assertIn("stop", json.loads(bad_post["hookSpecificOutput"]["additionalContext"]))
                with L.use_home(sb.home), L.store(with_db=True) as (_d, db):
                    self.assertEqual(db.execute("SELECT used FROM native_host_nonces WHERE nonce=?", (gate_bad,)).fetchone()[0], 1)
                self.assertEqual(len(llm.requests), 0)

                # Subagent PostToolUse rejected.
                gate_ag = mcp.call_tool(4, "team", w_args)["result"]["content"][0]["text"]
                ag_post = sb.run_hook(
                    "qwen",
                    gid,
                    {
                        "hook_event_name": "PostToolUse",
                        "agent_id": "sub-1",
                        "session_id": sid,
                        "prompt_id": "p1",
                        "tool_call_id": "fc-2",
                        "tool_use_id": "tu-2",
                        "tool_name": "mcp__beaver__team",
                        "tool_input": w_args,
                        "transcript_path": str(tp),
                        "tool_response": {"llmContent": [{"text": gate_ag}], "returnDisplay": gate_ag},
                    },
                )
                self.assertIn("stop", json.loads(ag_post["hookSpecificOutput"]["additionalContext"]))

                # Valid PostToolUse dispatches.
                post2 = sb.run_hook(
                    "qwen",
                    gid,
                    {
                        "hook_event_name": "PostToolUse",
                        "session_id": sid,
                        "prompt_id": "p1",
                        "tool_call_id": "fc-2",
                        "tool_use_id": "tu-2",
                        "tool_name": "mcp__beaver__team",
                        "tool_input": w_args,
                        "transcript_path": str(tp),
                        "cwd": str(sb.project),
                        "tool_response": {"llmContent": [{"text": gate2}], "returnDisplay": gate2},
                    },
                )
                ctx2 = json.loads(post2["hookSpecificOutput"]["additionalContext"])
                self.assertEqual(ctx2[0]["status"], "received")
                self.assertEqual(len(llm.requests), 1)
                self.assertNotIn(SECRET_LINE, llm.requests[0]["json"]["messages"][0]["content"])

    def test_claude_gate_and_three_hooks(self) -> None:
        with LoopbackLLM() as llm:
            team = _make_team("claude", "claude-sonnet-4-5", helper_kinds=("agy",))
            sb = Sandbox("claude_e2e", team)
            gid = sb.connect("claude", "claude-sonnet-4-5", {"agy": _conn(llm.url, "gemini-2.5-pro", "gemini")})["token"]

            sid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
            proj_store = sb.fake_home / ".claude" / "projects" / "demo"
            proj_store.mkdir(parents=True, exist_ok=True)
            tp = proj_store / f"{sid}.jsonl"
            prompt = f"隐私 {SECRET_LINE}\n可发：Claude 转交任务"

            sb.run_hook("claude", gid, {"hook_event_name": "UserPromptSubmit", "session_id": sid, "prompt": prompt, "cwd": str(sb.project), "transcript_path": str(tp)})

            with sb.start_stdio("claude", gid) as mcp:
                g_args = {"action": "guide"}
                sb.run_hook("claude", gid, {"hook_event_name": "PreToolUse", "session_id": sid, "tool_use_id": "toolu_1", "tool_name": "mcp__beaver__team", "tool_input": g_args, "cwd": str(sb.project), "transcript_path": str(tp)})
                gate1 = mcp.call_tool(1, "team", g_args)["result"]["content"][0]["text"]
                rows = [
                    {"uuid": "cu-1", "sessionId": sid, "type": "user", "isSidechain": False, "cwd": str(sb.project), "message": {"role": "user", "content": prompt}},
                    {"uuid": "ca-1", "parentUuid": "cu-1", "sessionId": sid, "type": "assistant", "isSidechain": False, "cwd": str(sb.project), "message": {"role": "assistant", "model": "claude-sonnet-4-5", "content": [{"type": "tool_use", "id": "toolu_1", "name": "mcp__beaver__team", "input": g_args}]}},
                ]
                tp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

                # Sidechain session with full hooks & fresh nonce rejected specifically for isSidechain.
                sc_sid = "bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee"
                side_tp = proj_store / f"{sc_sid}.jsonl"
                sb.run_hook("claude", gid, {"hook_event_name": "UserPromptSubmit", "session_id": sc_sid, "prompt": prompt, "cwd": str(sb.project), "transcript_path": str(side_tp)})
                sb.run_hook("claude", gid, {"hook_event_name": "PreToolUse", "session_id": sc_sid, "tool_use_id": "toolu_sc", "tool_name": "mcp__beaver__team", "tool_input": g_args, "cwd": str(sb.project), "transcript_path": str(side_tp)})
                gate_sc = mcp.call_tool(10, "team", g_args)["result"]["content"][0]["text"]
                side_tp.write_text(
                    "\n".join(
                        json.dumps(r, ensure_ascii=False)
                        for r in (
                            {"uuid": "su-1", "sessionId": sc_sid, "type": "user", "isSidechain": False, "cwd": str(sb.project), "message": {"role": "user", "content": prompt}},
                            {"uuid": "sa-1", "parentUuid": "su-1", "sessionId": sc_sid, "type": "assistant", "isSidechain": True, "cwd": str(sb.project), "message": {"role": "assistant", "model": "claude-sonnet-4-5", "content": [{"type": "tool_use", "id": "toolu_sc", "name": "mcp__beaver__team", "input": g_args}]}},
                        )
                    )
                    + "\n",
                    encoding="utf-8",
                )
                bad_sc = sb.run_hook("claude", gid, {"hook_event_name": "PostToolUse", "session_id": sc_sid, "tool_use_id": "toolu_sc", "tool_name": "mcp__beaver__team", "tool_input": g_args, "cwd": str(sb.project), "transcript_path": str(side_tp), "tool_response": gate_sc})
                self.assertIn("侧链", json.loads(bad_sc["hookSpecificOutput"]["additionalContext"])["stop"])

                post1 = sb.run_hook("claude", gid, {"hook_event_name": "PostToolUse", "session_id": sid, "tool_use_id": "toolu_1", "tool_name": "mcp__beaver__team", "tool_input": g_args, "cwd": str(sb.project), "transcript_path": str(tp), "tool_response": [{"type": "text", "text": gate1}]})
                self.assertEqual(json.loads(post1["hookSpecificOutput"]["additionalContext"])["rev"], 1)

                w_args = {"action": "work", "parts": [{"slot": 0, "lines": [2]}]}
                sb.run_hook("claude", gid, {"hook_event_name": "PreToolUse", "session_id": sid, "tool_use_id": "toolu_2", "tool_name": "mcp__beaver__team", "tool_input": w_args, "cwd": str(sb.project), "transcript_path": str(tp)})
                gate2 = mcp.call_tool(2, "team", w_args)["result"]["content"][0]["text"]
                rows.extend([
                    {"uuid": "cr-1", "parentUuid": "ca-1", "sessionId": sid, "type": "user", "isSidechain": False, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": gate1}]}},
                    {"uuid": "ca-2", "parentUuid": "cr-1", "sessionId": sid, "type": "assistant", "isSidechain": False, "cwd": str(sb.project), "message": {"role": "assistant", "model": "claude-sonnet-4-5", "content": [{"type": "tool_use", "id": "toolu_2", "name": "mcp__beaver__team", "input": w_args}]}},
                ])
                tp.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")

                # Wrong transcript filename rejected.
                wrong_tp = proj_store / "other.jsonl"
                wrong_tp.write_text(tp.read_text(encoding="utf-8"), encoding="utf-8")
                bad_fn = sb.run_hook("claude", gid, {"hook_event_name": "PostToolUse", "session_id": sid, "tool_use_id": "toolu_2", "tool_name": "mcp__beaver__team", "tool_input": w_args, "cwd": str(sb.project), "transcript_path": str(wrong_tp), "tool_response": {"content": [{"type": "text", "text": gate2}]}})
                self.assertIn("stop", json.loads(bad_fn["hookSpecificOutput"]["additionalContext"]))

                # Re-mint gate3 for valid call (gate2 was burned on failed check).
                gate3 = mcp.call_tool(3, "team", w_args)["result"]["content"][0]["text"]
                post2 = sb.run_hook("claude", gid, {"hook_event_name": "PostToolUse", "session_id": sid, "tool_use_id": "toolu_2", "tool_name": "mcp__beaver__team", "tool_input": w_args, "cwd": str(sb.project), "transcript_path": str(tp), "tool_response": {"content": [{"type": "text", "text": gate3}]}})
                ctx2 = json.loads(post2["hookSpecificOutput"]["additionalContext"])
                self.assertEqual(ctx2[0]["status"], "received")
                self.assertEqual(len(llm.requests), 1)
                self.assertNotIn(SECRET_LINE, llm.requests[0]["json"]["messages"][0]["content"])

    def test_video_and_slot3_and_extension_bridge(self) -> None:
        with LoopbackLLM(rate_left=7) as llm_work, LoopbackLLM() as llm_rev:
            team = _make_team(
                "codex",
                "gpt-5.4",
                helper_kinds=("codebuddy",),
                helper_models={"codebuddy": "deepseek-v4.1-flash"},
                reviewer_kind="agy",
                reviewer_model="gemini-2.5-pro",
            )
            sb = Sandbox("video_slot3_bridge", team)
            with sb.isolated_env():
                # Test extension_bridge + channel_book integration (including custom /api/paas/v4 path).
                snap_w = channel_book.panel(
                    sb.home,
                    {"cmd": "save", "name": "work-ch", "base": f"http://127.0.0.1:{llm_work.port}/api/paas/v4", "key_env": "", "models": ["deepseek-v4.1-flash"], "kind": "codebuddy"},
                )
                ch_w = next(c["id"] for c in snap_w["channels"] if c["name"] == "work-ch")
                snap_r = channel_book.panel(
                    sb.home,
                    {"cmd": "save", "name": "rev-ch", "base": f"http://127.0.0.1:{llm_rev.port}/v1", "key_env": "", "models": ["gemini-2.5-pro"], "kind": "agy"},
                )
                ch_r = next(c["id"] for c in snap_r["channels"] if c["name"] == "rev-ch")
                channel_book.panel(sb.home, {"cmd": "enable", "channel": ch_w, "enabled": True})
                channel_book.panel(sb.home, {"cmd": "enable", "channel": ch_r, "enabled": True})
                with L.use_home(sb.home):
                    prev = extension_bridge.handle(
                        sb.home,
                        {"section": "hosts", "cmd": "preview", "client": "codex", "project": str(sb.project), "model": "gpt-5.4", "calls": 5, "hours": 1, "channel_ids": [ch_w, ch_r]},
                    )
                    conn_res = extension_bridge.handle(
                        sb.home,
                        {"section": "hosts", "cmd": "connect", "client": "codex", "project": str(sb.project), "model": "gpt-5.4", "calls": 5, "hours": 1, "channel_ids": [ch_w, ch_r], "token": prev["token"]},
                    )
                gid = conn_res["token"]

                # Configure a local video channel (no HTTP happens on chat create; stays pending for approval).
                vsnap = video_jobs.panel(
                    sb.home,
                    {"cmd": "save", "name": "vid-ch", "base": "http://127.0.0.1:29999/v1", "model": "sora-sim", "key_env": KEY_ENV},
                )
                vch = next(c["id"] for c in vsnap["channels"] if c["name"] == "vid-ch")
                video_jobs.panel(sb.home, {"cmd": "enable", "channel": vch, "enabled": True})
                video_jobs.panel(sb.home, {"cmd": "default", "channel": vch})

            ctx_v = {
                "host": "codex",
                "sid": "sid-v1",
                "turn": "turn-v1",
                "model": "codex/gpt-5.4",
                "text": "请帮我生成视频\n可发：一段落日海边镜头",
                "project": str(sb.project),
            }
            HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_v, "cid": "g1"}, {"action": "guide"})

            # Non-matching video prompt rejected by beaver_live.
            with self.assertRaises(ValueError):
                HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_v, "cid": "vbad"}, HC.validate_args({"action": "video", "prompt": "未许可的画面"}))

            # Exact可发 line creates a pending video job via real beaver_live -> video_jobs.chat.
            v_args = HC.validate_args({"action": "video", "prompt": "一段落日海边镜头", "seconds": 4, "size": "1280x720", "rev": 1})
            v_out = HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_v, "cid": "v1"}, v_args)
            self.assertEqual(v_out["status"], "pending")
            v_status = HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_v, "cid": "v2"}, HC.validate_args({"action": "video_status", "job": v_out["id"]}))
            self.assertEqual(v_status["id"], v_out["id"])
            self.assertEqual(v_status["status"], "pending")

            # Other window cannot query this video job.
            ctx_other = {**ctx_v, "sid": "sid-v2", "turn": "turn-v2"}
            HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_other, "cid": "go"}, {"action": "guide"})
            with self.assertRaises(ValueError):
                HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_other, "cid": "vo"}, {"action": "video_status", "job": v_out["id"]})

            # Missing generation intent blocks video.
            ctx_no = {**ctx_v, "turn": "turn-no", "text": "只讨论一下方案\n可发：一段落日海边镜头"}
            HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_no, "cid": "gno"}, {"action": "guide"})
            with self.assertRaises(ValueError):
                HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_no, "cid": "vno"}, {"action": "video", "prompt": "一段落日海边镜头"})

            # slot=3 review without prior source_jobs / matching original text fails via responsibility.py.
            with self.assertRaises(ValueError):
                HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_v, "cid": "r0"}, {"action": "work", "parts": [{"slot": 3, "lines": [2]}]})

            # Produce a slot=0 draft first, then review it via slot=3 with source_jobs.
            ctx_w = {**ctx_v, "turn": "turn-w1", "text": "请写初稿\n可发：河狸筑坝三步"}
            HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_w, "cid": "gw"}, {"action": "guide"})
            w_out = HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_w, "cid": "w1"}, {"action": "work", "parts": [{"slot": 0, "lines": [2]}]})
            draft_job = w_out[0]
            self.assertEqual(draft_job["model"], "deepseek-v4.1-flash")
            with L.use_home(sb.home), L.store() as d:
                src_id = d["nativeGrants"]["codex"]["connections"]["codebuddy"]["source"]
                self.assertEqual(d["nativeGrants"]["codex"]["observed"][src_id]["left"], 7)

            ctx_r = {**ctx_v, "turn": "turn-r1", "text": f"请独立评审\n可发：{draft_job['answer']}"}
            HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_r, "cid": "gr"}, {"action": "guide"})
            r_args = HC.validate_args({"action": "work", "parts": [{"slot": 3, "lines": [2], "source_jobs": [draft_job["id"]]}]})
            rev_out = HC.dispatch_verified(sb.home, gid, "inst-1", {**ctx_r, "cid": "r1"}, r_args)
            self.assertEqual(rev_out[0]["model"], "gemini-2.5-pro")
            self.assertEqual(len(llm_rev.requests), 1)

    def test_cross_host_grant_ids_are_unique(self) -> None:
        sb = Sandbox("multi_host", _make_team("codex", "gpt-5.4", helper_kinds=("agy",)))
        g_codex = sb.connect("codex", "gpt-5.4", {"agy": _conn("http://127.0.0.1:29991/v1/chat/completions", "gemini-2.5-pro", "gemini")})["token"]
        # Switch adopted lead to codebuddy, connect codebuddy while keeping codex record.
        with L.use_home(sb.home), L.store() as d:
            d["panelActive"] = _make_team("codebuddy", "deepseek-v4.1-flash", helper_kinds=("agy",))
            d["rev"] += 1
        g_cb = sb.connect("codebuddy", "deepseek-v4.1-flash", {"agy": _conn("http://127.0.0.1:29992/v1/chat/completions", "gemini-2.5-pro", "gemini")})["token"]
        self.assertNotEqual(g_codex, g_cb)
        with L.use_home(sb.home), L.store() as d:
            # Active lead is codebuddy: codebuddy authorized, old codex grant rejected (换主导).
            NH.authorized(d, {"host": "codebuddy", "grant": g_cb, "project": str(sb.project), "model": "codebuddy/deepseek-v4.1-flash", "guide": True})
            with self.assertRaises(ValueError):
                NH.authorized(d, {"host": "codex", "grant": g_codex, "project": str(sb.project), "model": "codex/gpt-5.4", "guide": True})


if __name__ == "__main__":
    unittest.main()
