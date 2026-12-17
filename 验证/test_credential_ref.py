#!/usr/bin/env python3
"""Isolated verification suite for OpenCode {env:BEAVER_KEY_...} credential refs.

Runs strictly inside the ticket directory using synthetic configs, an isolated
HOME/TMPDIR/BEAVER_DATA sandbox, a mock 127.0.0.1 random-port HTTP server, and
the panel.py / onboarding.py / detector.py / downstream entry points.
"""

from __future__ import annotations

import ast
from collections.abc import Mapping
import hashlib
import http.server
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

TICKET_DIR = Path(__file__).resolve().parents[1]
CORE_DIR = TICKET_DIR / "源码" / "core"
SANDBOX_ROOT = TICKET_DIR / "验证" / "sandbox"
RUN_DIR = SANDBOX_ROOT / f"run_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
PYTHON_BIN = Path(sys.executable)

if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

import beaver_live  # noqa: E402
import beaver_register  # noqa: E402
import beaver_route  # noqa: E402
import beaver_wire  # noqa: E402
import detector  # noqa: E402
import legion as L  # noqa: E402
import onboarding  # noqa: E402

SENTINELS = {
    "BEAVER_KEY_LOCAL_1": "SENTINEL_LOCAL_DO_NOT_READ_9f3a11",
    "BEAVER_KEY_RELAY": "SENTINEL_RELAY_DO_NOT_READ_7c2b22",
    "BEAVER_KEY_SITE": "SENTINEL_SITE_DO_NOT_READ_4d8e33",
    "BEAVER_KEY_A": "SENTINEL_A_DO_NOT_READ_11aa44",
    "BEAVER_KEY_B": "SENTINEL_B_DO_NOT_READ_22bb55",
    "BEAVER_KEY_SHARED": "SENTINEL_SHARED_DO_NOT_READ_33cc66",
    "BEAVER_KEY_MOCK": "SENTINEL_MOCK_TOKEN_44dd77",
    "BEAVER_KEY_IPV6": "SENTINEL_IPV6_DO_NOT_READ_55ee88",
    "BEAVER_KEY_" + "X" * 117: "SENTINEL_MAXLEN_DO_NOT_READ_66ff99",
    "OPENAI_API_KEY": "SENTINEL_OPENAI_DO_NOT_READ_7700aa",
    "BEAVER_FOO": "SENTINEL_BEAVER_FOO_8811bb",
}


class ForbiddenEnvGuard(Mapping):
    """Wrap an environment mapping and fail immediately if any forbidden key is touched."""

    def __init__(self, inner: Mapping[str, str], allowed: frozenset[str]):
        self._inner = dict(inner)
        self._allowed = allowed
        self.accessed: list[tuple[str, str]] = []

    def _check(self, op: str, key: object) -> None:
        self.accessed.append((op, repr(key)))
        if not isinstance(key, str):
            return
        if key.startswith("BEAVER_KEY_") or key not in self._allowed:
            raise AssertionError(f"Forbidden env access: {op}({key!r})")

    def __getitem__(self, key: str) -> str:
        self._check("__getitem__", key)
        return self._inner[key]

    def __contains__(self, key: object) -> bool:
        self._check("__contains__", key)
        return key in self._inner

    def get(self, key: str, default=None):
        self._check("get", key)
        return self._inner.get(key, default)

    def __iter__(self):
        raise AssertionError("Forbidden full iteration over os.environ")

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


class MockChatServer:
    """Local 127.0.0.1 random-port OpenAI-compatible mock server."""

    def __init__(self):
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length)
                body = json.loads(raw.decode("utf-8"))
                with parent._lock:
                    parent.requests.append(
                        {
                            "path": self.path,
                            "auth": self.headers.get("Authorization"),
                            "job": self.headers.get("X-Beaver-Job"),
                            "body": body,
                        }
                    )
                resp = {
                    "id": "chatcmpl-mock-001",
                    "object": "chat.completion",
                    "model": body["model"],
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "mock-ok"},
                            "finish_reason": "stop",
                        }
                    ],
                }
                payload = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, format, *args):
                return

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=3)


def make_team(
    *,
    lead_kind: str = "codebuddy",
    lead_model: str = "deepseek-v4",
    codex_models: list[str] | None = None,
    codex_slots: list[list] | None = None,
    agy_models: list[str] | None = None,
    agy_slots: list[list] | None = None,
    agy_enabled: bool = False,
    claude_enabled: bool = False,
    claude_models: list[str] | None = None,
    codex_enabled: bool = True,
    flags: list[bool] | None = None,
) -> dict:
    kinds = ["codex", "agy", "claude", "codebuddy"]
    lead_idx = kinds.index(lead_kind)
    c_models = codex_models if codex_models is not None else ["gpt-5"]
    a_models = agy_models if agy_models is not None else ["gemini-2.5-pro"]
    cl_models = claude_models if claude_models is not None else ["claude-4-sonnet"]
    cb_models = [lead_model]
    enabled = [codex_enabled, agy_enabled, claude_enabled, True]
    roles = [
        [False, codex_enabled, codex_enabled],
        [False, agy_enabled, agy_enabled],
        [False, claude_enabled, False],
        [True, False, False],
    ]
    catalog = [c_models, a_models, cl_models, cb_models]
    model = [
        codex_slots or [[0, 3], [0, 4], [0, 1], [0, 3]],
        agy_slots or [[0, 2, "ultra-mock"], [0, 3], [0, 1], [0, 3]],
        [[0, 0], [0, 0], [0, 0], [0, 0]],
        [[0, 0], [0, 0], [0, 0], [0, 0]],
    ]
    order = [i for i in (0, 1, 2) if enabled[i]]
    return {
        "kinds": kinds,
        "enabled": enabled,
        "roles": roles,
        "catalog": catalog,
        "model": model,
        "audits": [2, 2, 0, 0],
        "flags": flags if flags is not None else [True, True, True, False, False, False],
        "r": [lead_idx, order[0] if order else -1, -1],
        "order": order,
        "review": -1,
        "old": 0,
        "term": 0,
        "previous": [],
        "until": 0,
    }


def base_form(
    rev: int,
    cfg_dir: Path,
    proj_dir: Path,
    members: list[dict],
    *,
    provider: str = "lead-prov",
    calls: int = 5,
    hours: int = 1,
    scope: str = "marked",
    permission: str = "ask",
    manual: bool = True,
) -> dict:
    return {
        "rev": rev,
        "config": str(cfg_dir),
        "projects": [str(proj_dir)],
        "provider": provider,
        "members": members,
        "calls": calls,
        "hours": hours,
        "scope": scope,
        "permission": permission,
        "manual": manual,
    }


def assert_no_secrets(tc: unittest.TestCase, blob: str, extra: tuple[str, ...] = ()) -> None:
    for val in (*SENTINELS.values(), *extra):
        tc.assertNotIn(val, blob, f"Sensitive literal leaked into output: {val[:12]}...")


