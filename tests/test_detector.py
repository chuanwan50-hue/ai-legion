"""Unit tests for detector.py using synthetic fixtures in this directory."""

from __future__ import annotations

import json
import os
import pathlib
import socket
import stat
import tempfile
import unittest
import urllib.request
from unittest import mock

from detector import detect

HERE = pathlib.Path(__file__).resolve().parent
SECRET_SENTINEL = "sk-SENTINEL_DO_NOT_LEAK_9876543210"
BODY_SENTINEL = "BODY_SENTINEL_MARKER_QZX9"
ENV_SENTINEL_KEY = "BEAVER_TEST_UNUSED_SECRET_ENV"
ENV_SENTINEL_VAL = "ENV_SENTINEL_VALUE_445566"


class DetectorTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(dir=HERE, prefix="_tmp_detect_")
        self.addCleanup(self._tmp.cleanup)
        self.root = pathlib.Path(self._tmp.name)

    def _make_dir(self, name: str = "cfg") -> pathlib.Path:
        d = self.root / name
        d.mkdir(mode=0o700, parents=True, exist_ok=True)
        return d

    def _write_cfg(self, d: pathlib.Path, payload: object, filename: str = "opencode.json") -> pathlib.Path:
        p = d / filename
        p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return p

    def _assert_no_leak(self, text: str, *extra: str) -> None:
        for needle in (
            str(self.root),
            self.root.name,
            "/Users",
            SECRET_SENTINEL,
            BODY_SENTINEL,
            ENV_SENTINEL_VAL,
            *extra,
        ):
            if needle:
                self.assertNotIn(needle, text)

    def _assert_rejects(self, folder: object, models: object = (), *extra: str) -> ValueError:
        req = list(models) if isinstance(models, tuple) else models
        with self.assertRaises(ValueError) as ctx:
            detect(folder, req)  # type: ignore[arg-type]
        exc = ctx.exception
        self.assertIsNone(exc.__cause__)
        if exc.__context__ is not None:
            self.assertTrue(exc.__suppress_context__)
        self._assert_no_leak(str(exc), *extra)
        self._assert_no_leak(repr(exc), *extra)
        return exc

    def test_valid_basic_and_no_secret_leak_no_network_no_write(self) -> None:
        ext_secret = self.root / "external_secret.txt"
        ext_secret.write_text("EXTERNAL_FILE_SECRET_778899", encoding="utf-8")
        os.chmod(ext_secret, 0o000)
        self.addCleanup(os.chmod, ext_secret, 0o600)

        cfg_dir = self._make_dir("ok_basic")
        cfg_file = self._write_cfg(
            cfg_dir,
            {
                "model": "mycompat/gpt-4o",
                "other_field": BODY_SENTINEL,
                "provider": {
                    "mycompat": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {
                            "baseURL": "https://API.Example.COM/v1/",
                            "apiKey": SECRET_SENTINEL,
                            "headers": {"Authorization": f"Bearer {SECRET_SENTINEL}"},
                            "extra": f"{{file:{ext_secret}}}",
                            "envRef": f"{{env:{ENV_SENTINEL_KEY}}}",
                        },
                        "models": {
                            "gpt-4o": {"name": "GPT 4o"},
                            "m2": {},
                        },
                    },
                    "local": {
                        "npm": "@ai-sdk/openai",
                        "options": {
                            "baseURL": "http://127.0.0.1:8080",
                            "apiKey": f"{{env:{ENV_SENTINEL_KEY}}}",
                        },
                        "models": {
                            "local-qwen": {"name": "Qwen"},
                        },
                    },
                    "anthropic_ignored": {
                        "npm": "@ai-sdk/anthropic",
                        "options": {
                            "baseURL": "https://api.anthropic.example/v1",
                            "apiKey": SECRET_SENTINEL,
                        },
                        "models": {"gpt-4o": {}},
                    },
                },
            },
        )
        before_bytes = cfg_file.read_bytes()
        before_stat = cfg_file.stat()
        before_entries = sorted(os.listdir(cfg_dir))

        def _forbid(*_a: object, **_kw: object) -> None:
            raise AssertionError("network must not be called")

        with (
            mock.patch.dict(os.environ, {ENV_SENTINEL_KEY: ENV_SENTINEL_VAL}),
            mock.patch.object(socket, "socket", side_effect=_forbid),
            mock.patch.object(socket, "create_connection", side_effect=_forbid),
            mock.patch.object(urllib.request, "urlopen", side_effect=_forbid),
        ):
            res = detect(cfg_dir, ["gpt-4o", "local-qwen", "gpt-4o"])

        self.assertEqual(
            set(res.keys()),
            {"provider", "model", "endpoints", "notice", "sources"},
        )
        self.assertEqual(res["provider"], "mycompat")
        self.assertEqual(res["model"], "gpt-4o")
        # Neither inline keys nor arbitrary environment variables grant access.
        self.assertEqual(res["endpoints"], {})
        self.assertEqual(res["sources"], {})
        self.assertIn("明文", res["notice"])
        self.assertIsInstance(res["notice"], str)
        for word in ("beaver", "beaver_team", "冲突", "禁用", "多", "特殊权限"):
            self.assertNotIn(word, res["notice"])
        self._assert_no_leak(json.dumps(res, ensure_ascii=False), "EXTERNAL_FILE_SECRET_778899")

        self.assertEqual(cfg_file.read_bytes(), before_bytes)
        after_stat = cfg_file.stat()
        self.assertEqual(after_stat.st_mtime_ns, before_stat.st_mtime_ns)
        self.assertEqual(stat.S_IMODE(after_stat.st_mode), stat.S_IMODE(before_stat.st_mode))
        self.assertEqual(sorted(os.listdir(cfg_dir)), before_entries)

    def test_current_model_parsing(self) -> None:
        cases = [
            ("openrouter/deepseek/deepseek-r1:free", "openrouter", "deepseek/deepseek-r1:free", True),
            ("openai/gpt-4.1-mini", "openai", "gpt-4.1-mini", True),
            ("", "", "", False),
            ("gpt-4o", "", "", False),
            ("/gpt-4o", "", "", False),
            ("openai/", "", "", False),
            ("openai//gpt-4o", "", "", False),
            ("openai/gpt-4o/", "", "", False),
            ("openai/../gpt-4o", "", "", False),
            ("../gpt-4o", "", "", False),
            ("/Users/alice/secret", "", "", False),
            (f"https://u:{SECRET_SENTINEL}@evil.com/x", "", "", False),
            (f"{{env:{ENV_SENTINEL_KEY}}}/gpt-4o", "", "", False),
            ("openai/${MODEL}", "", "", False),
            (f"openai/{SECRET_SENTINEL}", "", "", False),
            ("openai/sk-1234567890abcdef", "", "", False),
            ("openai/sk-ant-api03-abcdef", "", "", False),
            ("openai/has space", "", "", False),
        ]
        for idx, (raw, exp_p, exp_m, valid) in enumerate(cases):
            d = self._make_dir(f"model_{idx}")
            self._write_cfg(d, {"model": raw})
            res = detect(d, [])
            self.assertEqual((res["provider"], res["model"]), (exp_p, exp_m), msg=repr(raw))
            self._assert_no_leak(json.dumps(res, ensure_ascii=False))
            if not valid and raw:
                self.assertIn("model", res["notice"])

        d_missing = self._make_dir("model_missing")
        self._write_cfg(d_missing, {})
        res = detect(d_missing, [])
        self.assertEqual((res["provider"], res["model"]), ("", ""))
        self.assertIn("未设置当前模型", res["notice"])

    def test_path_and_link_rejections(self) -> None:
        d = self._make_dir("real_cfg")
        cfg = self._write_cfg(d, {"model": "a/b"})

        # Bad argument types
        self._assert_rejects(str(d))
        self._assert_rejects(None)
        self._assert_rejects(d, "gpt-4o")
        self._assert_rejects(d, [123])
        self._assert_rejects(pathlib.Path(f"{d}\x00x"))

        # Relative and non-canonical
        self._assert_rejects(pathlib.Path("."))
        self._assert_rejects(d / ".." / d.name)

        # Missing / file instead of dir
        self._assert_rejects(self.root / "nope")
        self._assert_rejects(cfg)

        # Directory symlink & parent symlink
        dir_link = self.root / "dir_link"
        os.symlink(d, dir_link)
        self._assert_rejects(dir_link)

        sub = d / "nested"
        sub.mkdir()
        self._write_cfg(sub, {"model": "a/b"})
        self._assert_rejects(dir_link / "nested")

        # Missing opencode.json
        empty = self._make_dir("empty")
        self._assert_rejects(empty)

        # File symlink
        d_sym = self._make_dir("file_sym")
        os.symlink(cfg, d_sym / "opencode.json")
        exc = self._assert_rejects(d_sym)
        self.assertIn("链接", str(exc))

        # Hard link
        d_hard = self._make_dir("file_hard")
        os.link(cfg, d_hard / "opencode.json")
        exc = self._assert_rejects(d_hard)
        self.assertIn("链接", str(exc))
        # Original file now also has st_nlink == 2, must also be rejected
        exc2 = self._assert_rejects(d)
        self.assertIn("链接", str(exc2))

        # opencode.json is a directory
        d_is_dir = self._make_dir("json_is_dir")
        (d_is_dir / "opencode.json").mkdir()
        self._assert_rejects(d_is_dir)

        # opencode.json is a FIFO (must not block)
        d_fifo = self._make_dir("json_is_fifo")
        os.mkfifo(d_fifo / "opencode.json")
        self._assert_rejects(d_fifo)

    def test_jsonc_conflict(self) -> None:
        d1 = self._make_dir("jsonc_both")
        self._write_cfg(d1, {"model": "a/b"})
        (d1 / "opencode.jsonc").write_text("// comment\n{}", encoding="utf-8")
        exc1 = self._assert_rejects(d1)
        self.assertIn("jsonc", str(exc1).lower())

        d2 = self._make_dir("jsonc_only")
        (d2 / "opencode.jsonc").write_text("{}", encoding="utf-8")
        self._assert_rejects(d2)

        d3 = self._make_dir("jsonc_dangling")
        self._write_cfg(d3, {"model": "a/b"})
        os.symlink(self.root / "missing_target", d3 / "opencode.jsonc")
        self._assert_rejects(d3)

    def test_size_limit_1mib(self) -> None:
        limit = 1024 * 1024
        prefix = '{"model":"a/b","pad":"'
        suffix = '"}'
        overhead = len(prefix) + len(suffix)

        d_ok = self._make_dir("size_exact")
        (d_ok / "opencode.json").write_bytes((prefix + "x" * (limit - overhead) + suffix).encode("ascii"))
        self.assertEqual((d_ok / "opencode.json").stat().st_size, limit)
        res = detect(d_ok, [])
        self.assertEqual(res["provider"], "a")

        d_big = self._make_dir("size_over")
        (d_big / "opencode.json").write_bytes((prefix + "x" * (limit - overhead + 1) + suffix).encode("ascii"))
        exc = self._assert_rejects(d_big)
        self.assertIn("1 MiB", str(exc))

    def test_strict_utf8_json_and_duplicate_keys(self) -> None:
        bad_payloads = [
            b"\xff\xfe",
            b'\xef\xbb\xbf{"model":"a/b"}',
            f'// {BODY_SENTINEL}\n{{"model":"a/b"}}'.encode(),
            f'/* {SECRET_SENTINEL} */{{"model":"a/b"}}'.encode(),
            b'{"model":"a/b",}',
            b'{"x": NaN}',
            b'{"x": Infinity}',
            b'{"x": -Infinity}',
            b'{"model":"a/b\n"}',
            f'{{"a":1,"a":"{SECRET_SENTINEL}"}}'.encode(),
            f'{{"provider":{{"p":{{"npm":"@ai-sdk/openai","npm":"@ai-sdk/openai","k":"{SECRET_SENTINEL}"}}}}}}'.encode(),
            b'{"provider":{"p":{"models":{"m":{},"m":{}}}}}',
            b'["not-an-object"]',
            b'"string"',
            b'{"model": 123}',
            b'{"provider": []}',
            (b"[" * 2000) + (b"]" * 2000),
            b'{"big": ' + (b"9" * 10000) + b"}",
        ]
        for idx, raw in enumerate(bad_payloads):
            d = self._make_dir(f"bad_json_{idx}")
            (d / "opencode.json").write_bytes(raw)
            self._assert_rejects(d)

    def test_base_url_validation_and_joining(self) -> None:
        good = [
            ("http://127.0.0.1:8080", "http://127.0.0.1:8080/chat/completions"),
            ("http://127.0.0.1:8080/", "http://127.0.0.1:8080/chat/completions"),
            ("http://127.0.0.1:8080/v1", "http://127.0.0.1:8080/v1/chat/completions"),
            ("http://127.0.0.1:8080/v1/", "http://127.0.0.1:8080/v1/chat/completions"),
            ("http://127.0.0.1:1/v1", "http://127.0.0.1:1/v1/chat/completions"),
            ("http://127.0.0.1:65535/v1", "http://127.0.0.1:65535/v1/chat/completions"),
            ("https://api.example.com", "https://api.example.com/chat/completions"),
            ("https://api.example.com/", "https://api.example.com/chat/completions"),
            ("https://api.example.com/v1", "https://api.example.com/v1/chat/completions"),
            ("https://api.example.com/v1/", "https://api.example.com/v1/chat/completions"),
            ("https://API.Example.COM:8443/v1", "https://api.example.com:8443/v1/chat/completions"),
            ("https://127.0.0.1:8443/v1", "https://127.0.0.1:8443/v1/chat/completions"),
            ("https://[::1]:8443/v1", "https://[::1]:8443/v1/chat/completions"),
            ("https://[2001:0db8::1]/v1", "https://[2001:db8::1]/v1/chat/completions"),
            ("https://sk-proxy.example.com/v1", "https://sk-proxy.example.com/v1/chat/completions"),
        ]
        for idx, (url, expected) in enumerate(good):
            d = self._make_dir(f"url_ok_{idx}")
            self._write_cfg(
                d,
                {
                    "provider": {
                        "p": {
                            "npm": "@ai-sdk/openai-compatible",
                            "options": {"baseURL": url},
                            "models": {"m": {}},
                        }
                    }
                },
            )
            res = detect(d, ["m"])
            self.assertEqual(res["endpoints"], {"m": expected}, msg=url)

        bad = [
            "",
            "   ",
            "http://127.0.0.1",
            "http://127.0.0.1/v1",
            "http://127.0.0.1:/v1",
            "http://127.0.0.1:0/v1",
            "http://127.0.0.1:65536/v1",
            "http://127.0.0.1:08080/v1",
            "http://127.0.0.1:+8080/v1",
            "http://127.0.0.1:8080:90/v1",
            "http://localhost:8080/v1",
            "http://[::1]:8080/v1",
            "http://0.0.0.0:8080/v1",
            "http://127.0.0.2:8080/v1",
            "http://127.1:8080/v1",
            "http://api.example.com/v1",
            "HTTPS://api.example.com/v1",
            "HTTP://127.0.0.1:8080/v1",
            "https:///v1",
            "https://:443/v1",
            "https://api.example.com:/v1",
            "https://api.example.com:0/v1",
            "https://api.example.com:65536/v1",
            "https://api.example.com:0443/v1",
            "https://0.0.0.0/v1",
            "https://[::]/v1",
            "https://127.1/v1",
            "https://2130706433/v1",
            "https://127.00.0.1/v1",
            "https://999.999.999.999/v1",
            "https://example.com./v1",
            "https://.example.com/v1",
            "https://-bad.example.com/v1",
            "https://a..b.example.com/v1",
            "https://api.example.com/v2",
            "https://api.example.com/api/v1",
            "https://api.example.com/compatible-mode/v1",
            "https://api.example.com/v1/chat/completions",
            "https://api.example.com//v1",
            "https://api.example.com/v1//",
            "https://api.example.com/./v1",
            "https://api.example.com/V1",
            "https://user:pass@api.example.com/v1",
            "https://user@api.example.com/v1",
            "https://api.example.com/v1?api_key=abc",
            "https://api.example.com/v1#frag",
            "https://api.example.com/v1;x=1",
            "https://{env:HOST}/v1",
            "https://{file:/etc/hosts}/v1",
            "https://${HOST}/v1",
            "https://%HOST%/v1",
            "https://api.example.com%40evil.com/v1",
            "https://api.example.com/v1%2fchat",
            "https://api.example.com\\@evil.com/v1",
            "https://api.example.com/v1\r\nX:1",
            "https://api.example.com/v1 ",
            " https://api.example.com/v1",
            "https://api.exämple.com/v1",
            f"https://{SECRET_SENTINEL}.example.com/v1",
            "https://sk-1234567890abcdef.example.com/v1",
            "https://sk-ant-api03-abc.example.com/v1",
            "https://sk-proj-abc123.example.com/v1",
            "https://apikey.example.com/v1",
            "https://my-secret.example.com/v1",
            "file:///etc/passwd",
            None,
            123,
        ]
        for idx, url in enumerate(bad):
            d = self._make_dir(f"url_bad_{idx}")
            self._write_cfg(
                d,
                {
                    "provider": {
                        "p": {
                            "npm": "@ai-sdk/openai-compatible",
                            "options": {"baseURL": url},
                            "models": {"m": {}},
                        }
                    }
                },
            )
            res = detect(d, ["m"])
            self.assertEqual(res["endpoints"], {}, msg=repr(url))
            self._assert_no_leak(json.dumps(res, ensure_ascii=False))
            self.assertIn("baseURL", res["notice"])

    def test_no_guessing_by_name_and_multi_candidate(self) -> None:
        d = self._make_dir("no_guess")
        self._write_cfg(
            d,
            {
                "model": "openai/gpt-4o",
                "provider": {
                    "openai": {
                        "npm": "@ai-sdk/openai",
                        "models": {"gpt-4o": {}},
                    },
                    "openai-compatible": {
                        "options": {"baseURL": "https://a.example.com/v1"},
                        "models": {"gpt-4o": {}},
                    },
                    "alias_only": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": "https://b.example.com/v1"},
                        "models": {"internal-id": {"name": "gpt-4o", "id": "gpt-4o"}},
                    },
                    "wrong_case_key": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseUrl": "https://c.example.com/v1"},
                        "models": {"gpt-4o": {}},
                    },
                },
            },
        )
        res = detect(d, ["gpt-4o", "openai/gpt-4o"])
        self.assertEqual(res["provider"], "openai")
        self.assertEqual(res["model"], "gpt-4o")
        self.assertEqual(res["endpoints"], {})

        # Multiple compatible candidates (even with same URL) -> refuse to guess
        d_multi = self._make_dir("multi")
        self._write_cfg(
            d_multi,
            {
                "provider": {
                    "p1": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": "https://same.example.com/v1"},
                        "models": {"shared": {}},
                    },
                    "p2": {
                        "npm": "@ai-sdk/openai",
                        "options": {"baseURL": "https://same.example.com/v1"},
                        "models": {"shared": {}},
                    },
                }
            },
        )
        res_multi = detect(d_multi, ["shared"])
        self.assertEqual(res_multi["endpoints"], {})
        self.assertIn("多个兼容 provider", res_multi["notice"])

        # Disabled provider excluded -> remaining single candidate succeeds
        d_dis = self._make_dir("disabled_prov")
        self._write_cfg(
            d_dis,
            {
                "disabled_providers": ["p1"],
                "provider": {
                    "p1": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": "https://one.example.com/v1"},
                        "models": {"m": {}},
                    },
                    "p2": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": "https://two.example.com/v1"},
                        "models": {"m": {}},
                    },
                    "p3": {
                        "npm": "@ai-sdk/openai-compatible",
                        "disabled": True,
                        "options": {"baseURL": "https://three.example.com/v1"},
                        "models": {"m": {}},
                    },
                },
            },
        )
        res_dis = detect(d_dis, ["m"])
        self.assertEqual(res_dis["endpoints"], {"m": "https://two.example.com/v1/chat/completions"})
        self.assertIn("已禁用", res_dis["notice"])

        # enabled_providers restricts
        d_en = self._make_dir("enabled_prov")
        self._write_cfg(
            d_en,
            {
                "enabled_providers": ["p2"],
                "provider": {
                    "p1": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": "https://one.example.com/v1"},
                        "models": {"m": {}},
                    },
                    "p2": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": "https://two.example.com/v1"},
                        "models": {"m": {}},
                    },
                },
            },
        )
        self.assertEqual(
            detect(d_en, ["m"])["endpoints"],
            {"m": "https://two.example.com/v1/chat/completions"},
        )

    def test_beaver_conflict_and_team_disabled(self) -> None:
        conflict_configs = [
            {"command": {"beaver": {"template": "hi"}}},
            {"commands": {"Beaver": {}}},
            {"agent": {"beaver": {}}},
            {"mcp": {"beaver": {"type": "local"}}},
            {"plugin": ["./plugins/beaver.js"]},
            {"plugin": ["beaver"]},
            {"plugin": ["@scope/beaver@1.0.0"]},
            {"plugin": ["file:///x/beaver.ts"]},
            {"tools": {"beaver": True}},
        ]
        for idx, cfg in enumerate(conflict_configs):
            d = self._make_dir(f"conflict_{idx}")
            self._write_cfg(d, cfg)
            res = detect(d, [])
            self.assertIn("beaver 同名入口冲突", res["notice"], msg=repr(cfg))

        # Non-conflict own workshop plugin name
        d_own = self._make_dir("own_plugin")
        self._write_cfg(d_own, {"plugin": ["./plugins/beaver-workshop.js"], "model": "a/b"})
        res_own = detect(d_own, [])
        self.assertNotIn("冲突", res_own["notice"])

        disabled_configs = [
            {"tools": {"beaver_team": False}},
            {"tools": {"beaver_*": False}},
            {"tools": {"*": False}},
            {"permission": "deny"},
            {"permission": {"beaver_team": "deny"}},
            {"permission": {"*": "deny"}},
            {"permission": {"beaver_team": {"*": "deny"}}},
            {"permission": {"tool": {"beaver_team": "deny"}}},
            {"agent": {"plan": {"tools": {"beaver_team": False}}}},
            {"disabled_tools": ["beaver_team"]},
            {"mcp": {"beaver_team": {"enabled": False}}},
        ]
        for idx, cfg in enumerate(disabled_configs):
            d = self._make_dir(f"team_off_{idx}")
            self._write_cfg(d, cfg)
            res = detect(d, [])
            self.assertIn("beaver_team", res["notice"], msg=repr(cfg))
            self.assertIn("禁用", res["notice"], msg=repr(cfg))

        # Specific allow overrides wildcard deny
        not_disabled = [
            {"tools": {"*": False, "beaver_team": True}},
            {"tools": {"beaver_team": True, "*": False}},
            {"permission": {"*": "deny", "beaver_team": "allow"}},
            {"permission": {"bash": "ask"}},
        ]
        for idx, cfg in enumerate(not_disabled):
            d = self._make_dir(f"team_on_{idx}")
            self._write_cfg(d, cfg)
            res = detect(d, [])
            self.assertNotIn("beaver_team", res["notice"], msg=repr(cfg))
            if "permission" in cfg:
                self.assertIn("特殊权限", res["notice"], msg=repr(cfg))

    def test_filesystem_permissions_not_modified(self) -> None:
        # Read-only file & directory -> succeeds unchanged
        d_ro = self._make_dir("ro_cfg")
        f_ro = self._write_cfg(d_ro, {"model": "a/b"})
        os.chmod(f_ro, 0o400)
        os.chmod(d_ro, 0o500)
        self.addCleanup(os.chmod, f_ro, 0o600)
        self.addCleanup(os.chmod, d_ro, 0o700)
        res = detect(d_ro, [])
        self.assertEqual((res["provider"], res["model"]), ("a", "b"))
        self.assertEqual(stat.S_IMODE(f_ro.stat().st_mode), 0o400)
        self.assertEqual(stat.S_IMODE(d_ro.stat().st_mode), 0o500)

        # World-writable file -> reads with special permission notice, does not chmod
        d_ww = self._make_dir("ww_cfg")
        f_ww = self._write_cfg(d_ww, {"model": "a/b"})
        os.chmod(f_ww, 0o602)
        self.addCleanup(os.chmod, f_ww, 0o600)
        res_ww = detect(d_ww, [])
        self.assertIn("特殊权限", res_ww["notice"])
        self.assertEqual(stat.S_IMODE(f_ww.stat().st_mode), 0o602)

        # Unreadable file -> sanitized ValueError, mode untouched
        d_no = self._make_dir("no_read_file")
        f_no = self._write_cfg(d_no, {"model": "a/b"})
        os.chmod(f_no, 0o000)
        self.addCleanup(os.chmod, f_no, 0o600)
        exc = self._assert_rejects(d_no)
        self.assertIn("权限", str(exc))
        self.assertEqual(stat.S_IMODE(f_no.stat().st_mode), 0o000)

        # Unreadable dir -> sanitized ValueError, mode untouched
        d_nodir = self._make_dir("no_read_dir")
        self._write_cfg(d_nodir, {"model": "a/b"})
        os.chmod(d_nodir, 0o000)
        self.addCleanup(os.chmod, d_nodir, 0o700)
        exc_d = self._assert_rejects(d_nodir)
        self.assertIn("权限", str(exc_d))
        self.assertEqual(stat.S_IMODE(d_nodir.stat().st_mode), 0o000)

    def test_invalid_requested_model_names_skipped(self) -> None:
        d = self._make_dir("bad_req")
        self._write_cfg(
            d,
            {
                "model": "p/ok",
                "provider": {
                    "p": {
                        "npm": "@ai-sdk/openai-compatible",
                        "options": {"baseURL": "https://api.example.com/v1"},
                        "models": {"ok": {}},
                    }
                },
            },
        )
        res = detect(d, ["", "   ", "bad\nname", "{env:X}", "ok"])
        self.assertEqual(res["endpoints"], {"ok": "https://api.example.com/v1/chat/completions"})
        self.assertIn("无效", res["notice"])
        self._assert_no_leak(json.dumps(res, ensure_ascii=False), "{env:X}")


if __name__ == "__main__":
    unittest.main()
