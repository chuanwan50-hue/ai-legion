#!/usr/bin/env python3
"""Offline isolated verification suite for 源码/core/channel_book.py.

Runs strictly inside 验证/sandbox/ with python3.12 -B, synthetic configs,
local 127.0.0.1 loopback servers, and strict environment-access guards.
Never deletes files, never contacts the network, and never reads daily configs.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
import hashlib
import http.client
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import stat
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

WORK_ROOT = Path(__file__).resolve().parents[1]
CORE_DIR = WORK_ROOT / "源码" / "core"
SANDBOX_ROOT = WORK_ROOT / "验证" / "sandbox"
RUN_DIR = SANDBOX_ROOT / f"channel_book_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"

RUN_DIR.mkdir(parents=True, exist_ok=True)
_DEFAULT_USER_HOME = RUN_DIR / "user_home"
_DEFAULT_TMP = RUN_DIR / "tmp"
_DEFAULT_USER_HOME.mkdir(exist_ok=True)
_DEFAULT_TMP.mkdir(exist_ok=True)

# Force process-level isolation before importing or calling the module.
for _drop in (
    "CODEX_HOME",
    "BEAVER_OC_CONFIG",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "http_proxy",
    "https_proxy",
    "all_proxy",
):
    os.environ.pop(_drop, None)
os.environ.update(
    {
        "HOME": str(_DEFAULT_USER_HOME),
        "USERPROFILE": str(_DEFAULT_USER_HOME),
        "TMPDIR": str(_DEFAULT_TMP),
        "XDG_CONFIG_HOME": str(_DEFAULT_USER_HOME / ".config"),
        "XDG_DATA_HOME": str(_DEFAULT_USER_HOME / ".local" / "share"),
        "XDG_CACHE_HOME": str(_DEFAULT_USER_HOME / ".cache"),
    }
)

if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

import channel_book  # noqa: E402

SENTINELS: dict[str, str] = {
    "BEAVER_KEY_A": "SENTINEL_KEY_A_9f3a11cc",
    "BEAVER_KEY_B": "SENTINEL_KEY_B_7c2b22dd",
    "BEAVER_KEY_RELAY": "SENTINEL_KEY_RELAY_4d8e33ee",
    "BEAVER_KEY_MOCK": "SENTINEL_KEY_MOCK_11aa44ff",
    "BEAVER_KEY_L1": "SENTINEL_KEY_L1_22bb55aa",
    "BEAVER_KEY_GRANT": "SENTINEL_KEY_GRANT_33cc66bb",
    "BEAVER_KEY_HTTPS": "SENTINEL_KEY_HTTPS_44dd77cc",
    "BEAVER_KEY_" + "X" * 117: "SENTINEL_KEY_MAX_55ee88dd",
    "OPENAI_API_KEY": "SENTINEL_OPENAI_66ff99ee",
    "BEAVER_DATA": str(RUN_DIR / "unused_data"),
}
PRIVATE_FILE_SENTINELS = (
    "PRIVATE_CODEX_AUTH_TOKEN_881122",
    "PRIVATE_CLAUDE_SETTINGS_TOKEN_992233",
    "PRIVATE_CODEX_CONFIG_TOKEN_773344",
)
EXPECTED_CHANNEL_KEYS = {
    "id",
    "name",
    "base",
    "key_env",
    "models",
    "enabled",
    "kind",
    "remaining",
    "limit",
    "at",
    "warning",
}


class ForbiddenEnvGuard(Mapping):
    """Fail immediately if code reads any unapproved env var or enumerates os.environ."""

    def __init__(self, inner: Mapping[str, str], allowed: frozenset[str]):
        self._inner = dict(inner)
        self._allowed = allowed
        self.accessed: list[tuple[str, str]] = []

    def _check(self, op: str, key: object) -> None:
        self.accessed.append((op, repr(key)))
        if isinstance(key, str) and key not in self._allowed:
            raise AssertionError(f"Forbidden env access: {op}({key!r})")

    def __getitem__(self, key: str) -> str:
        self._check("__getitem__", key)
        return self._inner[key]

    def __contains__(self, key: object) -> bool:
        self._check("__contains__", key)
        return key in self._inner

    def get(self, key: str, default: object = None) -> object:
        self._check("get", key)
        return self._inner.get(key, default)

    def __iter__(self):
        raise AssertionError("Forbidden iteration over os.environ")

    def __len__(self) -> int:
        raise AssertionError("Forbidden len(os.environ)")

    def keys(self):
        raise AssertionError("Forbidden os.environ.keys()")

    def values(self):
        raise AssertionError("Forbidden os.environ.values()")

    def items(self):
        raise AssertionError("Forbidden os.environ.items()")

    def copy(self):
        raise AssertionError("Forbidden os.environ.copy()")


class RawLoopbackServer:
    """Minimal raw-socket 127.0.0.1:0 server for exact HTTP framing/redirect tests."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.requests: list[dict[str, object]] = []
        self._threads: list[threading.Thread] = []
        self._accept_thread = threading.Thread(target=self._serve, daemon=True)
        self._accept_thread.start()

    def base(self, path: str = "/v1") -> str:
        return f"http://127.0.0.1:{self.port}{path}"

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
            conn.settimeout(2.0)
            buf = bytearray()
            while b"\r\n\r\n" not in buf and len(buf) < 65536:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                buf.extend(chunk)
            head = bytes(buf).partition(b"\r\n\r\n")[0].decode("latin-1", "replace")
            lines = head.split("\r\n")
            req_line = lines[0] if lines else ""
            parts = req_line.split(" ")
            method = parts[0] if len(parts) >= 1 else ""
            target = parts[1] if len(parts) >= 2 else ""
            headers: dict[str, str] = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1)
                    headers[k.strip().lower()] = v.strip()
            req = {"method": method, "target": target, "headers": headers, "line": req_line}
            with self._lock:
                self.requests.append(req)
            self._handler(conn, req)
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
        self._accept_thread.join(timeout=1.0)
        for t in self._threads:
            t.join(timeout=1.0)

    def __enter__(self) -> RawLoopbackServer:
        return self

    def __exit__(self, *_args) -> None:
        self.close()


def http_frame(
    body: bytes,
    *,
    status: str = "200 OK",
    content_type: str | None = "application/json; charset=utf-8",
    extra_headers: list[tuple[str, str]] | None = None,
    content_length: int | None = None,
    chunked: bool = False,
    omit_length: bool = False,
) -> bytes:
    lines = [f"HTTP/1.1 {status}"]
    if content_type is not None:
        lines.append(f"Content-Type: {content_type}")
    if chunked:
        lines.append("Transfer-Encoding: chunked")
    elif not omit_length:
        cl = len(body) if content_length is None else content_length
        lines.append(f"Content-Length: {cl}")
    if extra_headers:
        for k, v in extra_headers:
            lines.append(f"{k}: {v}")
    lines.append("Connection: close")
    head = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")
    if chunked:
        return head + f"{len(body):x}\r\n".encode("ascii") + body + b"\r\n0\r\n\r\n"
    return head + body


def json_ok(
    data: object,
    *,
    extra_headers: list[tuple[str, str]] | None = None,
    chunked: bool = False,
    omit_length: bool = False,
    content_type: str | None = "application/json; charset=utf-8",
) -> bytes:
    raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
    return http_frame(
        raw,
        extra_headers=extra_headers,
        chunked=chunked,
        omit_length=omit_length,
        content_type=content_type,
    )


def assert_no_secrets(tc: unittest.TestCase, blob: str | bytes, extra: tuple[str, ...] = ()) -> None:
    text = blob.decode("utf-8", "replace") if isinstance(blob, bytes) else blob
    for val in (*SENTINELS.values(), *PRIVATE_FILE_SENTINELS, *extra):
        if val and val != SENTINELS["BEAVER_DATA"]:
            tc.assertNotIn(val, text)