def dump_sqlite_text(db_path: Path) -> str:
    if not db_path.is_file():
        return ""
    con = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        parts: list[str] = []
        for (tbl,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'"):
            for row in con.execute(f'SELECT * FROM "{tbl}"'):
                parts.append(repr(row))
        return "\n".join(parts)
    finally:
        con.close()


class CredentialRefTests(unittest.TestCase):
    _seq = 0

    @classmethod
    def setUpClass(cls) -> None:
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        cls.env_home = RUN_DIR / "home"
        cls.env_tmp = RUN_DIR / "tmp"
        cls.env_home.mkdir(exist_ok=True)
        cls.env_tmp.mkdir(exist_ok=True)

    def _new_case(self, name: str, team: dict | None = None, config: dict | None = None):
        type(self)._seq += 1
        root = RUN_DIR / f"{self._seq:03d}_{name}"
        data = root / "自测数据"
        cfg = root / "opencode_cfg"
        proj = root / "proj_alpha"
        for d in (data, cfg, proj):
            d.mkdir(parents=True, exist_ok=True)
        if config is not None:
            (cfg / "opencode.json").write_text(
                json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        with L.use_home(data), L.store() as d:
            d["panelActive"] = team if team is not None else make_team()
            d["rev"] = 3
            d["paused"] = False
            d["panelBook"] = 2
        return root, data, cfg, proj

    def _write_cfg(self, cfg: Path, config: dict) -> bytes:
        raw = json.dumps(config, ensure_ascii=False, indent=2).encode("utf-8")
        (cfg / "opencode.json").write_bytes(raw)
        return raw

    def _guard_env(self, cfg: Path, *, include_sentinels: bool = True):
        base = {
            "HOME": str(self.env_home),
            "TMPDIR": str(self.env_tmp),
            "BEAVER_OC_CONFIG": str(cfg),
            "LANG": "en_US.UTF-8",
        }
        if include_sentinels:
            base.update(SENTINELS)
        allowed = frozenset({"HOME", "TMPDIR", "BEAVER_OC_CONFIG", "LANG", "LEGION_HOME", "PYTHONUTF8", "TZ"})
        guard = ForbiddenEnvGuard(base, allowed)

        def guarded_getenv(key, default=None):
            return guard.get(key, default)

        return (
            mock.patch.object(os, "environ", guard),
            mock.patch.object(os, "getenv", side_effect=guarded_getenv),
            guard,
        )

    def _panel_rpc(self, data: Path, cfg: Path, payload: dict) -> dict:
        # Mirror Main.swift / Program.cs allowlist: no BEAVER_KEY_* passed to panel.py.
        env = {
            "PATH": "/usr/bin:/bin",
            "LANG": "en_US.UTF-8",
            "LC_ALL": "en_US.UTF-8",
            "HOME": str(self.env_home),
            "TMPDIR": str(self.env_tmp),
            "BEAVER_DATA": str(data),
            "BEAVER_OC_CONFIG": str(cfg),
        }
        proc = subprocess.run(
            [str(PYTHON_BIN), "-I", "-B", str(CORE_DIR / "panel.py")],
            input=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            capture_output=True,
            cwd=str(RUN_DIR),
            env=env,
            timeout=20,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        return json.loads(proc.stdout.decode("utf-8"))

    # ------------------------------------------------------------------
    # 0. Syntax & static sanity (no bytecode written into 源码/)
    # ------------------------------------------------------------------
    def test_00_syntax_and_no_env_reads_in_detector_onboarding(self):
        forbidden_os_attrs = {"environ", "environb", "getenv", "getenvb", "putenv", "unsetenv"}
        for fname in ("detector.py", "onboarding.py"):
            src_path = CORE_DIR / fname
            text = src_path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(src_path))
            compile(tree, str(src_path), "exec")
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module == "os":
                    for alias in node.names:
                        self.assertNotIn(alias.name, forbidden_os_attrs, f"{fname} imports os.{alias.name}")
                if isinstance(node, ast.Name):
                    self.assertNotIn(node.id, forbidden_os_attrs, f"{fname} references {node.id}")
                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
                    if fname == "detector.py":
                        self.assertNotIn(node.attr, forbidden_os_attrs, f"detector.py uses os.{node.attr}")
                    elif node.attr != "getenv":
                        self.assertNotIn(node.attr, forbidden_os_attrs, f"onboarding.py uses os.{node.attr}")
            if fname == "onboarding.py":
                # Only BEAVER_OC_CONFIG may be read via os.getenv.
                getenv_calls = 0
                for node in ast.walk(tree):
                    if (
                        isinstance(node, ast.Call)
                        and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "getenv"
                    ):
                        getenv_calls += 1
                        self.assertGreaterEqual(len(node.args), 1)
                        self.assertIsInstance(node.args[0], ast.Constant)
                        self.assertEqual(node.args[0].value, "BEAVER_OC_CONFIG")
                self.assertEqual(getenv_calls, 1)

    # ------------------------------------------------------------------
    # 1. Keyless legacy flow preserved
    # ------------------------------------------------------------------
    def test_01_keyless_legacy_flow_and_panel_rpc(self):
        cfg_obj = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "local-gw": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {"baseURL": "http://127.0.0.1:18080/v1"},
                    "models": {"gpt-5": {}},
                }
            },
        }
        _, data, cfg, proj = self._new_case("keyless", config=cfg_obj)
        orig_sha = hashlib.sha256((cfg / "opencode.json").read_bytes()).hexdigest()

        r_open = self._panel_rpc(data, cfg, {"id": 1, "op": "onboard"})
        self.assertTrue(r_open["ok"], r_open)
        self.assertFalse(r_open["data"]["installed"])
        self.assertTrue(r_open["data"]["available"])

        r_det = self._panel_rpc(data, cfg, {"id": 2, "op": "detect", "config": str(cfg)})
        self.assertTrue(r_det["ok"], r_det)
        m0 = r_det["data"]["members"][0]
        self.assertEqual(m0["url"], "http://127.0.0.1:18080/v1/chat/completions")
        self.assertEqual(m0["auth"], "none")
        self.assertEqual(m0["key_env"], "")
        self.assertEqual(m0["provider"], "local-gw")

        # Legacy 3-field member payload (as panel.html currently sends).
        form = base_form(
            3,
            cfg,
            proj,
            [{"kind": "codex", "url": "http://127.0.0.1:18080/v1/chat/completions", "family": "gpt"}],
        )
        r_prev = self._panel_rpc(data, cfg, {"id": 3, "op": "preview", "form": form})
        self.assertTrue(r_prev["ok"], r_prev)
        summary = r_prev["data"]["summary"]
        self.assertIn("配置来源 local-gw", summary)
        self.assertIn("本机回环 HTTP", summary)
        self.assertIn("gpt-5（high, xhigh, low）", summary)
        self.assertIn("无需密钥", summary)

        r_conn = self._panel_rpc(
            data, cfg, {"id": 4, "op": "connect", "form": form, "token": r_prev["data"]["token"]}
        )
        self.assertTrue(r_conn["ok"], r_conn)

        with L.use_home(data), L.store() as d:
            conn = d["beaverGrant"]["connections"]["codex"]
            self.assertNotIn("key_env", conn)
            grant_id = d["beaverGrant"]["id"]

        r_disc = self._panel_rpc(data, cfg, {"id": 5, "op": "disconnect", "token": grant_id})
        self.assertTrue(r_disc["ok"], r_disc)
        self.assertEqual(
            hashlib.sha256((cfg / "opencode.json").read_bytes()).hexdigest(), orig_sha
        )

    def test_02_keyless_manual_unlisted_url_preserved(self):
        cfg_obj = {"model": "lead-prov/deepseek-v4", "provider": {}}
        _, data, cfg, proj = self._new_case("keyless_manual", config=cfg_obj)
        form = base_form(
            3,
            cfg,
            proj,
            [{"kind": "codex", "url": "https://manual.example.com/v1/chat/completions", "family": "gpt"}],
        )
        with L.use_home(data):
            pv = onboarding.handle({"op": "preview", "form": form})
        self.assertIn("手动填写地址", pv["summary"])
        self.assertIn("无需密钥", pv["summary"])

    def test_03_keyless_bad_url_sibling_keeps_legacy_behavior(self):
        cfg_obj = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "bad": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {"baseURL": "http://remote.example.com/v1"},
                    "models": {"gpt-5": {}},
                },
                "good": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {"baseURL": "https://good.example.com/v1"},
                    "models": {"gpt-5": {}},
                },
            },
        }
        _, _, cfg, _ = self._new_case("keyless_bad_sibling", config=cfg_obj)
        res = detector.detect(cfg, ["gpt-5"])
        self.assertEqual(res["endpoints"].get("gpt-5"), "https://good.example.com/v1/chat/completions")
        self.assertIn("baseURL 缺失或不合规", res["notice"])

    # ------------------------------------------------------------------
    # 2. Valid {env:BEAVER_KEY_...} refs + zero env read + zero leakage
    # ------------------------------------------------------------------
    def test_04_valid_env_ref_lifecycle_zero_env_read_and_no_leak(self):
        max_env = "BEAVER_KEY_" + "X" * 117
        self.assertEqual(len(max_env), 128)
        cfg_obj = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "relay-https": {
                    "npm": "@ai-sdk/openai-compatible",
                    "env": [],
                    "options": {
                        "baseURL": "https://relay.example.com/v1",
                        "apiKey": f"{{env:{max_env}}}",
                        "setCacheKey": True,
                        "headers": {"X-Title": "demo-app"},
                    },
                    "models": {
                        "gpt-5": {
                            "name": "GPT 5",
                            "variants": {"high": {"reasoningEffort": "high"}},
                            "cost": {"input": 1, "output": 2},
                        }
                    },
                },
                "site-root": {
                    "npm": "@ai-sdk/openai",
                    "options": {
                        "baseURL": "https://api.example.com",
                        "apiKey": "{env:BEAVER_KEY_SITE}",
                    },
                    "models": {"gemini-2.5-pro": {}},
                },
            },
        }
        team = make_team(agy_enabled=True)
        _, data, cfg, proj = self._new_case("valid_env", team=team, config=cfg_obj)
        p_env, p_getenv, _ = self._guard_env(cfg, include_sentinels=True)
        with p_env, p_getenv, L.use_home(data):
            det = onboarding.handle({"op": "detect", "config": str(cfg)})
            self.assertIn("具名环境变量凭据引用", det["notice"])
            self.assertIn("非鉴权自定义请求头", det["notice"])
            by_kind = {m["kind"]: m for m in det["members"]}
            self.assertEqual(by_kind["codex"]["auth"], "env")
            self.assertEqual(by_kind["codex"]["key_env"], max_env)
            self.assertEqual(by_kind["codex"]["provider"], "relay-https")
            self.assertEqual(by_kind["agy"]["url"], "https://api.example.com/chat/completions")
            self.assertEqual(by_kind["agy"]["key_env"], "BEAVER_KEY_SITE")

            # Use equivalent :443 + uppercase host to confirm canonicalization into grant.
            form = base_form(
                3,
                cfg,
                proj,
                [
                    {
                        "kind": "codex",
                        "url": "https://RELAY.EXAMPLE.COM:443/v1/chat/completions",
                        "family": "gpt",
                        "key_env": max_env,
                    },
                    {
                        "kind": "agy",
                        "url": "https://api.example.com/chat/completions",
                        "family": "gemini",
                        "key_env": "BEAVER_KEY_SITE",
                    },
                ],
            )
            pv = onboarding.handle({"op": "preview", "form": form})
            summary = pv["summary"]
            for expected in (
                "配置来源 relay-https",
                "https://relay.example.com/v1/chat/completions",
                "配置来源 site-root",
                "https://api.example.com/chat/completions",
                "gpt-5（high, xhigh, low）",
                "gemini-2.5-pro（ultra-mock, high, low）",
                f"环境变量引用 {max_env}",
                "环境变量引用 BEAVER_KEY_SITE",
                "仅保存变量名，发送时从 OpenCode 进程读取凭据",
                "同源共享：无",
                "非鉴权自定义请求头",
                "由 OpenCode 原生运行，工坊不读取其凭据",
            ):
                self.assertIn(expected, summary)

            conn_res = onboarding.handle({"op": "connect", "form": form, "token": pv["token"]})
            self.assertIn("已登记", conn_res["message"])

            inst = onboarding.handle({"op": "onboard"})
            self.assertTrue(inst["installed"])
            self.assertIn(max_env, inst["notice"])
            self.assertIn("BEAVER_KEY_SITE", inst["notice"])
            inst_by_kind = {m["kind"]: m for m in inst["members"]}
            self.assertEqual(inst_by_kind["codex"]["auth"], "env")
            self.assertEqual(inst_by_kind["codex"]["key_env"], max_env)

            plugin_text = (cfg / "plugins" / "beaver-workshop.js").read_text(encoding="utf-8")
            self.assertNotIn("BEAVER_KEY_", plugin_text)
            db_text = dump_sqlite_text(data / "legion.sqlite3")
            all_blob = json.dumps([det, pv, conn_res, inst], ensure_ascii=False) + plugin_text + db_text
            assert_no_secrets(self, all_blob)

            with L.store() as d:
                conns = d["beaverGrant"]["connections"]
                self.assertEqual(conns["codex"]["url"], "https://relay.example.com/v1/chat/completions")
                self.assertEqual(conns["codex"]["key_env"], max_env)
                self.assertEqual(conns["agy"]["key_env"], "BEAVER_KEY_SITE")
                self.assertNotEqual(conns["codex"]["source"], conns["agy"]["source"])

    def test_05_env_ref_succeeds_when_var_unset_and_via_panel_rpc(self):
        cfg_obj = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "relay": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {
                        "baseURL": "https://relay.example.com/v1",
                        "apiKey": "{env:BEAVER_KEY_UNSET_99}",
                    },
                    "models": {"gpt-5": {}},
                }
            },
        }
        _, data, cfg, proj = self._new_case("env_unset", config=cfg_obj)
        form = base_form(
            3,
            cfg,
            proj,
            [
                {
                    "kind": "codex",
                    "url": "https://relay.example.com/v1/chat/completions",
                    "family": "gpt",
                    "key_env": "BEAVER_KEY_UNSET_99",
                }
            ],
        )
        # panel.py receives allowlisted env without BEAVER_KEY_UNSET_99.
        r_prev = self._panel_rpc(data, cfg, {"id": 10, "op": "preview", "form": form})
        self.assertTrue(r_prev["ok"], r_prev)
        r_conn = self._panel_rpc(
            data, cfg, {"id": 11, "op": "connect", "form": form, "token": r_prev["data"]["token"]}
        )
        self.assertTrue(r_conn["ok"], r_conn)

    # ------------------------------------------------------------------
    # 3. Plaintext and unsupported credentials rejected & never echoed
    # ------------------------------------------------------------------
    def test_06_reject_plaintext_and_unsupported_apikey_values(self):
        bad_values = [
            ("sk-proj-fake0123456789abcdef", "sk-proj-fake0123456789abcdef"),
            ("dummy", None),
            ("ollama", None),
            ("not-needed", "not-needed"),
            ("BEAVER_KEY_A", "BEAVER_KEY_A"),
            ("", None),
            ("   ", None),
            (None, None),
            (12345, "12345"),
            (True, None),
            (["{env:BEAVER_KEY_A}"], "BEAVER_KEY_A"),
            ({"env": "BEAVER_KEY_A"}, "BEAVER_KEY_A"),
            ("{env:OPENAI_API_KEY}", "OPENAI_API_KEY"),
            ("{env:BEAVER_FOO}", "BEAVER_FOO"),
            ("{env:BEAVER_DATA}", "BEAVER_DATA"),
            ("{env:BEAVER_OC_CONFIG}", "BEAVER_OC_CONFIG"),
            ("{env:BEAVER_KEY_}", "{env:BEAVER_KEY_}"),
            ("{env:BEAVER_KEY_lower}", "BEAVER_KEY_lower"),
            ("{env:BEAVER_KEY_A-B}", "BEAVER_KEY_A-B"),
            ("{env: BEAVER_KEY_A}", "BEAVER_KEY_A"),
            (" {env:BEAVER_KEY_A}", "BEAVER_KEY_A"),
            ("{env:BEAVER_KEY_A}\n", "BEAVER_KEY_A"),
            ("Bearer {env:BEAVER_KEY_A}", "BEAVER_KEY_A"),
            ("{env:BEAVER_KEY_A}{env:BEAVER_KEY_B}", "BEAVER_KEY_A"),
            ("{file:/fake/secret/path}", "/fake/secret/path"),
            ("${BEAVER_KEY_A}", "${BEAVER_KEY_A}"),
            ("$BEAVER_KEY_A", "$BEAVER_KEY_A"),
            ("{env:BEAVER_KEY_" + "Z" * 118 + "}", "Z" * 20),
        ]
        for idx, (val, forbid_echo) in enumerate(bad_values):
            with self.subTest(idx=idx, val=val):
                cfg_obj = {
                    "model": "lead-prov/deepseek-v4",
                    "provider": {
                        "p": {
                            "npm": "@ai-sdk/openai-compatible",
                            "options": {"baseURL": "https://relay.example.com/v1", "apiKey": val},
                            "models": {"gpt-5": {}},
                        }
                    },
                }
                _, data, cfg, proj = self._new_case(f"bad_apikey_{idx}", config=cfg_obj)
                res = detector.detect(cfg, ["gpt-5"])
                self.assertNotIn("gpt-5", res["endpoints"])
                self.assertNotIn("gpt-5", res["sources"])
                if forbid_echo:
                    self.assertNotIn(forbid_echo, res["notice"])
                # Manual submission (without key_env and with key_env) must both fail.
                for extra_m in ({}, {"key_env": "BEAVER_KEY_A"}):
                    form = base_form(
                        3,
                        cfg,
                        proj,
                        [{"kind": "codex", "url": "https://relay.example.com/v1/chat/completions", "family": "gpt", **extra_m}],
                    )
                    with L.use_home(data):
                        with self.assertRaises(ValueError) as ctx:
                            onboarding.handle({"op": "preview", "form": form})
                        if forbid_echo:
                            self.assertNotIn(forbid_echo, str(ctx.exception))

    def test_07_reject_other_credential_locations(self):
        cases = [
            ("opt_api_key", {"options": {"baseURL": "https://r.example.com/v1", "api_key": "sk-secret1234567890"}}),
            ("opt_apikey_lower", {"options": {"baseURL": "https://r.example.com/v1", "apikey": "{env:BEAVER_KEY_A}"}}),
            ("opt_both_valid_and_token", {"options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}", "token": "tok-123"}}),
            ("hdr_auth_plain", {"options": {"baseURL": "https://r.example.com/v1", "headers": {"Authorization": "Bearer sk-abc1234567890"}}}),
            ("hdr_auth_env", {"options": {"baseURL": "https://r.example.com/v1", "headers": {"Authorization": "Bearer {env:BEAVER_KEY_A}"}}}),
            ("hdr_x_api_key", {"options": {"baseURL": "https://r.example.com/v1", "headers": {"x-api-key": "abc"}}}),
            ("hdr_cookie", {"options": {"baseURL": "https://r.example.com/v1", "headers": {"Cookie": "sid=1"}}}),
            ("hdr_custom_key", {"options": {"baseURL": "https://r.example.com/v1", "headers": {"Ocp-Apim-Subscription-Key": "abc"}}}),
            ("hdr_env_in_value", {"options": {"baseURL": "https://r.example.com/v1", "headers": {"X-Title": "{env:BEAVER_KEY_A}"}}}),
            ("hdr_not_dict", {"options": {"baseURL": "https://r.example.com/v1", "headers": ["Authorization: x"]}}),
            ("query_key", {"options": {"baseURL": "https://r.example.com/v1", "queryParams": {"key": "abc"}}}),
            ("query_env", {"options": {"baseURL": "https://r.example.com/v1", "queryParams": {"ver": "{env:BEAVER_KEY_A}"}}}),
            ("nested_opt_env", {"options": {"baseURL": "https://r.example.com/v1", "extra": {"nested": "{env:BEAVER_KEY_A}"}}}),
            ("nested_opt_secret_key", {"options": {"baseURL": "https://r.example.com/v1", "extra": {"apiKey": "abc"}}}),
            ("top_env_list", {"env": ["OPENAI_API_KEY"], "options": {"baseURL": "https://r.example.com/v1"}}),
            ("top_env_beaver", {"env": ["BEAVER_KEY_A"], "options": {"baseURL": "https://r.example.com/v1"}}),
            ("top_apikey", {"apiKey": "{env:BEAVER_KEY_A}", "options": {"baseURL": "https://r.example.com/v1"}}),
            ("top_headers", {"headers": {"X-Foo": "bar"}, "options": {"baseURL": "https://r.example.com/v1"}}),
            ("top_api_userinfo", {"api": "https://u:p@r.example.com/v1", "options": {"baseURL": "https://r.example.com/v1"}}),
            ("model_apikey", {"options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {"apiKey": "sk-123456789012"}}}),
            ("model_opt_apikey", {"options": {"baseURL": "https://r.example.com/v1"}, "models": {"gpt-5": {"options": {"apiKey": "{env:BEAVER_KEY_A}"}}}}),
            ("model_hdr_auth", {"options": {"baseURL": "https://r.example.com/v1"}, "models": {"gpt-5": {"headers": {"Authorization": "Bearer x"}}}}),
            ("model_env", {"options": {"baseURL": "https://r.example.com/v1"}, "models": {"gpt-5": {"env": ["X"]}}}),
            ("options_not_dict", {"options": "invalid"}),
        ]
        for label, extra_p in cases:
            with self.subTest(label=label):
                pcfg = {"npm": "@ai-sdk/openai-compatible", "models": {"gpt-5": {}}}
                pcfg.update(extra_p)
                cfg_obj = {"model": "lead-prov/deepseek-v4", "provider": {"p": pcfg}}
                _, data, cfg, proj = self._new_case(f"loc_{label}", config=cfg_obj)
                res = detector.detect(cfg, ["gpt-5"])
                self.assertNotIn("gpt-5", res["endpoints"], res)
                for extra_m in ({}, {"key_env": "BEAVER_KEY_A"}):
                    form = base_form(
                        3,
                        cfg,
                        proj,
                        [{"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", **extra_m}],
                    )
                    if label == "options_not_dict" and not extra_m:
                        continue
                    with L.use_home(data):
                        with self.assertRaises(ValueError):
                            onboarding.handle({"op": "preview", "form": form})

    def test_08_reject_invalid_form_member_fields(self):
        cfg_obj = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"},
                    "models": {"gpt-5": {}},
                }
            },
        }
        _, data, cfg, proj = self._new_case("bad_form", config=cfg_obj)
        bad_members = [
            {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "apiKey": "sk-123456789012"},
            {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "token": "x"},
            {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "{env:BEAVER_KEY_A}"},
            {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "OPENAI_API_KEY"},
            {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_DATA"},
            {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "sk-123456789012"},
            {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": None},
            {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": 123},
            "not-a-dict",
        ]
        for idx, m in enumerate(bad_members):
            with self.subTest(idx=idx):
                form = base_form(3, cfg, proj, [m])
                with L.use_home(data):
                    with self.assertRaises(ValueError) as ctx:
                        onboarding.handle({"op": "preview", "form": form})
                    self.assertNotIn("sk-123456789012", str(ctx.exception))
                    self.assertNotIn("OPENAI_API_KEY", str(ctx.exception))

    # ------------------------------------------------------------------
    # 4. No implicit binding, no forwarding, no ambiguous sources
    # ------------------------------------------------------------------
    def test_09_no_implicit_binding_and_no_forwarding(self):
        cfg_obj = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "relay-a": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {"baseURL": "https://a.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"},
                    "models": {"gpt-5": {}},
                },
                "relay-b-free": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {"baseURL": "https://b.example.com/v1"},
                    "models": {"other-model": {}},
                },
                "anthropic-same": {
                    "npm": "@ai-sdk/anthropic",
                    "options": {"baseURL": "https://anth.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"},
                    "models": {"claude-4-sonnet": {}},
                },
                "disabled-p": {
                    "npm": "@ai-sdk/openai-compatible",
                    "disabled": True,
                    "options": {"baseURL": "https://dis.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"},
                    "models": {"gemini-2.5-pro": {}},
                },
            },
        }
        team = make_team(agy_enabled=True, claude_enabled=True)
        _, data, cfg, proj = self._new_case("no_forward", team=team, config=cfg_obj)
        cases = [
            # Implicit binding (old UI omits key_env or passes "")
            ("omit_key_env", {"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt"}, "BEAVER_KEY_A"),
            ("empty_key_env", {"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt", "key_env": ""}, "BEAVER_KEY_A"),
            # Wrong variable name
            ("wrong_var", {"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_B"}, "不匹配"),
            # Forward to different host / port / path / http downgrade / unlisted host
            ("other_host", {"kind": "codex", "url": "https://b.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}, "禁止转发"),
            ("evil_host", {"kind": "codex", "url": "https://evil.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}, "禁止转发"),
            ("diff_path", {"kind": "codex", "url": "https://a.example.com/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}, "禁止转发"),
            ("diff_port", {"kind": "codex", "url": "https://a.example.com:8443/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}, "禁止转发"),
            ("http_downgrade", {"kind": "codex", "url": "http://127.0.0.1:18080/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}, "禁止转发"),
            # Unsupported npm
            ("unsupported_npm", {"kind": "claude", "url": "https://anth.example.com/v1/chat/completions", "family": "claude", "key_env": "BEAVER_KEY_A"}, ""),
            # Disabled provider
            ("disabled_prov", {"kind": "agy", "url": "https://dis.example.com/v1/chat/completions", "family": "gemini", "key_env": "BEAVER_KEY_A"}, ""),
            # Model not listed in relay-a.models, even if URL matches relay-a
            ("unlisted_model_with_key", {"kind": "claude", "url": "https://a.example.com/v1/chat/completions", "family": "claude", "key_env": "BEAVER_KEY_A"}, ""),
            ("unlisted_model_keyless_on_cred_url", {"kind": "claude", "url": "https://a.example.com/v1/chat/completions", "family": "claude"}, "已声明凭据"),
        ]
        # Note: agy's gemini-2.5-pro is in disabled-p which hits detect's "已禁用" check in prepare;
        # use team without agy for non-disabled cases so we verify the exact credential error!
        team_no_agy = make_team(agy_enabled=False, claude_enabled=True)
        _, data2, cfg2, proj2 = self._new_case("no_forward_no_agy", team=team_no_agy, config=cfg_obj)
        for label, member, expect_sub in cases:
            with self.subTest(label=label):
                use_data, use_cfg, use_proj = (data, cfg, proj) if member["kind"] == "agy" else (data2, cfg2, proj2)
                form = base_form(3, use_cfg, use_proj, [member])
                with L.use_home(use_data):
                    with self.assertRaises(ValueError) as ctx:
                        onboarding.handle({"op": "preview", "form": form})
                    if expect_sub:
                        self.assertIn(expect_sub, str(ctx.exception))

    def test_10_reject_ambiguous_sources_and_secret_pid_and_split_models(self):
        # 10a: Same model on two providers (same URL, different keys)
        cfg_same_url = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "p2": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_B}"}, "models": {"gpt-5": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("amb_same_url", config=cfg_same_url)
        self.assertNotIn("gpt-5", detector.detect(cfg, ["gpt-5"])["endpoints"])
        with L.use_home(data), self.assertRaises(ValueError):
            onboarding.handle({"op": "preview", "form": base_form(3, cfg, proj, [{"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}])})

        # 10b: One valid env, one plaintext sibling for same model -> ambiguous, do NOT auto-pick p1
        cfg_plain_sib = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://a.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "p2": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://b.example.com/v1", "apiKey": "sk-plain1234567890"}, "models": {"gpt-5": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("amb_plain_sib", config=cfg_plain_sib)
        self.assertNotIn("gpt-5", detector.detect(cfg, ["gpt-5"])["endpoints"])
        with L.use_home(data), self.assertRaises(ValueError):
            onboarding.handle({"op": "preview", "form": base_form(3, cfg, proj, [{"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}])})

        # 10c: One valid env, one missing/bad baseURL sibling for same model -> ambiguous
        cfg_badurl_sib = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://a.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "openai": {"npm": "@ai-sdk/openai", "options": {}, "models": {"gpt-5": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("amb_badurl_sib", config=cfg_badurl_sib)
        self.assertNotIn("gpt-5", detector.detect(cfg, ["gpt-5"])["endpoints"])
        with L.use_home(data), self.assertRaises(ValueError):
            onboarding.handle({"op": "preview", "form": base_form(3, cfg, proj, [{"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}])})

        # 10d: Case-insensitive duplicate provider IDs
        cfg_dup_case = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "Relay": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://a.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "relay": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://b.example.com/v1", "apiKey": "{env:BEAVER_KEY_B}"}, "models": {"other": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("amb_case_pid", config=cfg_dup_case)
        res = detector.detect(cfg, ["gpt-5"])
        self.assertNotIn("gpt-5", res["endpoints"])
        self.assertIn("忽略大小写同名", res["notice"])
        with L.use_home(data), self.assertRaises(ValueError):
            onboarding.handle({"op": "preview", "form": base_form(3, cfg, proj, [{"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}])})

        # 10e: Same URL shared with unsupported npm
        cfg_proto = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "compat": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "anth": {"npm": "@ai-sdk/anthropic", "options": {"baseURL": "https://r.example.com/v1"}, "models": {"c1": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("amb_proto", config=cfg_proto)
        self.assertNotIn("gpt-5", detector.detect(cfg, ["gpt-5"])["endpoints"])
        with L.use_home(data), self.assertRaises(ValueError):
            onboarding.handle({"op": "preview", "form": base_form(3, cfg, proj, [{"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}])})

        # 10f: Malformed sibling model entry (null) blocks env ref
        cfg_malformed = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://a.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "p2": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://b.example.com/v1"}, "models": {"gpt-5": None}},
            },
        }
        _, data, cfg, proj = self._new_case("amb_malformed_model", config=cfg_malformed)
        self.assertNotIn("gpt-5", detector.detect(cfg, ["gpt-5"])["endpoints"])
        with L.use_home(data), self.assertRaises(ValueError):
            onboarding.handle({"op": "preview", "form": base_form(3, cfg, proj, [{"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}])})

        # 10g: Secret-like provider ID rejected and not echoed
        secret_pid = "sk-live-secretpid99887766"
        cfg_spid = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                secret_pid: {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://a.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("secret_pid", config=cfg_spid)
        res = detector.detect(cfg, ["gpt-5"])
        self.assertNotIn("gpt-5", res["endpoints"])
        self.assertNotIn(secret_pid, json.dumps(res, ensure_ascii=False))

        # 10h: Single member with two models split across two providers with different key_envs
        team_split = make_team(
            codex_models=["gpt-5", "gpt-5-mini"],
            codex_slots=[[0, 3], [1, 1], [1, 0], [0, 3]],
        )
        cfg_split = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "p2": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_B}"}, "models": {"gpt-5-mini": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("split_member", team=team_split, config=cfg_split)
        with L.use_home(data):
            det = onboarding.handle({"op": "detect", "config": str(cfg)})
            self.assertEqual(det["members"][0]["url"], "")
            self.assertEqual(det["members"][0]["key_env"], "")
            with self.assertRaises(ValueError):
                onboarding.handle({"op": "preview", "form": base_form(3, cfg, proj, [{"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}])})

        # 10i: Multi-segment path prefix & http://localhost still rejected by current boundary
        cfg_paths = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "or": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://openrouter.ai/api/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "lh": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "http://localhost:11434/v1"}, "models": {"gemini-2.5-pro": {}}},
            },
        }
        _, _, cfg, _ = self._new_case("path_boundary", config=cfg_paths)
        res = detector.detect(cfg, ["gpt-5", "gemini-2.5-pro"])
        self.assertEqual(res["endpoints"], {})

    # ------------------------------------------------------------------
    # 5. Change invalidation (preview -> connect)
    # ------------------------------------------------------------------
    def test_11_change_invalidation(self):
        cfg_obj = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://a.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
            },
        }
        root, data, cfg, proj = self._new_case("invalidation", config=cfg_obj)
        form = base_form(3, cfg, proj, [{"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}])

        with L.use_home(data):
            pv = onboarding.handle({"op": "preview", "form": form})
            tok = pv["token"]

            # Whitespace-only edit to opencode.json invalidates token
            (cfg / "opencode.json").write_bytes((cfg / "opencode.json").read_bytes() + b"\n")
            with self.assertRaises(ValueError):
                onboarding.handle({"op": "connect", "form": form, "token": tok})

            # Restore and re-preview; change apiKey to another env var
            self._write_cfg(cfg, cfg_obj)
            tok2 = onboarding.handle({"op": "preview", "form": form})["token"]
            cfg_b = json.loads(json.dumps(cfg_obj))
            cfg_b["provider"]["p1"]["options"]["apiKey"] = "{env:BEAVER_KEY_B}"
            self._write_cfg(cfg, cfg_b)
            with self.assertRaises(ValueError):
                onboarding.handle({"op": "connect", "form": form, "token": tok2})

            # Restore; change rev
            self._write_cfg(cfg, cfg_obj)
            tok3 = onboarding.handle({"op": "preview", "form": form})["token"]
            with L.store() as d:
                d["rev"] = 4
            with self.assertRaises(ValueError):
                onboarding.handle({"op": "connect", "form": form, "token": tok3})

            # Change form key_env with stale token
            form4 = dict(form, rev=4)
            tok4 = onboarding.handle({"op": "preview", "form": form4})["token"]
            form4_bad = json.loads(json.dumps(form4))
            form4_bad["members"][0]["key_env"] = "BEAVER_KEY_B"
            with self.assertRaises(ValueError):
                onboarding.handle({"op": "connect", "form": form4_bad, "token": tok4})

            # Concurrent change inside register lock (before confirm hook)
            orig_register = onboarding.register

            def tamper_register(home, folder, spec, *, before=None):
                def wrapped(cur):
                    (folder / "opencode.json").write_bytes((folder / "opencode.json").read_bytes() + b" ")
                    if before:
                        before(cur)
                return orig_register(home, folder, spec, before=wrapped)

            with mock.patch.object(onboarding, "register", side_effect=tamper_register):
                with self.assertRaises(ValueError):
                    onboarding.handle({"op": "connect", "form": form4, "token": tok4})
            with L.store() as d:
                self.assertIsNone(d.get("beaverGrant"))

            # Replace config directory inode (rename without deleting)
            self._write_cfg(cfg, cfg_obj)
            tok5 = onboarding.handle({"op": "preview", "form": form4})["token"]
            old_cfg = root / "opencode_cfg_moved"
            cfg.rename(old_cfg)
            cfg.mkdir()
            (cfg / "opencode.json").write_bytes((old_cfg / "opencode.json").read_bytes())
            with self.assertRaises(ValueError):
                onboarding.handle({"op": "connect", "form": form4, "token": tok5})

            # Connect + disconnect + replay old token fails due to onboardEpoch
            tok6 = onboarding.handle({"op": "preview", "form": form4})["token"]
            onboarding.handle({"op": "connect", "form": form4, "token": tok6})
            gid = onboarding.handle({"op": "onboard"})["token"]
            onboarding.handle({"op": "disconnect", "token": gid})
            with self.assertRaises(ValueError):
                onboarding.handle({"op": "connect", "form": form4, "token": tok6})

    # ------------------------------------------------------------------
    # 6. Shared source behavior & isolation
    # ------------------------------------------------------------------
    def test_12_shared_source_and_ipv6_and_mixed_creds(self):
        # 12a: Same origin (with :443/case diff) + same key_env -> shared source
        cfg_same = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "relay": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {"baseURL": "https://relay.example.com/v1", "apiKey": "{env:BEAVER_KEY_SHARED}"},
                    "models": {"gpt-5": {}, "gemini-2.5-pro": {}},
                }
            },
        }
        team = make_team(agy_enabled=True)
        _, data, cfg, proj = self._new_case("shared_same", team=team, config=cfg_same)
        form = base_form(
            3,
            cfg,
            proj,
            [
                {"kind": "codex", "url": "https://relay.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_SHARED"},
                {"kind": "agy", "url": "https://RELAY.EXAMPLE.COM:443/v1/chat/completions", "family": "gemini", "key_env": "BEAVER_KEY_SHARED"},
            ],
        )
        with L.use_home(data), L.store() as d:
            g, _, summary = onboarding.prepare(d, form)
        self.assertEqual(g["connections"]["codex"]["source"], g["connections"]["agy"]["source"])
        self.assertIn("同源共享", summary)
        self.assertIn("共用环境变量引用 BEAVER_KEY_SHARED", summary)

        # 12b: Same origin + different key_env -> conservative shared source + explicit note
        cfg_diff_key = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://relay.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "p2": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://relay.example.com/v1", "apiKey": "{env:BEAVER_KEY_B}"}, "models": {"gemini-2.5-pro": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("shared_diff_key", team=team, config=cfg_diff_key)
        form = base_form(
            3,
            cfg,
            proj,
            [
                {"kind": "codex", "url": "https://relay.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"},
                {"kind": "agy", "url": "https://relay.example.com/v1/chat/completions", "family": "gemini", "key_env": "BEAVER_KEY_B"},
            ],
        )
        with L.use_home(data), L.store() as d:
            g, _, summary = onboarding.prepare(d, form)
        self.assertEqual(g["connections"]["codex"]["source"], g["connections"]["agy"]["source"])
        self.assertIn("保守按同源共享", summary)

        # 12c: Different origin + same key_env (both explicitly declared) -> distinct source + notice
        cfg_diff_orig = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://a.example.com/v1", "apiKey": "{env:BEAVER_KEY_SHARED}"}, "models": {"gpt-5": {}}},
                "p2": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://b.example.com/v1", "apiKey": "{env:BEAVER_KEY_SHARED}"}, "models": {"gemini-2.5-pro": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("diff_orig_same_key", team=team, config=cfg_diff_orig)
        form = base_form(
            3,
            cfg,
            proj,
            [
                {"kind": "codex", "url": "https://a.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_SHARED"},
                {"kind": "agy", "url": "https://b.example.com/v1/chat/completions", "family": "gemini", "key_env": "BEAVER_KEY_SHARED"},
            ],
        )
        with L.use_home(data), L.store() as d:
            g, _, summary = onboarding.prepare(d, form)
        self.assertNotEqual(g["connections"]["codex"]["source"], g["connections"]["agy"]["source"])
        self.assertIn("同时被多个不同来源地址", summary)

        # 12d: IPv6 compression equivalence
        cfg_v6 = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p6": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://[::1]/v1", "apiKey": "{env:BEAVER_KEY_IPV6}"}, "models": {"gpt-5": {}, "gemini-2.5-pro": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("ipv6_eq", team=team, config=cfg_v6)
        form = base_form(
            3,
            cfg,
            proj,
            [
                {"kind": "codex", "url": "https://[::1]/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_IPV6"},
                {"kind": "agy", "url": "https://[0:0:0:0:0:0:0:1]:443/v1/chat/completions", "family": "gemini", "key_env": "BEAVER_KEY_IPV6"},
            ],
        )
        with L.use_home(data), L.store() as d:
            g, _, _ = onboarding.prepare(d, form)
        self.assertEqual(g["connections"]["codex"]["source"], g["connections"]["agy"]["source"])
        self.assertEqual(g["connections"]["agy"]["url"], "https://[::1]/v1/chat/completions")

        # 12e: Same URL with p1 (env, gpt-5) and p2 (keyless, gemini-2.5-pro) stay isolated
        cfg_mix = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p1": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
                "p2": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1"}, "models": {"gemini-2.5-pro": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("same_url_mix", team=team, config=cfg_mix)
        form_ok = base_form(
            3,
            cfg,
            proj,
            [
                {"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"},
                {"kind": "agy", "url": "https://r.example.com/v1/chat/completions", "family": "gemini"},
            ],
        )
        with L.use_home(data), L.store() as d:
            g, _, _ = onboarding.prepare(d, form_ok)
        self.assertEqual(g["connections"]["codex"]["key_env"], "BEAVER_KEY_A")
        self.assertNotIn("key_env", g["connections"]["agy"])

        # Cross-attaching BEAVER_KEY_A to keyless p2's gemini-2.5-pro must fail
        form_bad = base_form(
            3,
            cfg,
            proj,
            [{"kind": "agy", "url": "https://r.example.com/v1/chat/completions", "family": "gemini", "key_env": "BEAVER_KEY_A"}],
        )
        with L.use_home(data), L.store() as d, self.assertRaises(ValueError):
            onboarding.prepare(d, form_bad)

    # ------------------------------------------------------------------
    # 7. Downstream feasibility (unmodified route/wire/live) on 127.0.0.1
    # ------------------------------------------------------------------
    def test_13_downstream_route_wire_live_mock_server(self):
        with MockChatServer() as srv:
            base_url = f"http://127.0.0.1:{srv.port}/v1"
            endpoint = f"{base_url}/chat/completions"
            cfg_obj = {
                "model": "lead-prov/deepseek-v4",
                "provider": {
                    "mock-auth": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": base_url, "apiKey": "{env:BEAVER_KEY_MOCK}"},
                        "models": {"gpt-5": {}},
                    },
                    "mock-free": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": base_url},
                        "models": {"gemini-2.5-pro": {}},
                    },
                },
            }
            team = make_team(agy_enabled=True, agy_slots=[[0, 0], [0, 0], [0, 0], [0, 0]])
            _, data, cfg, proj = self._new_case("downstream", team=team, config=cfg_obj)
            form = base_form(
                3,
                cfg,
                proj,
                [
                    {"kind": "codex", "url": endpoint, "family": "gpt", "key_env": "BEAVER_KEY_MOCK"},
                    {"kind": "agy", "url": endpoint, "family": "gemini"},
                ],
            )
            with L.use_home(data):
                pv = onboarding.handle({"op": "preview", "form": form})
                onboarding.handle({"op": "connect", "form": form, "token": pv["token"]})
                with L.store() as d:
                    grant = d["beaverGrant"]
                    gid = grant["id"]
                    cands = dict(grant["connections"])
                    cands["codebuddy"] = {"family": "deepseek"}
                    chosen = beaver_route.choose(d["panelActive"], cands, 0)
                    self.assertEqual(chosen["key_env"], "BEAVER_KEY_MOCK")

            # Direct beaver_wire with unset var fails cleanly before HTTP
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("BEAVER_KEY_MOCK", None)
                with self.assertRaises(ValueError) as ctx:
                    beaver_wire.send(chosen, "hello", "job-unset")
                self.assertEqual(str(ctx.exception), "credential environment variable is not set")
            self.assertEqual(len(srv.requests), 0)

            # Direct beaver_wire with synthetic env var sends Bearer header
            with mock.patch.dict(os.environ, {"BEAVER_KEY_MOCK": SENTINELS["BEAVER_KEY_MOCK"]}, clear=False):
                reply = beaver_wire.send(chosen, "hello", "job-auth")
                self.assertEqual(reply["text"], "mock-ok")
                self.assertEqual(srv.requests[-1]["auth"], f"Bearer {SENTINELS['BEAVER_KEY_MOCK']}")

                # End-to-end beaver_live.run succeeds with env set
                live_req = {
                    "grant": gid,
                    "project": str(proj),
                    "instance": "inst-1",
                    "sid": "sid-1",
                    "turn": "turn-1",
                    "cid": "cid-1",
                    "rev": 3,
                    "model": "lead-prov/deepseek-v4",
                    "text": "可发：请回复 OK",
                    "args": {"action": "work", "parts": [{"slot": 0, "lines": [1]}]},
                }
                live_out = beaver_live.run(data, live_req)
                self.assertEqual(len(live_out), 1)
                self.assertEqual(live_out[0]["status"], "received")
                self.assertEqual(live_out[0]["answer"], "mock-ok")
                assert_no_secrets(self, json.dumps(live_out, ensure_ascii=False))
                assert_no_secrets(self, dump_sqlite_text(data / "legion.sqlite3"))

            # End-to-end beaver_live.run WITHOUT env var reproduces known downstream gap:
            # status becomes 'unknown' and used increments without sending HTTP.
            sent_before = len(srv.requests)
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("BEAVER_KEY_MOCK", None)
                live_req2 = {
                    "grant": gid,
                    "project": str(proj),
                    "instance": "inst-1",
                    "sid": "sid-1",
                    "turn": "turn-2",
                    "cid": "cid-2",
                    "rev": 3,
                    "model": "lead-prov/deepseek-v4",
                    "text": "可发：第二条",
                    "args": {"action": "work", "parts": [{"slot": 0, "lines": [1]}]},
                }
                with self.assertRaisesRegex(ValueError,"未发出、未扣次"):beaver_live.run(data, live_req2)
                self.assertEqual(len(srv.requests), sent_before)
                with L.use_home(data), L.store() as d:
                    self.assertEqual(d["beaverGrant"]["used"], 1)

            # Keyless beaver_wire sends NO Authorization header
            free_route = dict(grant["connections"]["agy"], model="gemini-2.5-pro", effort="default")
            reply_free = beaver_wire.send(free_route, "hi", "job-free")
            self.assertEqual(reply_free["text"], "mock-ok")
            self.assertIsNone(srv.requests[-1]["auth"])

    def test_14_extra_edge_cases_and_downstream_limits(self):
        # 14a: baseURL containing secret/query/userinfo/@/{env:} blocks silent fallback to keyless sibling
        for idx, bad_url in enumerate(
            (
                "https://u:p@bad.example.com/v1",
                "https://bad.example.com/v1?api_key=sk-123456789012",
                "https://bad.example.com/v1#token=abc",
                "https://bad.example.com/{env:BEAVER_KEY_A}/v1",
            )
        ):
            cfg_obj = {
                "model": "lead-prov/deepseek-v4",
                "provider": {
                    "bad": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": bad_url}, "models": {"gpt-5": {}}},
                    "good": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://good.example.com/v1"}, "models": {"gpt-5": {}}},
                },
            }
            _, _, cfg, _ = self._new_case(f"badurl_cred_{idx}", config=cfg_obj)
            res = detector.detect(cfg, ["gpt-5"])
            self.assertNotIn("gpt-5", res["endpoints"], bad_url)
            self.assertNotIn("sk-123456789012", res["notice"])

        # 14b: Legacy panel.html 3-field payload rejected by panel.py RPC when config declares env ref
        cfg_env = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "r": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"}, "models": {"gpt-5": {}}},
            },
        }
        _, data, cfg, proj = self._new_case("panel_legacy_ui_env", config=cfg_env)
        r_det = self._panel_rpc(data, cfg, {"id": 20, "op": "detect", "config": str(cfg)})
        self.assertTrue(r_det["ok"])
        self.assertIn("BEAVER_KEY_A", r_det["data"]["notice"])
        # panel.html strips key_env and submits only {kind, family, url}
        stripped_members = [
            {"kind": m["kind"], "family": m["family"], "url": m["url"]}
            for m in r_det["data"]["members"]
        ]
        r_prev = self._panel_rpc(data, cfg, {"id": 21, "op": "preview", "form": base_form(3, cfg, proj, stripped_members)})
        self.assertFalse(r_prev["ok"])
        self.assertIn("BEAVER_KEY_A", r_prev["error"])

        # 14c: Unspecified IP 0.0.0.0 / :: rejected on manual submit
        _, data_u, cfg_u, proj_u = self._new_case("unspec_ip", config={"model": "lead-prov/deepseek-v4", "provider": {}})
        for bad_ip_url in ("https://0.0.0.0/v1/chat/completions", "https://[::]/v1/chat/completions"):
            with L.use_home(data_u), self.assertRaises(ValueError):
                onboarding.handle({"op": "preview", "form": base_form(3, cfg_u, proj_u, [{"kind": "codex", "url": bad_ip_url, "family": "gpt"}])})

        # 14d: Deeply nested options (>8 levels) rejected conservatively
        deep = {"ok": True}
        for _ in range(12):
            deep = {"layer": deep}
        cfg_deep = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}", "extra": deep}, "models": {"gpt-5": {}}},
            },
        }
        _, _, cfg_d, _ = self._new_case("deep_opt", config=cfg_deep)
        self.assertNotIn("gpt-5", detector.detect(cfg_d, ["gpt-5"])["endpoints"])

        # 14e: Non-secret model options & headers allowed without false positive
        cfg_ok_m = {
            "model": "lead-prov/deepseek-v4",
            "provider": {
                "p": {
                    "npm": "@ai-sdk/openai-compatible",
                    "options": {"baseURL": "https://r.example.com/v1", "apiKey": "{env:BEAVER_KEY_A}"},
                    "models": {"gpt-5": {"options": {"reasoningEffort": "high"}, "headers": {"X-Title": "ok"}}},
                },
            },
        }
        _, _, cfg_m, _ = self._new_case("ok_model_opts", config=cfg_ok_m)
        res_m = detector.detect(cfg_m, ["gpt-5"])
        self.assertEqual(res_m["sources"]["gpt-5"]["key_env"], "BEAVER_KEY_A")

        # 14f: Invalid detect config arg raises ValueError cleanly; opencode.jsonc & symlink still rejected
        root_s, data_s, cfg_s, _ = self._new_case("fs_guards", config={"model": "lead-prov/deepseek-v4"})
        with L.use_home(data_s):
            for bad_cfg in ("", "   ", None, 123):
                with self.assertRaises(ValueError):
                    onboarding.handle({"op": "detect", "config": bad_cfg})
        (cfg_s / "opencode.jsonc").write_text("{}", encoding="utf-8")
        with self.assertRaises(ValueError):
            detector.detect(cfg_s, ["gpt-5"])
        sym_dir = root_s / "sym_cfg"
        sym_dir.symlink_to(cfg_m)
        with self.assertRaises(ValueError):
            detector.detect(sym_dir, ["gpt-5"])

        # 14g: Verify beaverGrant does not expand default flags/permission and has no extra keys
        _, data_g, cfg_g, proj_g = self._new_case("grant_bounds", config=cfg_env)
        form_g = base_form(
            3, cfg_g, proj_g,
            [{"kind": "codex", "url": "https://r.example.com/v1/chat/completions", "family": "gpt", "key_env": "BEAVER_KEY_A"}],
            scope="marked", permission="ask", manual=True,
        )
        with L.use_home(data_g):
            pv = onboarding.handle({"op": "preview", "form": form_g})
            onboarding.handle({"op": "connect", "form": form_g, "token": pv["token"]})
            with L.store() as d:
                g = d["beaverGrant"]
                self.assertEqual(g["permission"], "ask")
                self.assertTrue(g["manual"])
                self.assertEqual(g["projects"][str(proj_g)]["scope"], "marked")
                self.assertEqual(
                    set(g["connections"]["codex"].keys()),
                    {"url", "source", "family", "models", "remaining", "allow_unknown", "limit", "key_env"},
                )

        # 14h: Reproduce post-connect downstream gap: modifying opencode.json after connect
        # does not invalidate beaver_live (beaver_register/beaver_live do not store configSha).
        with MockChatServer() as srv:
            base_url = f"http://127.0.0.1:{srv.port}/v1"
            ep = f"{base_url}/chat/completions"
            cfg_pc = {
                "model": "lead-prov/deepseek-v4",
                "provider": {"p": {"npm": "@ai-sdk/openai-compatible", "options": {"baseURL": base_url, "apiKey": "{env:BEAVER_KEY_MOCK}"}, "models": {"gpt-5": {}}}},
            }
            _, data_pc, cfg_pc_dir, proj_pc = self._new_case("post_connect_gap", config=cfg_pc)
            form_pc = base_form(3, cfg_pc_dir, proj_pc, [{"kind": "codex", "url": ep, "family": "gpt", "key_env": "BEAVER_KEY_MOCK"}])
            with L.use_home(data_pc):
                pv = onboarding.handle({"op": "preview", "form": form_pc})
                onboarding.handle({"op": "connect", "form": form_pc, "token": pv["token"]})
                gid = onboarding.handle({"op": "onboard"})["token"]
            # Remove apiKey from opencode.json after connect
            self._write_cfg(cfg_pc_dir, {"model": "lead-prov/deepseek-v4", "provider": {}})
            with mock.patch.dict(os.environ, {"BEAVER_KEY_MOCK": SENTINELS["BEAVER_KEY_MOCK"]}, clear=False):
                with self.assertRaisesRegex(ValueError,'登记文件已变化'):
                    out = beaver_live.run(
                        data_pc,
                        {
                            "grant": gid, "project": str(proj_pc), "instance": "i", "sid": "s",
                            "turn": "t", "cid": "c", "rev": 3, "model": "lead-prov/deepseek-v4",
                            "text": "可发：ping", "args": {"action": "work", "parts": [{"slot": 0, "lines": [1]}]},
                        },
                    )
            self.assertEqual(len(srv.requests),0)
            with L.use_home(data_pc):
                onboarding.handle({"op":"disconnect","token":gid})
            self.assertFalse((cfg_pc_dir/'plugins/beaver-workshop.js').exists())


if __name__ == "__main__":
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromTestCase(CredentialRefTests)
    runner = unittest.TextTestRunner(verbosity=2, stream=sys.stdout)
    result = runner.run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