def write_legion_grant(home: Path, connections: dict[str, dict[str, object]]) -> None:
    home.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(home / "legion.sqlite3")
    try:
        db.execute("PRAGMA user_version = 3")
        db.execute("CREATE TABLE IF NOT EXISTS team(id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        payload = {"rev": 1, "beaverGrant": {"id": "g1", "connections": connections}}
        db.execute("REPLACE INTO team VALUES (1, ?)", (json.dumps(payload, ensure_ascii=False),))
        db.commit()
    finally:
        db.close()


class ChannelBookTests(unittest.TestCase):
    _seq = 0

    def _case_dir(self, name: str) -> Path:
        type(self)._seq += 1
        d = (RUN_DIR / f"{self._seq:03d}_{name}").resolve()
        d.mkdir(parents=True, exist_ok=False)
        return d

    def _env_guard(
        self,
        user_home: Path | None = None,
        *,
        allow_keys: tuple[str, ...] = (),
        extra: dict[str, str] | None = None,
        include_sentinels: bool = True,
    ):
        uh = user_home or _DEFAULT_USER_HOME
        inner: dict[str, str] = {
            "HOME": str(uh),
            "USERPROFILE": str(uh),
            "TMPDIR": str(_DEFAULT_TMP),
            "LANG": "en_US.UTF-8",
            "TZ": "UTC",
        }
        if include_sentinels:
            inner.update(SENTINELS)
        if extra:
            inner.update(extra)
        allowed = frozenset({"HOME", "USERPROFILE", "TMPDIR", "LANG", "TZ", "SSL_CERT_FILE", "SSL_CERT_DIR", *allow_keys})
        guard = ForbiddenEnvGuard(inner, allowed)
        return (
            mock.patch.object(os, "environ", guard),
            mock.patch.object(os, "getenv", side_effect=lambda k, d=None: guard.get(k, d)),
            guard,
        )

    def _block_network(self):
        def boom(*_args, **_kwargs):
            raise AssertionError("Unexpected network socket call")

        return mock.patch.object(socket.socket, "connect", side_effect=boom)

    # ------------------------------------------------------------------
    # 0. Syntax, stdlib-only imports, and isolated Python -I -B check
    # ------------------------------------------------------------------
    def test_00_stdlib_only_syntax_and_isolated_import(self) -> None:
        src = CORE_DIR / "channel_book.py"
        text = src.read_text(encoding="utf-8")
        tree = ast.parse(text, filename=str(src))
        compile(tree, str(src), "exec")

        forbidden_modules = {"subprocess", "shutil", "tempfile", "ctypes", "pwd", "http.server"}
        forbidden_urllib = {"urllib", "urllib.request", "urllib.error", "urllib.robotparser"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    self.assertIn(top, sys.stdlib_module_names, f"Non-stdlib import: {top}")
                    self.assertNotIn(top, forbidden_modules, f"Forbidden import: {top}")
                    self.assertNotIn(alias.name, forbidden_urllib, f"Forbidden import: {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                self.assertIsNotNone(node.module)
                mod = node.module or ""
                top = mod.split(".", 1)[0]
                self.assertIn(top, sys.stdlib_module_names, f"Non-stdlib import: {top}")
                self.assertNotIn(top, forbidden_modules, f"Forbidden import: {top}")
                self.assertNotIn(mod, forbidden_urllib, f"Forbidden import: {mod}")
            elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
                self.assertNotIn(node.attr, {"putenv", "unsetenv", "environb", "getenvb", "system", "popen"})

        # Verify no __pycache__ and isolated -I -B execution works with empty env.
        root = self._case_dir("iso_proc")
        home = root / "home"
        code = (
            "import importlib.util, json, pathlib; "
            f"spec = importlib.util.spec_from_file_location('channel_book', {str(src)!r}); "
            "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); "
            f"print(json.dumps(mod.panel(pathlib.Path({str(home)!r}), {{'cmd': 'list'}})))"
        )
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-c", code],
            capture_output=True,
            cwd=str(root),
            env={"HOME": str(_DEFAULT_USER_HOME), "TMPDIR": str(_DEFAULT_TMP)},
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.assertEqual(json.loads(proc.stdout.decode("utf-8")), {"channels": [], "detected": []})
        self.assertFalse(home.exists())

    # ------------------------------------------------------------------
    # 1. list: read-only, no network, no env secret reads, envelope checks
    # ------------------------------------------------------------------
    def test_01_list_readonly_no_network_and_envelope(self) -> None:
        root = self._case_dir("list_ro")
        missing_home = root / "missing_data"
        p_env, p_get, _ = self._env_guard()
        with p_env, p_get, self._block_network():
            res = channel_book.panel(missing_home, {"cmd": "list"})
            self.assertEqual(res, {"channels": [], "detected": []})
            self.assertFalse(missing_home.exists())

            empty_home = root / "empty_data"
            empty_home.mkdir()
            res2 = channel_book.panel(empty_home, {"id": 7, "op": "channel_book", "cmd": "list"})
            self.assertEqual(res2, {"channels": [], "detected": []})
            self.assertFalse((empty_home / channel_book.DB_NAME).exists())

            # Save once, then verify list never modifies DB bytes.
            channel_book.panel(
                empty_home,
                {
                    "cmd": "save",
                    "name": "One",
                    "base": "https://one.example.com/v1",
                    "key_env": "",
                    "models": ["gpt-5"],
                    "kind": "codex",
                },
            )
            db_path = empty_home / channel_book.DB_NAME
            before = hashlib.sha256(db_path.read_bytes()).hexdigest()
            res3 = channel_book.panel(empty_home, {"cmd": "list"})
            after = hashlib.sha256(db_path.read_bytes()).hexdigest()
            self.assertEqual(before, after)
            self.assertEqual(len(res3["channels"]), 1)

            for bad in (
                None,
                [],
                {},
                {"cmd": "unknown"},
                {"cmd": "delete"},
                {"cmd": 123},
                {"cmd": "list", "extra": 1},
                {"cmd": "list", "apiKey": "sk-proj-123456789012"},
                {"cmd": "list", "id": "not-int"},
                {"cmd": "list", "id": True},
                {"cmd": "list", "op": 42},
            ):
                with self.assertRaises(ValueError) as ctx:
                    channel_book.panel(empty_home, bad)  # type: ignore[arg-type]
                self.assertNotIn("sk-proj-123456789012", str(ctx.exception))

    # ------------------------------------------------------------------
    # 2. detected: safe offline client public model clues
    # ------------------------------------------------------------------
    def test_02_detected_client_public_clues(self) -> None:
        root = self._case_dir("detected")
        uh = root / "uh"
        (uh / ".codex").mkdir(parents=True)
        (uh / ".codebuddy").mkdir(parents=True)
        (uh / ".claude").mkdir(parents=True)
        # Private files must never be read or leaked.
        (uh / ".codex" / "auth.json").write_text(PRIVATE_FILE_SENTINELS[0], encoding="utf-8")
        (uh / ".claude" / "settings.json").write_text(PRIVATE_FILE_SENTINELS[1], encoding="utf-8")
        (uh / ".codex" / "config.toml").write_text(PRIVATE_FILE_SENTINELS[2], encoding="utf-8")

        (uh / ".codex" / "models_cache.json").write_text(
            json.dumps(
                {
                    "models": [
                        {"slug": "gpt-5.4", "visibility": "list"},
                        {"slug": "gpt-5.4", "visibility": "list"},
                        {"slug": "gpt-5-mini"},
                        {"slug": "internal-hidden", "visibility": "hide"},
                        {"slug": "../escape"},
                        {"slug": "<script>alert(1)</script>"},
                        {"slug": "sk-proj-abcdefghijklmnop"},
                        {"slug": "BEAVER_KEY_LEAK"},
                        {"slug": "x" * 161},
                        {"slug": 123},
                        "bad-item",
                    ]
                }
            ),
            encoding="utf-8",
        )
        # UTF-8 BOM + object format + custom-local prefix + disabled entries.
        (uh / ".codebuddy" / "models.json").write_bytes(
            "\ufeff".encode("utf-8")
            + json.dumps(
                {
                    "models": [
                        {"id": "custom-local:qwen-3-coder"},
                        {"id": "workbuddy/glm-5.3-flash"},
                        {"id": "off-1", "enabled": False},
                        {"id": "off-2", "disabled": True},
                        {"id": "http://evil.example/m"},
                        {"id": "custom-local:../bad"},
                    ]
                }
            ).encode("utf-8")
        )

        p_env, p_get, _ = self._env_guard(user_home=uh)
        with p_env, p_get, self._block_network():
            res = channel_book.panel(root / "data", {"cmd": "list"})
            self.assertEqual(
                res["detected"],
                [
                    {"kind": "codex", "name": "Codex", "models": ["gpt-5-mini", "gpt-5.4"]},
                    {
                        "kind": "codebuddy",
                        "name": "CodeBuddy",
                        "models": ["qwen-3-coder", "workbuddy/glm-5.3-flash"],
                    },
                ],
            )
            assert_no_secrets(self, json.dumps(res, ensure_ascii=False))

        # List-format codebuddy models.json.
        uh_list = root / "uh_list"
        (uh_list / ".codebuddy").mkdir(parents=True)
        (uh_list / ".codebuddy" / "models.json").write_text(
            json.dumps([{"id": "deepseek-v4"}, {"id": "deepseek-v4"}]), encoding="utf-8"
        )
        p_env, p_get, _ = self._env_guard(user_home=uh_list)
        with p_env, p_get:
            res_l = channel_book.panel(root / "data", {"cmd": "list"})
            self.assertEqual(
                res_l["detected"],
                [{"kind": "codebuddy", "name": "CodeBuddy", "models": ["deepseek-v4"]}],
            )

        # Unsafe cache files (symlink, hardlink, NaN, oversized) are safely skipped.
        uh_bad = root / "uh_bad"
        (uh_bad / ".codex").mkdir(parents=True)
        (uh_bad / ".codebuddy").mkdir(parents=True)
        target = root / "real_cache.json"
        target.write_text('{"models":[{"slug":"gpt-5"}]}', encoding="utf-8")
        os.symlink(target, uh_bad / ".codex" / "models_cache.json")
        os.link(target, uh_bad / ".codebuddy" / "models.json")
        p_env, p_get, _ = self._env_guard(user_home=uh_bad)
        with p_env, p_get:
            self.assertEqual(channel_book.panel(root / "data", {"cmd": "list"})["detected"], [])

        uh_nan = root / "uh_nan"
        (uh_nan / ".codex").mkdir(parents=True)
        (uh_nan / ".codex" / "models_cache.json").write_text('{"models":[{"slug":"a","x":NaN}]}', encoding="utf-8")
        p_env, p_get, _ = self._env_guard(user_home=uh_nan)
        with p_env, p_get:
            self.assertEqual(channel_book.panel(root / "data", {"cmd": "list"})["detected"], [])

        uh_big = root / "uh_big"
        (uh_big / ".codex").mkdir(parents=True)
        (uh_big / ".codex" / "models_cache.json").write_bytes(b" " * (channel_book._MAX_CACHE_BYTES + 1))
        p_env, p_get, _ = self._env_guard(user_home=uh_big)
        with p_env, p_get:
            self.assertEqual(channel_book.panel(root / "data", {"cmd": "list"})["detected"], [])

        # Unset HOME returns empty detected without touching OS passwd DB.
        guard = ForbiddenEnvGuard({}, frozenset({"HOME", "USERPROFILE"}))
        with mock.patch.object(os, "environ", guard):
            self.assertEqual(channel_book.panel(root / "data", {"cmd": "list"})["detected"], [])

    # ------------------------------------------------------------------
    # 3. save & enable lifecycle, canonicalization, multi-entry per origin
    # ------------------------------------------------------------------
    def test_03_save_and_enable_lifecycle(self) -> None:
        root = self._case_dir("save_enable")
        home = root / "data"
        p_env, p_get, _ = self._env_guard()
        with p_env, p_get, self._block_network():
            r1 = channel_book.panel(
                home,
                {
                    "cmd": "save",
                    "name": "  中转主力（A）  ",
                    "base": "HTTPS://RELAY.EXAMPLE.COM:443/v1/",
                    "key_env": "BEAVER_KEY_RELAY",
                    "models": ["gpt-5", "gpt-5", "openai/o3-mini"],
                    "kind": "codex",
                },
            )
            self.assertEqual(len(r1["channels"]), 1)
            c1 = r1["channels"][0]
            self.assertEqual(set(c1), EXPECTED_CHANNEL_KEYS)
            self.assertEqual(c1["name"], "中转主力（A）")
            self.assertEqual(c1["base"], "https://relay.example.com/v1")
            self.assertEqual(c1["key_env"], "BEAVER_KEY_RELAY")
            self.assertEqual(c1["models"], ["gpt-5", "openai/o3-mini"])
            self.assertIs(c1["enabled"], False)
            self.assertEqual(c1["kind"], "codex")
            self.assertIsNone(c1["remaining"])
            self.assertIsNone(c1["limit"])
            self.assertIsNone(c1["at"])
            self.assertEqual(c1["warning"], "")

            # Same origin, different path and kind, sharing same key_env -> allowed.
            r2 = channel_book.panel(
                home,
                {
                    "cmd": "save",
                    "name": "中转反重力",
                    "base": "https://relay.example.com/v2",
                    "key_env": "BEAVER_KEY_RELAY",
                    "models": ["gemini-2.5-pro"],
                    "kind": "agy",
                },
            )
            self.assertEqual(len(r2["channels"]), 2)
            self.assertNotEqual(r2["channels"][0]["id"], r2["channels"][1]["id"])
            self.assertIs(r2["channels"][1]["enabled"], False)

            # Same origin, second independent key_env (unset var) -> allowed, never reads env.
            r3 = channel_book.panel(
                home,
                {
                    "cmd": "save",
                    "name": "中转副号",
                    "base": "https://relay.example.com/v1",
                    "key_env": "BEAVER_KEY_UNSET_99",
                    "models": ["claude-4-sonnet@20260101"],
                    "kind": "claude",
                },
            )
            self.assertEqual(len(r3["channels"]), 3)

            # IPv6 canonicalization + omitted key_env defaults to "".
            r4 = channel_book.panel(
                home,
                {
                    "cmd": "save",
                    "name": "IPv6-CodeBuddy",
                    "base": "https://[2001:0db8::1]:443/api/",
                    "models": ["llama3:8b", "workbuddy/glm-5.3+fast"],
                    "kind": "codebuddy",
                },
            )
            c4 = r4["channels"][3]
            self.assertEqual(c4["base"], "https://[2001:db8::1]/api")
            self.assertEqual(c4["key_env"], "")

            # Max 256 models accepted; 257 (even with duplicates) rejected.
            many = [f"m-{i}" for i in range(channel_book.MAX_SAVE_MODELS)]
            r5 = channel_book.panel(
                home,
                {
                    "cmd": "save",
                    "name": "Full256",
                    "base": "https://many.example.com:8443",
                    "key_env": "",
                    "models": many,
                    "kind": "codex",
                },
            )
            self.assertEqual(r5["channels"][4]["base"], "https://many.example.com:8443")
            self.assertEqual(len(r5["channels"][4]["models"]), channel_book.MAX_SAVE_MODELS)
            with self.assertRaises(ValueError):
                channel_book.panel(
                    home,
                    {
                        "cmd": "save",
                        "name": "TooMany",
                        "base": "https://many.example.com:8443",
                        "key_env": "",
                        "models": ["gpt-5"] * (channel_book.MAX_SAVE_MODELS + 1),
                        "kind": "codex",
                    },
                )

            # Extra fields like enabled=True or apiKey rejected in save.
            for extra in ({"enabled": True}, {"enabled": False}, {"apiKey": "sk-proj-123456789012"}, {"token": "x"}):
                with self.assertRaises(ValueError) as ctx:
                    channel_book.panel(
                        home,
                        {
                            "cmd": "save",
                            "name": "BadExtra",
                            "base": "https://x.example.com",
                            "key_env": "",
                            "models": ["gpt-5"],
                            "kind": "codex",
                            **extra,
                        },
                    )
                self.assertNotIn("sk-proj-123456789012", str(ctx.exception))

            # Enable / disable toggle.
            cid = c1["id"]
            re_on = channel_book.panel(home, {"cmd": "enable", "channel": cid, "enabled": True})
            self.assertIs(re_on["channels"][0]["enabled"], True)
            re_off = channel_book.panel(home, {"cmd": "enable", "channel": cid, "enabled": False})
            self.assertIs(re_off["channels"][0]["enabled"], False)

            for bad_en in (1, 0, "true", None, []):
                with self.assertRaises(ValueError):
                    channel_book.panel(home, {"cmd": "enable", "channel": cid, "enabled": bad_en})
            for bad_cid in ("", "not-hex", "0" * 31, "0" * 33, "0" * 32, None, 123):
                with self.assertRaises(ValueError):
                    channel_book.panel(home, {"cmd": "enable", "channel": bad_cid, "enabled": True})

            # Enable on missing DB fails without creating DB.
            no_db = root / "no_db"
            no_db.mkdir()
            with self.assertRaises(ValueError):
                channel_book.panel(no_db, {"cmd": "enable", "channel": "a" * 32, "enabled": True})
            self.assertFalse((no_db / channel_book.DB_NAME).exists())

        db_path = home / channel_book.DB_NAME
        self.assertTrue(db_path.is_file())
        self.assertFalse((home / "legion.sqlite3").exists())
        if os.name == "posix":
            self.assertEqual(stat.S_IMODE(home.stat().st_mode), 0o700)
            self.assertEqual(stat.S_IMODE(db_path.stat().st_mode), 0o600)
        assert_no_secrets(self, db_path.read_bytes())

    # ------------------------------------------------------------------
    # 4. key_env validation and zero secret echo
    # ------------------------------------------------------------------
    def test_04_key_env_validation(self) -> None:
        root = self._case_dir("key_env")
        home = root / "data"
        max_env = "BEAVER_KEY_" + "X" * 117
        self.assertEqual(len(max_env), 128)
        p_env, p_get, _ = self._env_guard()
        with p_env, p_get:
            res = channel_book.panel(
                home,
                {
                    "cmd": "save",
                    "name": "MaxEnv",
                    "base": "https://max.example.com/v1",
                    "key_env": max_env,
                    "models": ["gpt-5"],
                    "kind": "codex",
                },
            )
            self.assertEqual(res["channels"][0]["key_env"], max_env)

            bad_envs = [
                "sk-proj-fake0123456789abcdef",
                "{env:BEAVER_KEY_A}",
                "${BEAVER_KEY_A}",
                "Bearer BEAVER_KEY_A",
                "OPENAI_API_KEY",
                "BEAVER_DATA",
                "BEAVER_KEY_",
                "BEAVER_KEY_lower",
                "BEAVER_KEY_A-B",
                " BEAVER_KEY_A",
                "BEAVER_KEY_A\n",
                "BEAVER_KEY_" + "Z" * 118,
                "   ",
                None,
                123,
                True,
                ["BEAVER_KEY_A"],
            ]
            for val in bad_envs:
                with self.subTest(val=val), self.assertRaises(ValueError) as ctx:
                    channel_book.panel(
                        home,
                        {
                            "cmd": "save",
                            "name": "BadKey",
                            "base": "https://bad.example.com/v1",
                            "key_env": val,
                            "models": ["gpt-5"],
                            "kind": "codex",
                        },
                    )
                if isinstance(val, str) and len(val) >= 6 and val != "BEAVER_KEY_":
                    self.assertNotIn(val[:18], str(ctx.exception))

    # ------------------------------------------------------------------
    # 5. Cross-origin key isolation (save, discover, enable, trigger, legion)
    # ------------------------------------------------------------------
    def test_05_cross_origin_key_isolation(self) -> None:
        root = self._case_dir("cross_origin")
        home = root / "data"

        with RawLoopbackServer(lambda c, _r: c.sendall(json_ok({"data": [{"id": "gpt-5"}]}))) as srv_a, \
             RawLoopbackServer(lambda c, _r: c.sendall(json_ok({"data": [{"id": "gpt-5"}]}))) as srv_b:
            p_env, p_get, _ = self._env_guard()
            with p_env, p_get:
                # Bind BEAVER_KEY_A to https://a.example.com (remains disabled).
                channel_book.panel(
                    home,
                    {
                        "cmd": "save",
                        "name": "SiteA",
                        "base": "https://a.example.com/v1",
                        "key_env": "BEAVER_KEY_A",
                        "models": ["gpt-5"],
                        "kind": "codex",
                    },
                )
                # Different host / port / scheme must fail.
                for other_base in (
                    "https://b.example.com/v1",
                    "https://a.example.com:8443/v1",
                    srv_b.base("/v1"),
                ):
                    with self.assertRaisesRegex(ValueError, "跨源"):
                        channel_book.panel(
                            home,
                            {
                                "cmd": "save",
                                "name": "Other",
                                "base": other_base,
                                "key_env": "BEAVER_KEY_A",
                                "models": ["gpt-5"],
                                "kind": "codex",
                            },
                        )

                # Bind BEAVER_KEY_L1 to srv_a port; srv_b port (same IP, different port) rejected.
                channel_book.panel(
                    home,
                    {
                        "cmd": "save",
                        "name": "LocalA",
                        "base": srv_a.base("/v1"),
                        "key_env": "BEAVER_KEY_L1",
                        "models": ["gpt-5"],
                        "kind": "codex",
                    },
                )
                with self.assertRaisesRegex(ValueError, "跨源"):
                    channel_book.panel(
                        home,
                        {
                            "cmd": "save",
                            "name": "LocalB",
                            "base": srv_b.base("/v1"),
                            "key_env": "BEAVER_KEY_L1",
                            "models": ["gpt-5"],
                            "kind": "codex",
                        },
                    )

                # discover on srv_b trying to borrow BEAVER_KEY_A or BEAVER_KEY_L1:
                # blocked BEFORE touching os.environ or opening a socket!
                for borrowed in ("BEAVER_KEY_A", "BEAVER_KEY_L1"):
                    with self.assertRaisesRegex(ValueError, "跨源"):
                        channel_book.panel(
                            home,
                            {
                                "cmd": "discover",
                                "confirm": True,
                                "base": srv_b.base("/v1"),
                                "key_env": borrowed,
                            },
                        )
                self.assertEqual(len(srv_b.requests), 0)

            # Same-origin discover on srv_a with BEAVER_KEY_L1 succeeds.
            p_env2, p_get2, _ = self._env_guard(allow_keys=("BEAVER_KEY_L1",))
            with p_env2, p_get2:
                disc = channel_book.panel(
                    home,
                    {
                        "cmd": "discover",
                        "confirm": True,
                        "base": srv_a.base("/v1"),
                        "key_env": "BEAVER_KEY_L1",
                    },
                )
                self.assertEqual(disc["models"], ["gpt-5"])
                self.assertEqual(len(srv_a.requests), 1)
                self.assertEqual(
                    srv_a.requests[0]["headers"]["authorization"],  # type: ignore[index]
                    f"Bearer {SENTINELS['BEAVER_KEY_L1']}",
                )

            # SQLite trigger prevents direct cross-origin INSERT / UPDATE.
            con = sqlite3.connect(home / channel_book.DB_NAME)
            try:
                with self.assertRaisesRegex(sqlite3.IntegrityError, "CROSS_ORIGIN_KEY_ENV"):
                    con.execute(
                        """
                        INSERT INTO channels VALUES
                        (?, 'Tamper', 'https://evil.example.com', 'deadbeef', 'https://evil.example.com',
                         'BEAVER_KEY_A', '["gpt-5"]', 0, 'codex', 1.0, 1.0)
                        """,
                        ("b" * 32,),
                    )
                con.execute(
                    """
                    INSERT INTO channels VALUES
                    (?, 'Clean', 'https://clean.example.com', 'cafebabe', 'https://clean.example.com',
                     'BEAVER_KEY_B', '["gpt-5"]', 0, 'codex', 1.0, 1.0)
                    """,
                    ("c" * 32,),
                )
                with self.assertRaisesRegex(sqlite3.IntegrityError, "CROSS_ORIGIN_KEY_ENV"):
                    con.execute("UPDATE channels SET key_env='BEAVER_KEY_A' WHERE id=?", ("c" * 32,))
                con.rollback()
            finally:
                con.close()

            # Cross-module legion.sqlite3 beaverGrant conflict blocks save, discover, and enable.
            home_g = root / "data_grant"
            p_env3, p_get3, _ = self._env_guard()
            with p_env3, p_get3:
                saved = channel_book.panel(
                    home_g,
                    {
                        "cmd": "save",
                        "name": "PreGrant",
                        "base": "https://other.example.com/v1",
                        "key_env": "BEAVER_KEY_GRANT",
                        "models": ["gpt-5"],
                        "kind": "codex",
                    },
                )
                pre_id = saved["channels"][0]["id"]
                write_legion_grant(
                    home_g,
                    {
                        "codex": {
                            "url": "https://grant.example.com/v1/chat/completions",
                            "key_env": "BEAVER_KEY_GRANT",
                        }
                    },
                )
                # Enabling the now-conflicting channel is blocked; disabling still allowed.
                with self.assertRaisesRegex(ValueError, "跨源"):
                    channel_book.panel(home_g, {"cmd": "enable", "channel": pre_id, "enabled": True})
                off = channel_book.panel(home_g, {"cmd": "enable", "channel": pre_id, "enabled": False})
                self.assertIs(off["channels"][0]["enabled"], False)
                # discover on srv_b with BEAVER_KEY_GRANT blocked before network.
                with self.assertRaisesRegex(ValueError, "跨源"):
                    channel_book.panel(
                        home_g,
                        {
                            "cmd": "discover",
                            "confirm": True,
                            "base": srv_b.base("/v1"),
                            "key_env": "BEAVER_KEY_GRANT",
                        },
                    )
                self.assertEqual(len(srv_b.requests), 0)
                # Saving another origin with BEAVER_KEY_GRANT blocked.
                home_g2 = root / "data_grant2"
                write_legion_grant(
                    home_g2,
                    {
                        "codex": {
                            "url": "https://grant.example.com/v1/chat/completions",
                            "key_env": "BEAVER_KEY_GRANT",
                        }
                    },
                )
                with self.assertRaisesRegex(ValueError, "跨源"):
                    channel_book.panel(
                        home_g2,
                        {
                            "cmd": "save",
                            "name": "Wrong",
                            "base": "https://evil.example.com/v1",
                            "key_env": "BEAVER_KEY_GRANT",
                            "models": ["gpt-5"],
                            "kind": "codex",
                        },
                    )
                # Same origin as beaverGrant succeeds.
                ok_same = channel_book.panel(
                    home_g2,
                    {
                        "cmd": "save",
                        "name": "Same",
                        "base": "https://GRANT.EXAMPLE.COM:443/v1",
                        "key_env": "BEAVER_KEY_GRANT",
                        "models": ["gpt-5"],
                        "kind": "codex",
                    },
                )
                self.assertEqual(len(ok_same["channels"]), 1)

    # ------------------------------------------------------------------
    # 6. Malicious URLs, models, names, kinds rejected without echoing secrets
    # ------------------------------------------------------------------
    def test_06_malicious_urls_models_names_and_kinds(self) -> None:
        root = self._case_dir("malicious")
        home = root / "data"
        p_env, p_get, _ = self._env_guard()
        bad_urls = [
            "",
            None,
            123,
            "http://example.com/v1",
            "http://localhost:8080/v1",
            "http://[::1]:8080/v1",
            "http://127.0.0.2:8080/v1",
            "http://127.1:8080/v1",
            "http://2130706433:8080/v1",
            "http://0x7f000001:8080/v1",
            "http://0.0.0.0:8080/v1",
            "http://169.254.169.254:80/v1",
            "http://192.168.1.1:8080/v1",
            "http://127.0.0.1/v1",
            "http://127.0.0.1:/v1",
            "http://127.0.0.1:0/v1",
            "http://127.0.0.1:080/v1",
            "http://127.0.0.1:65536/v1",
            "file:///etc/passwd",
            "ftp://example.com/v1",
            "javascript:alert(1)",
            "gopher://127.0.0.1:8080",
            "//example.com/v1",
            "https:example.com/v1",
            "https://user:secretpw@example.com/v1",
            "https://example.com/v1?api_key=sk-proj-123456789012",
            "https://example.com/v1#frag",
            "https://example.com/v1/../admin",
            "https://example.com/v1/.",
            "https://example.com//v1",
            "https://example.com/v1//",
            "https://example.com/v1%2f..",
            "https://example.com/v1\\admin",
            "https://example.com/v1\r\nX:1",
            " https://example.com/v1",
            "https://example.com/v1 ",
            "https://例.example.com/v1",
            "https://0.0.0.0/v1",
            "https://169.254.169.254/v1",
            "https://224.0.0.1/v1",
            "https://[::]/v1",
            "https://[fe80::1]/v1",
            "https://[fe80::1%25en0]/v1",
            "https://[::ffff:127.0.0.1]/v1",
            "https://sk-proj-123456789012.example.com/v1",
            "https://example.com/sk-proj-123456789012",
            "https://example.com/BEAVER_KEY_X",
            "https://example.com/" + "a" * 2040,
            "https://example.com/v1[0]",
        ]
        bad_models = [
            "",
            "../etc/passwd",
            "a/../../b",
            "/leading",
            "trailing/",
            "a//b",
            "http://evil/x",
            "javascript:evil",
            "file:passwd",
            "<script>alert(1)</script>",
            "gpt-5;DROP",
            "gpt-5\nX:1",
            "gpt 5",
            "sk-proj-abc1234567890",
            "BEAVER_KEY_X",
            "a" * 161,
            ".",
            "..",
            "-flag",
            "模型中文",
            123,
            None,
        ]
        bad_names = [
            "",
            "   ",
            "a" * 81,
            "<script>",
            "bad`name",
            "name\nline",
            "name\r\n",
            "name\u202eevil",
            "sk-proj-123456789012",
            "my BEAVER_KEY_X",
            "my {env:X}",
            123,
            None,
        ]
        with p_env, p_get, self._block_network():
            for u in bad_urls:
                with self.subTest(url=u), self.assertRaises(ValueError) as ctx:
                    channel_book.panel(
                        home,
                        {"cmd": "save", "name": "U", "base": u, "key_env": "", "models": ["gpt-5"], "kind": "codex"},
                    )
                self.assertNotIn("secretpw", str(ctx.exception))
                self.assertNotIn("sk-proj-123456789012", str(ctx.exception))
            for m in bad_models:
                with self.subTest(model=m), self.assertRaises(ValueError) as ctx:
                    channel_book.panel(
                        home,
                        {
                            "cmd": "save",
                            "name": "M",
                            "base": "https://ok.example.com/v1",
                            "key_env": "",
                            "models": [m],
                            "kind": "codex",
                        },
                    )
                self.assertNotIn("sk-proj-abc1234567890", str(ctx.exception))
            with self.assertRaises(ValueError):
                channel_book.panel(
                    home,
                    {"cmd": "save", "name": "EmptyM", "base": "https://ok.example.com/v1", "models": [], "kind": "codex"},
                )
            for n in bad_names:
                with self.subTest(name=n), self.assertRaises(ValueError) as ctx:
                    channel_book.panel(
                        home,
                        {"cmd": "save", "name": n, "base": "https://ok.example.com/v1", "models": ["gpt-5"], "kind": "codex"},
                    )
                self.assertNotIn("sk-proj-123456789012", str(ctx.exception))
            for k in ("openai", "ollama", "Codex", "", None, 123):
                with self.subTest(kind=k), self.assertRaises(ValueError):
                    channel_book.panel(
                        home,
                        {"cmd": "save", "name": "K", "base": "https://ok.example.com/v1", "models": ["gpt-5"], "kind": k},
                    )

    # ------------------------------------------------------------------
    # 7. discover: confirm gate, GET /models, filtering, auth, rate-limit capture
    # ------------------------------------------------------------------
    def test_07_discover_confirm_loopback_and_ratelimit(self) -> None:
        root = self._case_dir("discover_ok")
        home = root / "data"
        home.mkdir()
        mode = {"kind": "mixed"}

        def handler(conn: socket.socket, _req: dict[str, object]) -> None:
            k = mode["kind"]
            if k == "mixed":
                conn.sendall(
                    json_ok(
                        {
                            "object": "list",
                            "data": [
                                {"id": "gpt-5"},
                                {"id": "claude-4-sonnet"},
                                {"id": "gpt-5"},
                                {"id": "../evil"},
                                {"id": "<script>"},
                                {"id": "sk-proj-secret1234567890"},
                                {"id": "a" * 161},
                                {"id": None},
                                {"id": ""},
                                None,
                            ],
                        }
                    )
                )
            elif k == "empty":
                conn.sendall(json_ok({"data": []}))
            elif k == "null":
                conn.sendall(json_ok({"data": None}))
            elif k == "chunked":
                conn.sendall(json_ok({"data": [{"id": "chunk-m1"}]}, chunked=True))
            elif k == "close":
                conn.sendall(json_ok({"data": [{"id": "close-m1"}]}, omit_length=True))
            elif k == "rl":
                conn.sendall(
                    json_ok(
                        {"data": [{"id": "gpt-5"}]},
                        extra_headers=[
                            ("X-RateLimit-Remaining-Requests", "4"),
                            ("x-ratelimit-limit-requests", "100"),
                        ],
                    )
                )
            elif k == "rl_zero":
                conn.sendall(
                    json_ok(
                        {"data": [{"id": "gpt-5"}]},
                        extra_headers=[
                            ("x-ratelimit-remaining-requests", "0"),
                            ("x-ratelimit-limit-requests", "100"),
                        ],
                    )
                )
            elif k == "rl_bad":
                conn.sendall(
                    json_ok(
                        {"data": [{"id": "gpt-5"}]},
                        extra_headers=[
                            ("x-ratelimit-remaining-requests", "-5"),
                            ("x-ratelimit-limit-requests", "100"),
                            ("x-ratelimit-limit-requests", "200"),
                        ],
                    )
                )

        with RawLoopbackServer(handler) as srv:
            # Missing / non-True confirm must fail with 0 env reads and 0 requests.
            p_env, p_get, _ = self._env_guard()
            with p_env, p_get:
                for bad_confirm in (None, False, 1, "true", "yes"):
                    payload: dict[str, object] = {"cmd": "discover", "base": srv.base("/v1"), "key_env": "BEAVER_KEY_MOCK"}
                    if bad_confirm is not None:
                        payload["confirm"] = bad_confirm
                    with self.assertRaisesRegex(ValueError, "confirm"):
                        channel_book.panel(home, payload)
                self.assertEqual(len(srv.requests), 0)

                # Keyless discover with trailing slash, also ignores HTTP_PROXY.
                res = channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("/v1/")})
                self.assertEqual(res["models"], ["claude-4-sonnet", "gpt-5"])
                self.assertEqual(res["channels"], [])
                self.assertEqual(res["detected"], [])
                self.assertFalse((home / channel_book.DB_NAME).exists())
                self.assertEqual(srv.requests[-1]["method"], "GET")
                self.assertEqual(srv.requests[-1]["target"], "/v1/models")
                self.assertNotIn("authorization", srv.requests[-1]["headers"])  # type: ignore[operator]

                # Root base (no /v1) requests /models.
                res_root = channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("")})
                self.assertEqual(srv.requests[-1]["target"], "/models")
                self.assertEqual(res_root["models"], ["claude-4-sonnet", "gpt-5"])

                for mname, expected in (("empty", []), ("null", []), ("chunked", ["chunk-m1"]), ("close", ["close-m1"])):
                    mode["kind"] = mname
                    r = channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("/v1")})
                    self.assertEqual(r["models"], expected)

                # Malformed rate-limit headers are ignored without failing discover or creating DB.
                mode["kind"] = "rl_bad"
                r_bad_rl = channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("/v1")})
                self.assertEqual(r_bad_rl["models"], ["gpt-5"])
                self.assertFalse((home / channel_book.DB_NAME).exists())

            # Unset or invalid env value blocked before connecting.
            before_count = len(srv.requests)
            for extra_env in (
                {},
                {"BEAVER_KEY_BAD": "   "},
                {"BEAVER_KEY_BAD": "has space"},
                {"BEAVER_KEY_BAD": "has\r\ncrlf"},
                {"BEAVER_KEY_BAD": "x" * 9000},
            ):
                p_e, p_g, _ = self._env_guard(allow_keys=("BEAVER_KEY_BAD",), extra=extra_env, include_sentinels=False)
                with p_e, p_g, self.assertRaises(ValueError) as ctx:
                    channel_book.panel(
                        home,
                        {"cmd": "discover", "confirm": True, "base": srv.base("/v1"), "key_env": "BEAVER_KEY_BAD"},
                    )
                self.assertNotIn("has space", str(ctx.exception))
            self.assertEqual(len(srv.requests), before_count)

            # Valid keyed discover with proxy env set still hits loopback directly and sends Bearer token.
            mode["kind"] = "rl"
            p_e, p_g, _ = self._env_guard(
                allow_keys=("BEAVER_KEY_MOCK",),
                extra={"HTTP_PROXY": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1"},
            )
            with p_e, p_g:
                r_rl = channel_book.panel(
                    home,
                    {"cmd": "discover", "confirm": True, "base": srv.base("/v1"), "key_env": "BEAVER_KEY_MOCK"},
                )
                self.assertEqual(
                    srv.requests[-1]["headers"]["authorization"],  # type: ignore[index]
                    f"Bearer {SENTINELS['BEAVER_KEY_MOCK']}",
                )
                assert_no_secrets(self, json.dumps(r_rl, ensure_ascii=False))

                # Subsequent save on same origin immediately inherits captured quota and warning!
                r_saved = channel_book.panel(
                    home,
                    {
                        "cmd": "save",
                        "name": "LocalRL",
                        "base": srv.base("/v1"),
                        "key_env": "BEAVER_KEY_MOCK",
                        "models": ["gpt-5"],
                        "kind": "codex",
                    },
                )
                ch = r_saved["channels"][0]
                self.assertEqual(ch["remaining"], 4)
                self.assertEqual(ch["limit"], 100)
                self.assertIsInstance(ch["at"], float)
                self.assertIn("5%", ch["warning"])

                # Subsequent discover with remaining=0 updates the already-saved channel immediately.
                mode["kind"] = "rl_zero"
                r_zero = channel_book.panel(
                    home,
                    {"cmd": "discover", "confirm": True, "base": srv.base("/v1"), "key_env": "BEAVER_KEY_MOCK"},
                )
                self.assertEqual(r_zero["channels"][0]["remaining"], 0)
                self.assertEqual(r_zero["channels"][0]["limit"], 100)
                self.assertIn("耗尽", r_zero["channels"][0]["warning"])

            # Keyless discover on same origin does NOT auto-borrow saved BEAVER_KEY_MOCK.
            p_e0, p_g0, _ = self._env_guard()
            with p_e0, p_g0:
                mode["kind"] = "empty"
                channel_book.panel(
                    home,
                    {"cmd": "discover", "confirm": True, "base": srv.base("/v1"), "key_env": ""},
                )
                self.assertNotIn("authorization", srv.requests[-1]["headers"])  # type: ignore[operator]

            assert_no_secrets(self, (home / channel_book.DB_NAME).read_bytes())

    # ------------------------------------------------------------------
    # 8. discover rejects redirects, oversize, bad framing, malformed JSON, timeout
    # ------------------------------------------------------------------
    def test_08_discover_rejects_redirects_oversize_and_malformed(self) -> None:
        root = self._case_dir("discover_bad")
        home = root / "data"
        home.mkdir()
        body_secret = "UPSTREAM_ERR_SECRET_554433"
        loc_secret = "REDIRECT_LOC_SECRET_665544"

        with RawLoopbackServer(lambda c, _r: c.sendall(json_ok({"data": [{"id": "hijacked"}]}))) as evil:
            state = {"resp": b"", "sleep": 0.0}

            def handler(conn: socket.socket, _req: dict[str, object]) -> None:
                if state["sleep"] > 0:
                    time.sleep(state["sleep"])
                    return
                conn.sendall(state["resp"])

            with RawLoopbackServer(handler) as srv:
                p_env, p_get, _ = self._env_guard(allow_keys=("BEAVER_KEY_MOCK",))
                with p_env, p_get:
                    for code in (301, 302, 303, 307, 308):
                        state["resp"] = http_frame(
                            b"",
                            status=f"{code} Redirect",
                            extra_headers=[
                                ("Location", f"{evil.base('/v1/models')}?s={loc_secret}"),
                                ("x-ratelimit-remaining-requests", "0"),
                            ],
                        )
                        with self.subTest(redirect=code), self.assertRaisesRegex(ValueError, "重定向") as ctx:
                            channel_book.panel(
                                home,
                                {"cmd": "discover", "confirm": True, "base": srv.base("/v1"), "key_env": "BEAVER_KEY_MOCK"},
                            )
                        self.assertNotIn(loc_secret, str(ctx.exception))
                        assert_no_secrets(self, str(ctx.exception))
                    self.assertEqual(len(evil.requests), 0)

                    for code in (401, 403, 404, 429, 500):
                        state["resp"] = http_frame(
                            body_secret.encode("utf-8"),
                            status=f"{code} Err",
                            extra_headers=[("x-ratelimit-remaining-requests", "0")],
                        )
                        with self.subTest(status=code), self.assertRaises(ValueError) as ctx:
                            channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("/v1")})
                        self.assertNotIn(body_secret, str(ctx.exception))

                    # Rejected responses must NOT have recorded quota.
                    self.assertFalse((home / channel_book.DB_NAME).exists())

                    with mock.patch.object(channel_book, "MAX_DISCOVER_BYTES", 256):
                        big = b'{"data":[{"id":"' + b"a" * 300 + b'"}]}'
                        bad_frames = [
                            ("cl_oversize", http_frame(b"x", content_length=257)),
                            ("chunked_oversize", http_frame(big, chunked=True)),
                            ("close_oversize", http_frame(big, omit_length=True)),
                            ("gzip", http_frame(b"{}", extra_headers=[("Content-Encoding", "gzip")])),
                            ("cl_and_te", b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nTransfer-Encoding: chunked\r\n\r\n2\r\n{}\r\n0\r\n\r\n"),
                            ("dup_cl", b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nContent-Length: 2\r\n\r\n{}"),
                            ("html", http_frame(b"<html></html>", content_type="text/html")),
                            ("bad_charset", http_frame(b'{"data":[]}', content_type="application/json; charset=latin-1")),
                            ("empty_cl0", http_frame(b"", content_length=0)),
                            ("empty_close", http_frame(b"", omit_length=True)),
                            ("cl_trunc", http_frame(b'{"data":', content_length=50)),
                            ("chunk_trunc", b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n5\r\n{\"dat\r\n"),
                            ("bad_utf8", http_frame(b"\xff\xfe")),
                            ("bad_json", http_frame(b"{not json")),
                            ("nan_json", http_frame(b'{"data":[],"x":NaN}')),
                            ("top_list", http_frame(b"[1,2]")),
                            ("no_data", http_frame(b'{"object":"list"}')),
                            ("data_str", http_frame(b'{"data":"oops"}')),
                            ("item_str", http_frame(b'{"data":["gpt-5"]}')),
                            ("err_obj", http_frame(b'{"error":{"message":"' + body_secret.encode() + b'"}}')),
                            ("deep_json", http_frame(b'{"data":' + b"[" * 100 + b"]" * 100 + b"}")),
                        ]
                        for label, frame in bad_frames:
                            state["resp"] = frame
                            with self.subTest(frame=label), self.assertRaises(ValueError) as ctx:
                                channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("/v1")})
                            self.assertNotIn(body_secret, str(ctx.exception))

                    # Deep nesting RecursionError with normal byte limit.
                    state["resp"] = http_frame(b"[" * 5000 + b"]" * 5000)
                    with self.assertRaises(ValueError):
                        channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("/v1")})

                    # Excessive item count.
                    with mock.patch.object(channel_book, "MAX_DISCOVER_ITEMS", 5):
                        state["resp"] = json_ok({"data": [None] * 6})
                        with self.assertRaises(ValueError):
                            channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("/v1")})

                    # Timeout.
                    state["resp"] = b""
                    state["sleep"] = 1.0
                    with mock.patch.object(channel_book, "DISCOVER_TIMEOUT", 0.15):
                        with self.assertRaisesRegex(ValueError, "超时"):
                            channel_book.panel(home, {"cmd": "discover", "confirm": True, "base": srv.base("/v1")})

    # ------------------------------------------------------------------
    # 9. observe: shared origin quota, 0 vs unknown, <5% warning, TTL
    # ------------------------------------------------------------------
    def test_09_observe_shared_quota_and_ttl(self) -> None:
        root = self._case_dir("observe")
        home = root / "data"
        home.mkdir()
        clock = [1_700_000_000.0]

        p_env, p_get, _ = self._env_guard()
        with p_env, p_get, self._block_network(), mock.patch.object(channel_book.time, "time", side_effect=lambda: clock[0]):
            # No-op (None, None) does not create DB.
            noop = channel_book.observe(home, "https://share.example.com/v1/chat/completions", None, None)
            self.assertIsNone(noop["remaining"])
            self.assertIsNone(noop["limit"])
            self.assertIsNone(noop["at"])
            self.assertFalse((home / channel_book.DB_NAME).exists())

            channel_book.panel(
                home,
                {"cmd": "save", "name": "S1", "base": "https://share.example.com/v1", "models": ["gpt-5"], "kind": "codex"},
            )
            channel_book.panel(
                home,
                {"cmd": "save", "name": "S2", "base": "HTTPS://SHARE.EXAMPLE.COM:443/v2", "models": ["gemini-2.5-pro"], "kind": "agy"},
            )
            channel_book.panel(
                home,
                {"cmd": "save", "name": "OtherPort", "base": "https://share.example.com:8443/v1", "models": ["claude-4"], "kind": "claude"},
            )

            # 0 is distinct from unknown (None) and emits exhausted warning.
            channel_book.observe(home, "https://share.example.com/v1/chat/completions", 0)
            chs = channel_book.panel(home, {"cmd": "list"})["channels"]
            for idx in (0, 1):
                self.assertEqual(chs[idx]["remaining"], 0)
                self.assertIsNone(chs[idx]["limit"])
                self.assertEqual(chs[idx]["at"], clock[0])
                self.assertIn("耗尽", chs[idx]["warning"])
            self.assertIsNone(chs[2]["remaining"])
            self.assertEqual(chs[2]["warning"], "")

            # Exact 5% -> no warning; strictly below 5% -> warning.
            for rem, lim, expect_warn in (
                (5, 100, False),
                (4, 100, True),
                (1, 20, False),
                (1, 21, True),
                (0, 100, True),
                (100, 100, False),
            ):
                clock[0] += 10.0
                channel_book.observe(home, "https://share.example.com/v1/responses", rem, lim)
                c0 = channel_book.panel(home, {"cmd": "list"})["channels"][0]
                self.assertEqual(c0["remaining"], rem)
                self.assertEqual(c0["limit"], lim)
                self.assertEqual(bool(c0["warning"]), expect_warn, (rem, lim, c0["warning"]))

            # Preserves fresh limit when later observe omits limit and remaining <= limit.
            clock[0] += 5.0
            channel_book.observe(home, "https://share.example.com/v1/chat/completions", 3)
            c0 = channel_book.panel(home, {"cmd": "list"})["channels"][0]
            self.assertEqual(c0["remaining"], 3)
            self.assertEqual(c0["limit"], 100)
            self.assertIn("5%", c0["warning"])

            # Drops stale limit if new remaining > previous limit.
            clock[0] += 5.0
            channel_book.observe(home, "https://share.example.com/v1/chat/completions", 150)
            c0 = channel_book.panel(home, {"cmd": "list"})["channels"][0]
            self.assertEqual(c0["remaining"], 150)
            self.assertIsNone(c0["limit"])
            self.assertEqual(c0["warning"], "")

            # No-op (None, None) does NOT erase fresh reading.
            channel_book.observe(home, "https://share.example.com/v1/chat/completions", None, None)
            self.assertEqual(channel_book.panel(home, {"cmd": "list"})["channels"][0]["remaining"], 150)

            # limit-only update when remaining is unknown keeps remaining=None (distinct from 0).
            other_url = "https://share.example.com:8443/v1/chat/completions"
            channel_book.observe(home, other_url, None, 200)
            c2 = channel_book.panel(home, {"cmd": "list"})["channels"][2]
            self.assertIsNone(c2["remaining"])
            self.assertEqual(c2["limit"], 200)
            self.assertEqual(c2["warning"], "")

            # TTL expiry for low positive quota AND for 0 quota.
            for rem, lim in ((2, 100), (0, 100)):
                t0 = clock[0] + 10.0
                clock[0] = t0
                channel_book.observe(home, "https://share.example.com/v1/chat/completions", rem, lim)
                clock[0] = t0 + channel_book.QUOTA_TTL - 1.0
                before_exp = channel_book.panel(home, {"cmd": "list"})["channels"][0]
                self.assertEqual(before_exp["remaining"], rem)
                self.assertTrue(before_exp["warning"])
                clock[0] = t0 + channel_book.QUOTA_TTL
                after_exp = channel_book.panel(home, {"cmd": "list"})["channels"][0]
                self.assertIsNone(after_exp["remaining"])
                self.assertIsNone(after_exp["limit"])
                self.assertIsNone(after_exp["at"])
                self.assertEqual(after_exp["warning"], "")

            # Future timestamp (clock moved backward) treated as unknown.
            clock[0] = 2_000_000_000.0
            channel_book.observe(home, "https://share.example.com/v1", 2, 100)
            clock[0] = 1_999_999_999.0
            fut = channel_book.panel(home, {"cmd": "list"})["channels"][0]
            self.assertIsNone(fut["remaining"])
            self.assertEqual(fut["warning"], "")

            # Invalid observe inputs rejected.
            for bad_rem in (-1, True, False, 1.5, "5", 10**12):
                with self.assertRaises(ValueError):
                    channel_book.observe(home, "https://share.example.com/v1", bad_rem)  # type: ignore[arg-type]
            for bad_lim in (-1, True, False, 1.5, "100", 10**12):
                with self.assertRaises(ValueError):
                    channel_book.observe(home, "https://share.example.com/v1", 1, bad_lim)  # type: ignore[arg-type]
            for bad_url in ("http://share.example.com/v1", "http://localhost:8000/v1", "https://u:p@share.example.com/v1"):
                with self.assertRaises(ValueError):
                    channel_book.observe(home, bad_url, 1, 10)

    # ------------------------------------------------------------------
    # 10. Path, symlink, hardlink, sidecar, and schema safety
    # ------------------------------------------------------------------
    def test_10_path_and_sqlite_safety(self) -> None:
        root = self._case_dir("safety")
        p_env, p_get, _ = self._env_guard()
        with p_env, p_get, self._block_network():
            # Relative path, file as home, symlink home, symlink parent.
            with self.assertRaises(ValueError):
                channel_book.panel(Path("relative_dir"), {"cmd": "list"})
            with self.assertRaises(ValueError):
                channel_book.panel(root / ".." / root.name, {"cmd": "list"})
            f_home = root / "file_home"
            f_home.write_text("x", encoding="utf-8")
            with self.assertRaises(ValueError):
                channel_book.panel(f_home, {"cmd": "list"})
            real_dir = root / "real_dir"
            real_dir.mkdir()
            sym_home = root / "sym_home"
            os.symlink(real_dir, sym_home)
            with self.assertRaises(ValueError):
                channel_book.panel(sym_home, {"cmd": "list"})
            with self.assertRaises(ValueError):
                channel_book.panel(sym_home / "child", {"cmd": "list"})

            # Symlink DB (real target and dangling).
            h_sym = root / "h_sym"
            h_sym.mkdir()
            decoy = root / "decoy.sqlite3"
            decoy.write_bytes(b"")
            os.symlink(decoy, h_sym / channel_book.DB_NAME)
            for fn in (
                lambda: channel_book.panel(h_sym, {"cmd": "list"}),
                lambda: channel_book.panel(h_sym, {"cmd": "save", "name": "X", "base": "https://x.example.com", "models": ["gpt-5"], "kind": "codex"}),
                lambda: channel_book.panel(h_sym, {"cmd": "enable", "channel": "a" * 32, "enabled": True}),
                lambda: channel_book.observe(h_sym, "https://x.example.com", 1, 10),
            ):
                with self.assertRaises(ValueError):
                    fn()

            h_dang = root / "h_dang"
            h_dang.mkdir()
            os.symlink(root / "nope", h_dang / channel_book.DB_NAME)
            with self.assertRaises(ValueError):
                channel_book.panel(h_dang, {"cmd": "list"})

            # Hardlink DB.
            h_hl = root / "h_hl"
            h_hl.mkdir()
            os.link(decoy, h_hl / channel_book.DB_NAME)
            with self.assertRaises(ValueError):
                channel_book.panel(h_hl, {"cmd": "list"})

            # Symlink sidecars (-journal, -wal, -shm).
            for suffix in ("-journal", "-wal", "-shm"):
                hs = root / f"h_sc{suffix}"
                hs.mkdir()
                os.symlink(decoy, hs / (channel_book.DB_NAME + suffix))
                with self.assertRaises(ValueError):
                    channel_book.panel(hs, {"cmd": "list"})

            # Future schema version and missing tables rejected.
            h_ver = root / "h_ver"
            h_ver.mkdir()
            con = sqlite3.connect(h_ver / channel_book.DB_NAME)
            con.execute("PRAGMA user_version = 99")
            con.close()
            with self.assertRaisesRegex(ValueError, "版本"):
                channel_book.panel(h_ver, {"cmd": "list"})

            h_corrupt = root / "h_corrupt"
            h_corrupt.mkdir()
            con2 = sqlite3.connect(h_corrupt / channel_book.DB_NAME)
            con2.execute("PRAGMA user_version = 1")
            con2.close()
            with self.assertRaisesRegex(ValueError, "结构"):
                channel_book.panel(h_corrupt, {"cmd": "list"})

            # Symlinked legion.sqlite3 blocks save when key_env is non-empty (fail closed).
            h_leg = root / "h_leg"
            h_leg.mkdir()
            os.symlink(decoy, h_leg / "legion.sqlite3")
            with self.assertRaises(ValueError):
                channel_book.panel(
                    h_leg,
                    {
                        "cmd": "save",
                        "name": "L",
                        "base": "https://l.example.com",
                        "key_env": "BEAVER_KEY_A",
                        "models": ["gpt-5"],
                        "kind": "codex",
                    },
                )

    # ------------------------------------------------------------------
    # 11. HTTPS discover context & TLS error handling (mocked, zero network)
    # ------------------------------------------------------------------
    def test_11_https_discover_mocked_no_network(self) -> None:
        root = self._case_dir("https_mock")
        home = root / "data"
        captured: dict[str, object] = {}

        class FakeResp:
            status = 200
            chunked = False

            def __init__(self, payload: bytes) -> None:
                from email.message import Message

                self._data = payload
                self._pos = 0
                self._closed = False
                self.headers = Message()
                self.headers["Content-Type"] = "application/json"
                self.headers["Content-Length"] = str(len(payload))
                self.headers["x-ratelimit-remaining-requests"] = "2"
                self.headers["x-ratelimit-limit-requests"] = "50"

            def read1(self, n: int) -> bytes:
                out = self._data[self._pos : self._pos + n]
                self._pos += len(out)
                return out

            def isclosed(self) -> bool:
                return self._closed

            def close(self) -> None:
                self._closed = True

        class FakeHTTPS:
            def __init__(self, host, port=443, timeout=None, context=None) -> None:
                captured["host"] = host
                captured["port"] = port
                captured["context"] = context
                self.sock = None
                self.headers: dict[str, str] = {}

            def connect(self) -> None:
                return

            def putrequest(self, method: str, path: str, **_kw) -> None:
                captured["method"] = method
                captured["path"] = path

            def putheader(self, k: str, v: str) -> None:
                self.headers[k] = v

            def endheaders(self) -> None:
                captured["headers"] = dict(self.headers)

            def getresponse(self):
                return FakeResp(b'{"data":[{"id":"gpt-5.4"}]}')

            def close(self) -> None:
                return

        # CPython 3.12 ssl.create_default_context() checks SSLKEYLOGFILE via os.environ.get.
        p_env, p_get, _ = self._env_guard(allow_keys=("BEAVER_KEY_HTTPS", "SSLKEYLOGFILE"))
        with p_env, p_get, self._block_network(), mock.patch.object(http.client, "HTTPSConnection", FakeHTTPS):
            res = channel_book.panel(
                home,
                {
                    "cmd": "discover",
                    "confirm": True,
                    "base": "https://RELAY.EXAMPLE.COM:443/v1",
                    "key_env": "BEAVER_KEY_HTTPS",
                },
            )
            self.assertEqual(res["models"], ["gpt-5.4"])
            self.assertEqual(captured["host"], "relay.example.com")
            self.assertEqual(captured["port"], 443)
            self.assertEqual(captured["method"], "GET")
            self.assertEqual(captured["path"], "/v1/models")
            self.assertEqual(
                captured["headers"]["Authorization"],  # type: ignore[index]
                f"Bearer {SENTINELS['BEAVER_KEY_HTTPS']}",
            )
            ctx = captured["context"]
            self.assertIsInstance(ctx, ssl.SSLContext)
            assert isinstance(ctx, ssl.SSLContext)
            self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)
            self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
            self.assertTrue(ctx.check_hostname)

        class FailTLS(FakeHTTPS):
            def connect(self) -> None:
                raise ssl.SSLCertVerificationError(1, "bad cert")

        with p_env, p_get, self._block_network(), mock.patch.object(http.client, "HTTPSConnection", FailTLS):
            with self.assertRaisesRegex(ValueError, "证书") as ctx_err:
                channel_book.panel(
                    home,
                    {
                        "cmd": "discover",
                        "confirm": True,
                        "base": "https://relay.example.com/v1",
                        "key_env": "BEAVER_KEY_HTTPS",
                    },
                )
            assert_no_secrets(self, str(ctx_err.exception))


if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromTestCase(ChannelBookTests)
    runner = unittest.TextTestRunner(verbosity=2, stream=sys.stdout)
    result = runner.run(suite)
    print(f"SANDBOX_RUN_DIR={RUN_DIR}")
    sys.exit(0 if result.wasSuccessful() else 1)
