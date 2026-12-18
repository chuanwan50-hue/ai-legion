#!/usr/bin/env python3
"""Offline isolated test suite for 源码/core/video_jobs.py.

Uses only Python 3.12 stdlib, local 127.0.0.1 mock servers, and a dedicated
sandbox directory under ``验证/sandbox/``. Never deletes files or directories.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator, Mapping
from email.parser import BytesParser
from email.policy import default as email_default
import hashlib
import http.server
import json
import os
from pathlib import Path
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

WORK_ROOT = Path(__file__).resolve().parents[1]
CORE_DIR = WORK_ROOT / "源码" / "core"
SANDBOX_ROOT = WORK_ROOT / "验证" / "sandbox"
RUN_DIR = SANDBOX_ROOT / f"video_jobs_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}"
RUN_DIR.mkdir(parents=True, exist_ok=True)
ENV_DIR = RUN_DIR / "_env"
ENV_DIR.mkdir(exist_ok=True)

if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

import video_jobs  # noqa: E402

_CASE_SEQ = 0
_CASE_LOCK = threading.Lock()

OWNER_A = hashlib.sha256(b"session-alpha").hexdigest()
OWNER_B = hashlib.sha256(b"session-beta").hexdigest()
KEY_ENV_A = "BEAVER_KEY_VIDEO_MOCK_A"
KEY_ENV_B = "BEAVER_KEY_VIDEO_MOCK_B"
SECRET_TOKEN_A = "SENTINEL_VIDEO_TOKEN_A_9f8e7d6c"
SECRET_TOKEN_B = "SENTINEL_VIDEO_TOKEN_B_1a2b3c4d"
SECRET_OPENAI = "SENTINEL_OPENAI_DO_NOT_READ_5555"
SECRET_BODY = "SENTINEL_UPSTREAM_BODY_LEAK_7777"
SECRET_LOC = "SENTINEL_REDIRECT_LOC_LEAK_8888"


def _next_dir(label: str) -> Path:
    global _CASE_SEQ
    with _CASE_LOCK:
        _CASE_SEQ += 1
        seq = _CASE_SEQ
    safe = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in label)[:40]
    path = RUN_DIR / f"{seq:03d}_{safe}"
    path.mkdir(parents=True, exist_ok=False)
    return path


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    base = {
        "HOME": str(ENV_DIR),
        "TMPDIR": str(ENV_DIR),
        "PATH": os.environ.get("PATH", ""),
    }
    if extra:
        base.update(extra)
    return base


class ForbiddenEnvGuard(Mapping[str, str]):
    """Mapping wrapper that fails immediately when a forbidden env key is read."""

    def __init__(self, data: dict[str, str], allowed: set[str]) -> None:
        self._data = dict(data)
        self._allowed = set(allowed)
        self.reads: list[str] = []

    def _check(self, key: str) -> None:
        self.reads.append(key)
        if key not in self._allowed:
            raise AssertionError(f"forbidden env read: {key}")

    def __getitem__(self, key: str) -> str:
        self._check(key)
        return self._data[key]

    def get(self, key: str, default: str | None = None) -> str | None:
        self._check(key)
        return self._data.get(key, default)

    def __contains__(self, key: object) -> bool:
        if isinstance(key, str):
            self._check(key)
            return key in self._data
        return False

    def __iter__(self) -> Iterator[str]:
        raise AssertionError("forbidden env iteration")

    def __len__(self) -> int:
        raise AssertionError("forbidden env len")


def _parse_multipart(content_type: str, body: bytes) -> dict[str, str]:
    raw = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("ascii") + body
    msg = BytesParser(policy=email_default).parsebytes(raw)
    if not msg.is_multipart():
        raise AssertionError("request body is not multipart/form-data")
    fields: dict[str, str] = {}
    for part in msg.iter_parts():
        name = part.get_param("name", header="content-disposition")
        assert isinstance(name, str), "multipart field missing name"
        payload = part.get_payload(decode=True)
        assert payload is not None
        fields[name] = payload.decode("utf-8")
    return fields


class _MockServer:
    """Local 127.0.0.1 HTTP/1.1 mock server backed by a custom route handler."""

    def __init__(
        self,
        handler_fn: Callable[[http.server.BaseHTTPRequestHandler, str, str, bytes], None],
    ) -> None:
        self.handler_fn = handler_fn
        self.lock = threading.Lock()
        self.requests: list[dict[str, object]] = []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: object) -> None:
                return

            def _dispatch(self, method: str) -> None:
                cl = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(cl) if cl > 0 else b""
                with outer.lock:
                    outer.requests.append(
                        {
                            "method": method,
                            "path": self.path,
                            "headers": {k.lower(): v for k, v in self.headers.items()},
                            "body": body,
                        }
                    )
                outer.handler_fn(self, method, self.path, body)

            def do_POST(self) -> None:
                self._dispatch("POST")

            def do_GET(self) -> None:
                self._dispatch("GET")

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True
            allow_reuse_address = True

        self._server = Server(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}/v1"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()

    def count(self, method: str | None = None, path: str | None = None) -> int:
        with self.lock:
            return sum(
                1
                for r in self.requests
                if (method is None or r["method"] == method)
                and (path is None or r["path"] == path)
            )

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5.0)


def _send_json(h: http.server.BaseHTTPRequestHandler, status: int, obj: object, extra: dict[str, str] | None = None) -> None:
    raw = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    _send_bytes(h, status, raw, "application/json; charset=utf-8", extra)


def _send_bytes(
    h: http.server.BaseHTTPRequestHandler,
    status: int,
    raw: bytes,
    content_type: str | None,
    extra: dict[str, str] | None = None,
) -> None:
    h.send_response(status)
    if content_type is not None:
        h.send_header("Content-Type", content_type)
    h.send_header("Content-Length", str(len(raw)))
    h.send_header("Connection", "close")
    if extra:
        for k, v in extra.items():
            h.send_header(k, v)
    h.end_headers()
    if raw:
        h.wfile.write(raw)


def _send_chunked(
    h: http.server.BaseHTTPRequestHandler,
    status: int,
    chunks: list[bytes],
    content_type: str,
    *,
    finish: bool = True,
) -> None:
    h.send_response(status)
    h.send_header("Content-Type", content_type)
    h.send_header("Transfer-Encoding", "chunked")
    h.send_header("Connection", "close")
    h.end_headers()
    for ch in chunks:
        try:
            h.wfile.write(f"{len(ch):x}\r\n".encode("ascii") + ch + b"\r\n")
            h.wfile.flush()
        except OSError:
            return
    if finish:
        try:
            h.wfile.write(b"0\r\n\r\n")
            h.wfile.flush()
        except OSError:
            return


def _assert_panel_shape(tc: unittest.TestCase, state: dict) -> None:
    tc.assertEqual(set(state.keys()), {"channels", "default", "jobs"})
    tc.assertIsInstance(state["channels"], list)
    tc.assertIsInstance(state["default"], str)
    tc.assertIsInstance(state["jobs"], list)
    for ch in state["channels"]:
        tc.assertEqual(set(ch.keys()), {"id", "name", "base", "model", "key_env", "enabled"})
        tc.assertIs(type(ch["enabled"]), bool)
    for job in state["jobs"]:
        tc.assertEqual(set(job.keys()), {"id", "channel", "prompt", "status", "remote", "path", "error", "seconds", "size"})
    json.dumps(state, allow_nan=False)


class VideoJobsTests(unittest.TestCase):
    def setUp(self) -> None:
        self._servers: list[_MockServer] = []

    def tearDown(self) -> None:
        for srv in self._servers:
            srv.close()

    def _start_server(self, fn: Callable[[http.server.BaseHTTPRequestHandler, str, str, bytes], None]) -> _MockServer:
        srv = _MockServer(fn)
        self._servers.append(srv)
        return srv

    def _setup_channel(self, home: Path, base: str, *, key_env: str = KEY_ENV_A, name: str = "Local", model: str = "sora-2", make_default: bool = True) -> str:
        s1 = video_jobs.panel(home, {"cmd": "save", "name": name, "base": base, "model": model, "key_env": key_env})
        _assert_panel_shape(self, s1)
        ch = next(c for c in s1["channels"] if c["name"] == name)
        self.assertFalse(ch["enabled"])
        s2 = video_jobs.panel(home, {"cmd": "enable", "channel": ch["id"], "enabled": True})
        _assert_panel_shape(self, s2)
        if make_default:
            s3 = video_jobs.panel(home, {"cmd": "default", "channel": ch["id"]})
            _assert_panel_shape(self, s3)
            self.assertEqual(s3["default"], ch["id"])
        return ch["id"]

    def test_pure_stdlib_imports(self) -> None:
        tree = ast.parse((CORE_DIR / "video_jobs.py").read_text(encoding="utf-8"))
        imports: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
        self.assertTrue(imports <= sys.stdlib_module_names, f"non-stdlib imports: {imports - sys.stdlib_module_names}")

    def test_panel_lifecycle_validation_and_redaction(self) -> None:
        home = _next_dir("panel_lifecycle") / "data"
        empty = video_jobs.panel(home, {"cmd": "list"})
        self.assertEqual(empty, {"channels": [], "default": "", "jobs": []})
        self.assertFalse(home.exists())

        with self.assertRaises(ValueError):
            video_jobs.panel(home, {"cmd": "unknown"})

        # Save normalizes https base and defaults enabled=False
        max_env = "BEAVER_KEY_" + "A" * 117
        state = video_jobs.panel(
            home,
            {"cmd": "save", "name": "  Main  ", "base": "https://EXAMPLE.COM:443/v1/", "model": "sora-2", "key_env": max_env},
        )
        _assert_panel_shape(self, state)
        self.assertTrue((home / "video_jobs.sqlite3").is_file())
        self.assertFalse((home / "legion.sqlite3").exists())
        if os.name == "posix":
            self.assertEqual((home.stat().st_mode) & 0o777, 0o700)
            self.assertEqual((home / "video_jobs.sqlite3").stat().st_mode & 0o777, 0o600)

        ch = state["channels"][0]
        self.assertEqual(ch["name"], "Main")
        self.assertEqual(ch["base"], "https://example.com/v1")
        self.assertEqual(ch["key_env"], max_env)
        self.assertFalse(ch["enabled"])
        self.assertEqual(state["default"], "")

        # Duplicate name (case-insensitive) and duplicate (base, model, key_env) rejected
        with self.assertRaises(ValueError):
            video_jobs.panel(home, {"cmd": "save", "name": "main", "base": "https://other.example/v1", "model": "m2"})
        with self.assertRaises(ValueError):
            video_jobs.panel(home, {"cmd": "save", "name": "Alias", "base": "https://example.com/v1", "model": "sora-2", "key_env": max_env})

        # Same (base, model) with different key_env allowed (omitted/None/empty -> "")
        s_nokey = video_jobs.panel(home, {"cmd": "save", "name": "NoKey", "base": "https://example.com/v1", "model": "sora-2"})
        self.assertEqual(s_nokey["channels"][1]["key_env"], "")
        s_root = video_jobs.panel(home, {"cmd": "save", "name": "LocalRoot", "base": "http://127.0.0.1:18080/", "model": "sora-2", "key_env": None})
        self.assertEqual(s_root["channels"][2]["base"], "http://127.0.0.1:18080")
        self.assertEqual(s_root["channels"][2]["key_env"], "")

        # Forbidden keys / plaintext secrets rejected without echo
        for bad_payload in [
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "api_key": "sk-RAWSECRET1"},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "token": "tok-RAWSECRET2"},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "enabled": True},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "extra": 1},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "key_env": "sk-RAWSECRET3"},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "key_env": "OPENAI_API_KEY"},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "key_env": "{env:BEAVER_KEY_X}"},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "key_env": "BEAVER_KEY_"},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "key_env": "BEAVER_KEY_lower"},
            {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m", "key_env": "BEAVER_KEY_" + "A" * 118},
        ]:
            with self.assertRaises(ValueError) as ctx:
                video_jobs.panel(home, bad_payload)
            self.assertNotIn("RAWSECRET", str(ctx.exception))

        # Bad base URLs rejected without echoing credentials
        for bad_url in [
            "http://example.com/v1",
            "http://localhost:8080/v1",
            "http://127.0.0.2:8080/v1",
            "http://0.0.0.0:8080/v1",
            "http://[::1]:8080/v1",
            "http://169.254.169.254/latest",
            "http://127.0.0.1/v1",
            "http://127.0.0.1:08080/v1",
            "http://127.0.0.1:70000/v1",
            "file:///etc/passwd",
            "ftp://example.com/v1",
            "https://user:PASSSECRET@example.com/v1",
            "https://example.com/v1?key=1",
            "https://example.com/v1#frag",
            "https://example.com/v1/../v2",
            "https://example.com/v1/%2e%2e/v2",
            "https://example.com/v1/%2f/v2",
            "https://example.com//v1",
            "https://example.com/v1\\x",
            " https://example.com/v1",
            "https://example.com/v1\r\n",
        ]:
            with self.assertRaises(ValueError, msg=bad_url) as ctx:
                video_jobs.panel(home, {"cmd": "save", "name": "bad", "base": bad_url, "model": "m"})
            self.assertNotIn("PASSSECRET", str(ctx.exception))

        # Default requires enabled; enable requires strict bool; disabling clears default
        with self.assertRaises(ValueError):
            video_jobs.panel(home, {"cmd": "default", "channel": ch["id"]})
        with self.assertRaises(ValueError):
            video_jobs.panel(home, {"cmd": "enable", "channel": ch["id"], "enabled": 1})
        video_jobs.panel(home, {"cmd": "enable", "channel": ch["id"], "enabled": True})
        s_def = video_jobs.panel(home, {"cmd": "default", "channel": ch["id"]})
        self.assertEqual(s_def["default"], ch["id"])
        s_dis = video_jobs.panel(home, {"cmd": "enable", "channel": ch["id"], "enabled": False})
        self.assertEqual(s_dis["default"], "")

        # Clearing default with ""
        video_jobs.panel(home, {"cmd": "enable", "channel": ch["id"], "enabled": True})
        video_jobs.panel(home, {"cmd": "default", "channel": ch["id"]})
        s_clr = video_jobs.panel(home, {"cmd": "default", "channel": ""})
        self.assertEqual(s_clr["default"], "")

    def test_full_happy_path_multipart_poll_download_and_env_isolation(self) -> None:
        polls = {"n": 0}
        captured_fields: dict[str, str] = {}
        captured_auth: list[str | None] = []
        video_bytes = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isomFAKEVIDEO123456"

        def handler(h: http.server.BaseHTTPRequestHandler, method: str, path: str, body: bytes) -> None:
            captured_auth.append(h.headers.get("Authorization"))
            if method == "POST" and path == "/v1/videos":
                captured_fields.update(_parse_multipart(h.headers.get("Content-Type", ""), body))
                _send_json(h, 200, {"id": "vid_ok_001", "object": "video", "status": "queued", "progress": 0})
            elif method == "GET" and path == "/v1/videos/vid_ok_001":
                polls["n"] += 1
                if polls["n"] == 1:
                    _send_json(h, 200, {"id": "vid_ok_001", "object": "video", "status": "in_progress", "progress": 50})
                else:
                    _send_json(h, 200, {"id": "vid_ok_001", "object": "video", "status": "completed", "progress": 100})
            elif method == "GET" and path == "/v1/videos/vid_ok_001/content":
                _send_bytes(
                    h,
                    200,
                    video_bytes,
                    "video/mp4",
                    extra={"Content-Disposition": 'attachment; filename="../../evil.mp4"'},
                )
            else:
                _send_json(h, 404, {"error": "not found"})

        srv = self._start_server(handler)
        home = _next_dir("happy_path") / "home"
        raw_env = {KEY_ENV_A: SECRET_TOKEN_A, KEY_ENV_B: SECRET_TOKEN_B, "OPENAI_API_KEY": SECRET_OPENAI}

        # No env reads during panel setup, chat create, pending status, or approve
        no_env = ForbiddenEnvGuard(raw_env, allowed=set())
        with mock.patch.object(os, "environ", no_env):
            ch_id = self._setup_channel(home, srv.base, key_env=KEY_ENV_A)
            verbatim_prompt = "  第一行：海边日出\n第二行：慢镜头推进  "
            job = video_jobs.chat(home, OWNER_A, "turn-1", {"action": "video", "prompt": verbatim_prompt})
            self.assertEqual(job["status"], "pending")
            self.assertEqual(job["prompt"], verbatim_prompt)
            self.assertEqual(job["seconds"], 5)
            self.assertEqual(job["size"], "")
            self.assertEqual(job["path"], "")
            self.assertEqual(job["error"], "")
            json.dumps(job, allow_nan=False)

            still_pending = video_jobs.chat(home, OWNER_A, "turn-1", {"action": "video_status", "job": job["id"]})
            self.assertEqual(still_pending["status"], "pending")
            self.assertEqual(srv.count(), 0)

            # Approve cannot modify content or accept extra fields
            with self.assertRaises(ValueError):
                video_jobs.panel(home, {"cmd": "approve", "job": job["id"], "prompt": "hacked"})
            p_after = video_jobs.panel(home, {"cmd": "approve", "job": job["id"]})
            _assert_panel_shape(self, p_after)
            self.assertEqual(p_after["jobs"][0]["status"], "approved")
            self.assertEqual(p_after["jobs"][0]["prompt"], verbatim_prompt)
            self.assertEqual(srv.count(), 0)

            # Double approve rejected
            with self.assertRaises(ValueError):
                video_jobs.panel(home, {"cmd": "approve", "job": job["id"]})

        self.assertEqual(no_env.reads, [])

        # Submit, poll, download read ONLY KEY_ENV_A
        only_a = ForbiddenEnvGuard(raw_env, allowed={KEY_ENV_A})
        with mock.patch.object(os, "environ", only_a):
            r1 = video_jobs.chat(home, OWNER_A, "turn-2", {"action": "video_status", "job": job["id"]})
            self.assertEqual(r1["status"], "queued")
            self.assertEqual(r1["remote"], "vid_ok_001")
            self.assertEqual(captured_fields, {"model": "sora-2", "prompt": verbatim_prompt, "seconds": "5"})

            r2 = video_jobs.chat(home, OWNER_A, "turn-3", {"action": "video_status", "job": job["id"]})
            self.assertEqual(r2["status"], "in_progress")
            self.assertEqual(r2["progress"], 50)
            self.assertEqual(r2["path"], "")

            r3 = video_jobs.chat(home, OWNER_A, "turn-4", {"action": "video_status", "job": job["id"]})
            self.assertEqual(r3["status"], "completed")
            self.assertEqual(r3["progress"], 100)
            saved = Path(r3["path"])
            self.assertEqual(saved, home / "videos" / f"{job['id']}.mp4")
            self.assertEqual(saved.read_bytes(), video_bytes)
            self.assertFalse((home / "evil.mp4").exists())
            if os.name == "posix":
                self.assertEqual(saved.stat().st_mode & 0o777, 0o600)

        self.assertEqual(captured_auth, [f"Bearer {SECRET_TOKEN_A}"] * 4)
        self.assertEqual(srv.count("POST", "/v1/videos"), 1)

        # Already completed: no env reads, no HTTP calls
        with mock.patch.object(os, "environ", ForbiddenEnvGuard(raw_env, allowed=set())):
            r4 = video_jobs.chat(home, OWNER_A, "turn-5", {"action": "video_status", "job": job["id"]})
            self.assertEqual(r4["status"], "completed")
            self.assertEqual(r4["path"], str(saved))
            self.assertEqual(srv.count(), 4)
            p_final = video_jobs.panel(home, {"cmd": "list"})
            _assert_panel_shape(self, p_final)
            self.assertEqual(p_final["jobs"][0]["path"], str(saved))
            self.assertEqual(p_final["jobs"][0]["channel"], ch_id)

        # Secret never persisted in SQLite raw bytes
        db_bytes = (home / "video_jobs.sqlite3").read_bytes()
        self.assertNotIn(SECRET_TOKEN_A.encode(), db_bytes)
        self.assertNotIn(SECRET_TOKEN_B.encode(), db_bytes)
        self.assertNotIn(SECRET_OPENAI.encode(), db_bytes)

    def test_immediate_completed_chunked_webm_and_no_auth_header(self) -> None:
        captured: dict[str, object] = {}
        payload_chunks = [b"\x1a\x45\xdf\xa3chunk1-", b"chunk2-end"]

        def handler(h: http.server.BaseHTTPRequestHandler, method: str, path: str, body: bytes) -> None:
            if method == "POST" and path == "/v1/videos":
                captured["auth"] = h.headers.get("Authorization")
                captured["fields"] = _parse_multipart(h.headers.get("Content-Type", ""), body)
                _send_json(h, 201, {"id": "vid.fast-2", "status": "completed"})
            elif method == "GET" and path == "/v1/videos/vid.fast-2/content":
                captured["dl_auth"] = h.headers.get("Authorization")
                _send_chunked(h, 200, payload_chunks, "video/webm")
            else:
                _send_json(h, 404, {"error": "nope"})

        srv = self._start_server(handler)
        home = _next_dir("chunked_webm") / "home"
        ch_id = self._setup_channel(home, srv.base, key_env="", make_default=False, model="veo-fast")

        # Without default and without explicit channel -> rejected
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_A, "t0", {"action": "video", "prompt": "hi"})

        # Bad seconds / size rejected
        for bad in [{"seconds": True}, {"seconds": 0}, {"seconds": 121}, {"seconds": 5.0}, {"size": "1280X720"}, {"size": "10x10"}, {"size": "1280x720\r\n"}]:
            with self.assertRaises(ValueError):
                video_jobs.chat(home, OWNER_A, "t0", {"action": "video", "prompt": "hi", "channel": ch_id, **bad})

        job = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "cat", "channel": ch_id, "seconds": 8, "size": "1280x720"})
        video_jobs.panel(home, {"cmd": "approve", "job": job["id"]})
        with mock.patch.dict(os.environ, _clean_env(), clear=True):
            done = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
        self.assertEqual(done["status"], "completed")
        self.assertEqual(Path(done["path"]).suffix, ".webm")
        self.assertEqual(Path(done["path"]).read_bytes(), b"".join(payload_chunks))
        self.assertIsNone(captured["auth"])
        self.assertIsNone(captured["dl_auth"])
        self.assertEqual(captured["fields"], {"model": "veo-fast", "prompt": "cat", "seconds": "8", "size": "1280x720"})

    def test_dedup_owner_turn_single_approval_and_wrong_owner(self) -> None:
        srv = self._start_server(lambda h, m, p, b: _send_json(h, 200, {"id": "vid_x", "status": "queued"}))
        home = _next_dir("dedup_owner") / "home"
        self._setup_channel(home, srv.base, key_env="")

        j1 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "first", "seconds": 4})
        j1_dup = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "second-ignored", "seconds": 9})
        self.assertEqual(j1_dup["id"], j1["id"])
        self.assertEqual(j1_dup["prompt"], "first")
        self.assertEqual(j1_dup["seconds"], 4)

        # Different turn or different owner creates distinct job
        j2 = video_jobs.chat(home, OWNER_A, "t2", {"action": "video", "prompt": "turn2"})
        j3 = video_jobs.chat(home, OWNER_B, "t1", {"action": "video", "prompt": "ownerB"})
        self.assertEqual(len({j1["id"], j2["id"], j3["id"]}), 3)

        # Approving j1 leaves j2 and j3 pending
        video_jobs.panel(home, {"cmd": "approve", "job": j1["id"]})
        snap = video_jobs.panel(home, {"cmd": "list"})
        by_id = {j["id"]: j["status"] for j in snap["jobs"]}
        self.assertEqual(by_id, {j1["id"]: "approved", j2["id"]: "pending", j3["id"]: "pending"})

        # Wrong owner rejected for pending & approved without triggering HTTP
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_B, "t1", {"action": "video_status", "job": j1["id"]})
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_B, "t1", {"action": "video_status", "job": j2["id"]})
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": "0" * 32})
        self.assertEqual(srv.count(), 0)

        # Correct owner submits j1, wrong owner still rejected while queued
        r = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": j1["id"]})
        self.assertEqual(r["status"], "queued")
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_B, "t1", {"action": "video_status", "job": j1["id"]})
        self.assertEqual(srv.count(), 1)

    def test_deny_and_disable_rejections(self) -> None:
        srv = self._start_server(lambda h, m, p, b: _send_json(h, 200, {"id": "vid_d", "status": "queued"}))
        home = _next_dir("deny_disable") / "home"
        ch_id = self._setup_channel(home, srv.base, key_env="")

        # Deny pending
        j_pend = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "p1"})
        video_jobs.panel(home, {"cmd": "deny", "job": j_pend["id"]})
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": j_pend["id"]})
        with self.assertRaises(ValueError):
            video_jobs.panel(home, {"cmd": "approve", "job": j_pend["id"]})

        # Approve then deny before submit
        j_app = video_jobs.chat(home, OWNER_A, "t2", {"action": "video", "prompt": "p2"})
        video_jobs.panel(home, {"cmd": "approve", "job": j_app["id"]})
        video_jobs.panel(home, {"cmd": "deny", "job": j_app["id"]})
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_A, "t2", {"action": "video_status", "job": j_app["id"]})
        self.assertEqual(srv.count(), 0)

        # Approve then disable channel -> refused, no HTTP; queued then disable -> refused
        j_dis = video_jobs.chat(home, OWNER_A, "t3", {"action": "video", "prompt": "p3"})
        j_q = video_jobs.chat(home, OWNER_A, "t4", {"action": "video", "prompt": "p4"})
        j_p_dis = video_jobs.chat(home, OWNER_A, "t5", {"action": "video", "prompt": "p5"})
        video_jobs.panel(home, {"cmd": "approve", "job": j_dis["id"]})
        video_jobs.panel(home, {"cmd": "approve", "job": j_q["id"]})
        self.assertEqual(video_jobs.chat(home, OWNER_A, "t4", {"action": "video_status", "job": j_q["id"]})["status"], "queued")
        with self.assertRaises(ValueError):
            video_jobs.panel(home, {"cmd": "deny", "job": j_q["id"]})

        video_jobs.panel(home, {"cmd": "enable", "channel": ch_id, "enabled": False})
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_A, "t6", {"action": "video", "prompt": "p6", "channel": ch_id})
        with self.assertRaises(ValueError):
            video_jobs.panel(home, {"cmd": "approve", "job": j_p_dis["id"]})
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_A, "t3", {"action": "video_status", "job": j_dis["id"]})
        with self.assertRaises(ValueError):
            video_jobs.chat(home, OWNER_A, "t4", {"action": "video_status", "job": j_q["id"]})
        self.assertEqual(srv.count(), 1)

    def test_disable_midflight_preserves_remote_id_and_aborts_download(self) -> None:
        in_post = threading.Event()
        release_post = threading.Event()
        in_dl = threading.Event()
        release_dl = threading.Event()

        def handler(h: http.server.BaseHTTPRequestHandler, method: str, path: str, body: bytes) -> None:
            if method == "POST":
                in_post.set()
                release_post.wait(timeout=5.0)
                _send_json(h, 200, {"id": "vid_mid_1", "status": "completed"})
            elif method == "GET" and path.endswith("/videos/vid_mid_1"):
                _send_json(h, 200, {"id": "vid_mid_1", "status": "completed"})
            elif method == "GET" and path.endswith("/content"):
                in_dl.set()
                release_dl.wait(timeout=5.0)
                _send_bytes(h, 200, b"VIDEO_DATA", "video/mp4")

        srv = self._start_server(handler)
        home = _next_dir("midflight_disable") / "home"
        ch_id = self._setup_channel(home, srv.base, key_env="")
        job = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "mid"})
        video_jobs.panel(home, {"cmd": "approve", "job": job["id"]})

        err_box: list[BaseException] = []

        def run_call() -> None:
            try:
                video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
            except BaseException as exc:
                err_box.append(exc)

        t = threading.Thread(target=run_call)
        t.start()
        self.assertTrue(in_post.wait(timeout=5.0))
        video_jobs.panel(home, {"cmd": "enable", "channel": ch_id, "enabled": False})
        release_post.set()
        t.join(timeout=5.0)
        self.assertEqual(len(err_box), 1)
        self.assertIsInstance(err_box[0], ValueError)
        snap = video_jobs.panel(home, {"cmd": "list"})["jobs"][0]
        self.assertEqual(snap["remote"], "vid_mid_1")
        self.assertEqual(snap["status"], "in_progress")
        self.assertEqual(srv.count("GET", "/v1/videos/vid_mid_1/content"), 0)

        # Re-enable and disable mid-download
        video_jobs.panel(home, {"cmd": "enable", "channel": ch_id, "enabled": True})
        err_box.clear()
        t2 = threading.Thread(target=run_call)
        t2.start()
        self.assertTrue(in_dl.wait(timeout=5.0))
        video_jobs.panel(home, {"cmd": "enable", "channel": ch_id, "enabled": False})
        release_dl.set()
        t2.join(timeout=5.0)
        self.assertEqual(len(err_box), 1)
        self.assertIsInstance(err_box[0], ValueError)
        snap2 = video_jobs.panel(home, {"cmd": "list"})["jobs"][0]
        self.assertEqual(snap2["status"], "in_progress")
        self.assertEqual(snap2["path"], "")
        videos_dir = home / "videos"
        self.assertEqual(list(videos_dir.iterdir()) if videos_dir.exists() else [], [])
        self.assertEqual(srv.count("POST", "/v1/videos"), 1)

    def test_ambiguous_outcomes_never_resend(self) -> None:
        cases = [
            ("timeout", "unknown"),
            ("http_500", "unknown"),
            ("bad_json", "unknown"),
            ("bad_remote_id", "unknown"),
            ("missing_status", "unknown"),
            ("http_401", "failed"),
        ]
        for mode, expected_status in cases:
            with self.subTest(mode=mode):
                def make_handler(cur_mode: str):
                    def handler(h: http.server.BaseHTTPRequestHandler, m: str, p: str, b: bytes) -> None:
                        if cur_mode == "timeout":
                            time.sleep(0.35)
                            try:
                                _send_json(h, 200, {"id": "late", "status": "queued"})
                            except OSError:
                                pass
                        elif cur_mode == "http_500":
                            _send_bytes(h, 500, f"{SECRET_BODY} {SECRET_TOKEN_A}".encode(), "text/plain")
                        elif cur_mode == "bad_json":
                            _send_bytes(h, 200, b"{not-json", "application/json")
                        elif cur_mode == "bad_remote_id":
                            _send_json(h, 200, {"id": "../../etc/passwd", "status": "queued"})
                        elif cur_mode == "missing_status":
                            _send_json(h, 200, {"id": "vid_nostat"})
                        elif cur_mode == "http_401":
                            _send_bytes(h, 401, SECRET_BODY.encode(), "text/plain")
                    return handler

                srv = self._start_server(make_handler(mode))
                home = _next_dir(f"ambig_{mode}") / "home"
                self._setup_channel(home, srv.base, key_env=KEY_ENV_A)
                job = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "x"})
                video_jobs.panel(home, {"cmd": "approve", "job": job["id"]})
                with (
                    mock.patch.dict(os.environ, _clean_env({KEY_ENV_A: SECRET_TOKEN_A}), clear=True),
                    mock.patch.object(video_jobs, "SUBMIT_TIMEOUT", 0.12),
                ):
                    r1 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
                    r2 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
                self.assertEqual(r1["status"], expected_status)
                self.assertEqual(r2["status"], expected_status)
                self.assertTrue(r1["error"])
                self.assertNotIn(SECRET_BODY, r1["error"])
                self.assertNotIn(SECRET_TOKEN_A, r1["error"])
                self.assertEqual(srv.count("POST", "/v1/videos"), 1)
                self.assertEqual(srv.count(), 1)
                db_bytes = (home / "video_jobs.sqlite3").read_bytes()
                self.assertNotIn(SECRET_TOKEN_A.encode(), db_bytes)
                self.assertNotIn(SECRET_BODY.encode(), db_bytes)

    def test_redirects_proxies_credentials_and_tls(self) -> None:
        trap = self._start_server(lambda h, m, p, b: _send_json(h, 200, {"id": "stolen", "status": "queued"}))
        stage = {"mode": "post_redirect"}

        def handler(h: http.server.BaseHTTPRequestHandler, m: str, p: str, b: bytes) -> None:
            loc = f"http://127.0.0.1:{trap.port}/steal?s={SECRET_LOC}"
            if m == "POST" and stage["mode"] == "post_redirect":
                _send_bytes(h, 307, b"", None, extra={"Location": loc})
            elif m == "POST":
                _send_json(h, 200, {"id": "vid_r", "status": "queued"})
            elif m == "GET" and p == "/v1/videos/vid_r" and stage["mode"] == "poll_redirect":
                _send_bytes(h, 302, b"", None, extra={"Location": loc})
            elif m == "GET" and p == "/v1/videos/vid_r":
                _send_json(h, 200, {"id": "vid_r", "status": "completed"})
            elif m == "GET" and p == "/v1/videos/vid_r/content":
                _send_bytes(h, 301, b"", None, extra={"Location": loc})

        srv = self._start_server(handler)
        home = _next_dir("redirect_proxy") / "home"
        self._setup_channel(home, srv.base, key_env=KEY_ENV_A)
        env = _clean_env({
            KEY_ENV_A: SECRET_TOKEN_A,
            "HTTP_PROXY": f"http://127.0.0.1:{trap.port}",
            "HTTPS_PROXY": f"http://127.0.0.1:{trap.port}",
            "http_proxy": f"http://127.0.0.1:{trap.port}",
        })

        # Redirect on POST -> unknown, no trap hit, no resend
        j1 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        video_jobs.panel(home, {"cmd": "approve", "job": j1["id"]})
        with mock.patch.dict(os.environ, env, clear=True):
            r1 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": j1["id"]})
            video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": j1["id"]})
        self.assertEqual(r1["status"], "unknown")
        self.assertNotIn(SECRET_LOC, r1["error"])
        self.assertEqual(srv.count("POST"), 1)

        # Redirect on poll and content
        stage["mode"] = "poll_redirect"
        j2 = video_jobs.chat(home, OWNER_A, "t2", {"action": "video", "prompt": "p"})
        video_jobs.panel(home, {"cmd": "approve", "job": j2["id"]})
        with mock.patch.dict(os.environ, env, clear=True):
            video_jobs.chat(home, OWNER_A, "t2", {"action": "video_status", "job": j2["id"]})
            rp = video_jobs.chat(home, OWNER_A, "t2", {"action": "video_status", "job": j2["id"]})
            self.assertEqual(rp["status"], "queued")
            self.assertNotIn(SECRET_LOC, rp["error"])
            stage["mode"] = "dl_redirect"
            rd = video_jobs.chat(home, OWNER_A, "t2", {"action": "video_status", "job": j2["id"]})
            self.assertEqual(rd["status"], "failed")
            self.assertEqual(rd["path"], "")
            self.assertNotIn(SECRET_LOC, rd["error"])

        self.assertEqual(trap.count(), 0)
        self.assertNotIn(SECRET_LOC.encode(), (home / "video_jobs.sqlite3").read_bytes())

        # Missing or CRLF credential rejected before submit, job remains approved
        j3 = video_jobs.chat(home, OWNER_A, "t3", {"action": "video", "prompt": "p"})
        video_jobs.panel(home, {"cmd": "approve", "job": j3["id"]})
        with mock.patch.dict(os.environ, _clean_env(), clear=True):
            with self.assertRaises(ValueError):
                video_jobs.chat(home, OWNER_A, "t3", {"action": "video_status", "job": j3["id"]})
        with mock.patch.dict(os.environ, _clean_env({KEY_ENV_A: "bad\r\nX-Evil: 1"}), clear=True):
            with self.assertRaises(ValueError) as ctx:
                video_jobs.chat(home, OWNER_A, "t3", {"action": "video_status", "job": j3["id"]})
            self.assertNotIn("X-Evil", str(ctx.exception))
        self.assertEqual(video_jobs.panel(home, {"cmd": "list"})["jobs"][0]["status"], "approved")
        self.assertEqual(srv.count("POST"), 2)

        # HTTPS connection enforces TLS certificate & hostname verification
        conn = video_jobs._open_connection("https", "example.com", 443, 5.0)
        try:
            self.assertTrue(conn._context.check_hostname)
            self.assertEqual(conn._context.verify_mode, ssl.CERT_REQUIRED)
        finally:
            conn.close()

    def test_size_limits_framing_headers_and_download_recovery(self) -> None:
        dl_mode = {"mode": "cl_big"}

        def handler(h: http.server.BaseHTTPRequestHandler, m: str, p: str, b: bytes) -> None:
            if m == "POST":
                _send_json(h, 200, {"id": "vid_sz", "status": "completed"})
            elif m == "GET" and p.endswith("/videos/vid_sz"):
                _send_json(h, 200, {"id": "vid_sz", "status": "completed"})
            elif m == "GET" and p.endswith("/content"):
                cur = dl_mode["mode"]
                if cur == "cl_big":
                    _send_bytes(h, 200, b"x" * 2048, "video/mp4")
                elif cur == "chunked_big":
                    _send_chunked(h, 200, [b"a" * 300, b"b" * 300], "video/mp4")
                elif cur == "bad_ct":
                    _send_bytes(h, 200, b"<html>err</html>", "text/html")
                elif cur == "gzip":
                    _send_bytes(h, 200, b"abc", "video/mp4", extra={"Content-Encoding": "gzip"})
                elif cur == "truncated":
                    _send_chunked(h, 200, [b"partial"], "video/mp4", finish=False)
                elif cur == "ok":
                    _send_bytes(h, 200, b"FULL_OK", "application/octet-stream")
                elif cur == "slow":
                    h.send_response(200)
                    h.send_header("Content-Type", "video/mp4")
                    h.send_header("Content-Length", "100")
                    h.send_header("Connection", "close")
                    h.end_headers()
                    h.wfile.write(b"12345")
                    h.wfile.flush()
                    time.sleep(0.4)

        srv = self._start_server(handler)
        for bad_mode in ("cl_big", "chunked_big", "bad_ct", "gzip"):
            with self.subTest(bad_mode=bad_mode):
                dl_mode["mode"] = bad_mode
                home = _next_dir(f"dl_{bad_mode}") / "home"
                self._setup_channel(home, srv.base, key_env="")
                job = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "p"})
                video_jobs.panel(home, {"cmd": "approve", "job": job["id"]})
                with mock.patch.object(video_jobs, "MAX_VIDEO_BYTES", 512):
                    res = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
                self.assertEqual(res["status"], "failed")
                self.assertEqual(res["path"], "")
                vdir = home / "videos"
                self.assertEqual(list(vdir.iterdir()) if vdir.exists() else [], [])

        # Transient truncated download & slow timeout stay in_progress and recover without re-POST
        posts_before = srv.count("POST")
        home_rec = _next_dir("dl_recover") / "home"
        self._setup_channel(home_rec, srv.base, key_env="")
        dl_mode["mode"] = "truncated"
        job = video_jobs.chat(home_rec, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        video_jobs.panel(home_rec, {"cmd": "approve", "job": job["id"]})
        r1 = video_jobs.chat(home_rec, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
        self.assertEqual(r1["status"], "in_progress")
        self.assertEqual(r1["path"], "")
        self.assertEqual(list((home_rec / "videos").iterdir()), [])

        dl_mode["mode"] = "slow"
        with mock.patch.object(video_jobs, "DOWNLOAD_TIMEOUT", 0.12):
            r2 = video_jobs.chat(home_rec, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
        self.assertEqual(r2["status"], "in_progress")
        self.assertEqual(list((home_rec / "videos").iterdir()), [])

        dl_mode["mode"] = "ok"
        r3 = video_jobs.chat(home_rec, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
        self.assertEqual(r3["status"], "completed")
        self.assertEqual(Path(r3["path"]).read_bytes(), b"FULL_OK")
        self.assertEqual(srv.count("POST") - posts_before, 1)

    def test_poll_remote_id_mismatch_and_transient_error(self) -> None:
        step = {"n": 0}

        def handler(h: http.server.BaseHTTPRequestHandler, m: str, p: str, b: bytes) -> None:
            if m == "POST":
                _send_json(h, 200, {"id": "vid_real", "status": "queued"})
            elif m == "GET" and p == "/v1/videos/vid_real":
                step["n"] += 1
                if step["n"] == 1:
                    _send_json(h, 200, {"id": "vid_other", "status": "completed"})
                elif step["n"] == 2:
                    _send_bytes(h, 502, SECRET_BODY.encode(), "text/plain")
                else:
                    _send_json(h, 200, {"id": "vid_real", "status": "failed", "error": {"message": SECRET_BODY}})

        srv = self._start_server(handler)
        home = _next_dir("poll_edge") / "home"
        self._setup_channel(home, srv.base, key_env="")
        job = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        video_jobs.panel(home, {"cmd": "approve", "job": job["id"]})
        video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})

        r1 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
        self.assertEqual(r1["status"], "queued")
        self.assertTrue(r1["error"])
        r2 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
        self.assertEqual(r2["status"], "queued")
        self.assertNotIn(SECRET_BODY, r2["error"])
        r3 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
        self.assertEqual(r3["status"], "failed")
        self.assertNotIn(SECRET_BODY, r3["error"])
        # Terminal failed makes no further HTTP calls
        calls = srv.count()
        r4 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
        self.assertEqual(r4["status"], "failed")
        self.assertEqual(srv.count(), calls)
        self.assertEqual(srv.count("POST"), 1)

        # Remote cancelled status is terminal with zero extra HTTP calls
        srv_c = self._start_server(
            lambda h, m, p, b: _send_json(h, 200, {"id": "vid_can", "status": "queued"})
            if m == "POST"
            else _send_json(h, 200, {"id": "vid_can", "status": "canceled"})
        )
        home_c = _next_dir("poll_cancelled") / "home"
        self._setup_channel(home_c, srv_c.base, key_env="")
        jc = video_jobs.chat(home_c, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        video_jobs.panel(home_c, {"cmd": "approve", "job": jc["id"]})
        video_jobs.chat(home_c, OWNER_A, "t1", {"action": "video_status", "job": jc["id"]})
        rc1 = video_jobs.chat(home_c, OWNER_A, "t1", {"action": "video_status", "job": jc["id"]})
        self.assertEqual(rc1["status"], "cancelled")
        calls_c = srv_c.count()
        rc2 = video_jobs.chat(home_c, OWNER_A, "t1", {"action": "video_status", "job": jc["id"]})
        self.assertEqual(rc2["status"], "cancelled")
        self.assertEqual(srv_c.count(), calls_c)

    def test_raw_framing_conflicts_oversized_json_and_stale_lease(self) -> None:
        # Conflicting Content-Length + Transfer-Encoding rejected on POST (never resent)
        for label, raw_resp in [
            (
                "cl_te_conflict",
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nTransfer-Encoding: chunked\r\nConnection: close\r\n\r\n2\r\n{}\r\n0\r\n\r\n",
            ),
            (
                "dup_cl",
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}",
            ),
        ]:
            with self.subTest(label=label):
                hits = {"n": 0}
                srv_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                srv_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                srv_sock.bind(("127.0.0.1", 0))
                srv_sock.listen(4)
                srv_sock.settimeout(5.0)
                port = srv_sock.getsockname()[1]

                def serve_once(sock: socket.socket, payload: bytes) -> None:
                    try:
                        conn, _ = sock.accept()
                        with conn:
                            hits["n"] += 1
                            conn.settimeout(1.0)
                            try:
                                conn.recv(4096)
                            except OSError:
                                pass
                            conn.sendall(payload)
                    finally:
                        sock.close()

                t = threading.Thread(target=serve_once, args=(srv_sock, raw_resp), daemon=True)
                t.start()
                home = _next_dir(label) / "home"
                self._setup_channel(home, f"http://127.0.0.1:{port}/v1", key_env="")
                job = video_jobs.chat(home, OWNER_A, "t1", {"action": "video", "prompt": "p"})
                video_jobs.panel(home, {"cmd": "approve", "job": job["id"]})
                r1 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
                r2 = video_jobs.chat(home, OWNER_A, "t1", {"action": "video_status", "job": job["id"]})
                t.join(timeout=5.0)
                self.assertEqual(r1["status"], "unknown")
                self.assertEqual(r2["status"], "unknown")
                self.assertEqual(hits["n"], 1)

        # Oversized JSON response rejected and never resent
        srv_big = self._start_server(
            lambda h, m, p, b: _send_json(h, 200, {"id": "vid_big", "status": "queued", "pad": "x" * 2048})
        )
        home_big = _next_dir("big_json") / "home"
        self._setup_channel(home_big, srv_big.base, key_env="")
        jb = video_jobs.chat(home_big, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        video_jobs.panel(home_big, {"cmd": "approve", "job": jb["id"]})
        with mock.patch.object(video_jobs, "MAX_JSON_BYTES", 256):
            rb1 = video_jobs.chat(home_big, OWNER_A, "t1", {"action": "video_status", "job": jb["id"]})
            rb2 = video_jobs.chat(home_big, OWNER_A, "t1", {"action": "video_status", "job": jb["id"]})
        self.assertEqual(rb1["status"], "unknown")
        self.assertEqual(rb2["status"], "unknown")
        self.assertEqual(srv_big.count("POST"), 1)

        # Stale submitting lease transitions to unknown without resending
        srv_stale = self._start_server(lambda h, m, p, b: _send_json(h, 200, {"id": "never", "status": "queued"}))
        home_stale = _next_dir("stale_lease") / "home"
        self._setup_channel(home_stale, srv_stale.base, key_env="")
        js = video_jobs.chat(home_stale, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        conn = sqlite3.connect(str(home_stale / "video_jobs.sqlite3"))
        try:
            conn.execute(
                "UPDATE jobs SET status = 'submitting', submit_attempts = 1, lease_until = ? WHERE id = ?",
                (time.time() - 5.0, js["id"]),
            )
            conn.commit()
        finally:
            conn.close()
        rs = video_jobs.chat(home_stale, OWNER_A, "t1", {"action": "video_status", "job": js["id"]})
        self.assertEqual(rs["status"], "unknown")
        self.assertEqual(srv_stale.count(), 0)

    def test_symlink_hardlink_and_db_tamper_guards(self) -> None:
        base = _next_dir("links")
        # Relative and .. paths rejected
        with self.assertRaises(ValueError):
            video_jobs.panel(Path("relative/home"), {"cmd": "list"})
        with self.assertRaises(ValueError):
            video_jobs.panel(base / "a" / ".." / "b", {"cmd": "list"})

        # Check symlink support on this volume
        probe_target = base / "probe_target"
        probe_target.mkdir()
        probe_link = base / "probe_link"
        try:
            os.symlink(probe_target, probe_link)
        except OSError:
            self.skipTest("filesystem does not support symlinks")

        # Symlink home and symlink ancestor rejected
        with self.assertRaises(ValueError):
            video_jobs.panel(probe_link, {"cmd": "list"})
        with self.assertRaises(ValueError):
            video_jobs.panel(probe_link / "child", {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m"})

        # Symlink DB (dangling & existing) and WAL sidecar symlink rejected
        outside_file = base / "outside.txt"
        outside_file.write_text("keep", encoding="utf-8")

        h_sym = base / "h_sym"
        h_sym.mkdir()
        os.symlink(outside_file, h_sym / "video_jobs.sqlite3")
        with self.assertRaises(ValueError):
            video_jobs.panel(h_sym, {"cmd": "list"})
        with self.assertRaises(ValueError):
            video_jobs.chat(h_sym, OWNER_A, "t1", {"action": "video", "prompt": "p"})

        h_dang = base / "h_dang"
        h_dang.mkdir()
        os.symlink(base / "does_not_exist", h_dang / "video_jobs.sqlite3")
        with self.assertRaises(ValueError):
            video_jobs.panel(h_dang, {"cmd": "list"})
        with self.assertRaises(ValueError):
            video_jobs.chat(h_dang, OWNER_A, "t1", {"action": "video_status", "job": "a" * 32})

        h_wal = base / "h_wal"
        h_wal.mkdir()
        video_jobs.panel(h_wal, {"cmd": "save", "name": "x", "base": "https://a.example/v1", "model": "m"})
        os.symlink(outside_file, h_wal / "video_jobs.sqlite3-wal")
        with self.assertRaises(ValueError):
            video_jobs.panel(h_wal, {"cmd": "list"})

        # Hardlink DB rejected
        h_hl = base / "h_hl"
        h_hl.mkdir()
        try:
            os.link(outside_file, h_hl / "video_jobs.sqlite3")
        except OSError:
            pass
        else:
            with self.assertRaises(ValueError):
                video_jobs.panel(h_hl, {"cmd": "list"})

        # videos/ symlink to outside dir blocked
        srv = self._start_server(
            lambda h, m, p, b: _send_json(h, 200, {"id": "vid_l", "status": "completed"})
            if m == "POST"
            else _send_bytes(h, 200, b"EVIL", "video/mp4")
        )
        outside_dir = base / "outside_dir"
        outside_dir.mkdir()
        h_vdir = base / "h_vdir"
        h_vdir.mkdir()
        self._setup_channel(h_vdir, srv.base, key_env="")
        os.symlink(outside_dir, h_vdir / "videos")
        j_vd = video_jobs.chat(h_vdir, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        video_jobs.panel(h_vdir, {"cmd": "approve", "job": j_vd["id"]})
        r_vd = video_jobs.chat(h_vdir, OWNER_A, "t1", {"action": "video_status", "job": j_vd["id"]})
        self.assertEqual(r_vd["status"], "failed")
        self.assertEqual(list(outside_dir.iterdir()), [])

        # Pre-planted target symlink and pre-planted target regular file blocked
        h_vfile = base / "h_vfile"
        h_vfile.mkdir()
        self._setup_channel(h_vfile, srv.base, key_env="")
        (h_vfile / "videos").mkdir()
        j_vf = video_jobs.chat(h_vfile, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        os.symlink(outside_file, h_vfile / "videos" / f"{j_vf['id']}.mp4")
        video_jobs.panel(h_vfile, {"cmd": "approve", "job": j_vf["id"]})
        r_vf = video_jobs.chat(h_vfile, OWNER_A, "t1", {"action": "video_status", "job": j_vf["id"]})
        self.assertEqual(r_vf["status"], "failed")
        self.assertEqual(outside_file.read_text(encoding="utf-8"), "keep")

        j_ex = video_jobs.chat(h_vfile, OWNER_A, "t2", {"action": "video", "prompt": "p2"})
        existing = h_vfile / "videos" / f"{j_ex['id']}.mp4"
        existing.write_bytes(b"ORIGINAL")
        video_jobs.panel(h_vfile, {"cmd": "approve", "job": j_ex["id"]})
        r_ex = video_jobs.chat(h_vfile, OWNER_A, "t2", {"action": "video_status", "job": j_ex["id"]})
        self.assertEqual(r_ex["status"], "failed")
        self.assertEqual(existing.read_bytes(), b"ORIGINAL")

        # Tampered channel snapshot or tampered local_path blocked
        h_tamp = base / "h_tamp"
        h_tamp.mkdir()
        ch_id = self._setup_channel(h_tamp, srv.base, key_env="")
        j_t = video_jobs.chat(h_tamp, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        video_jobs.panel(h_tamp, {"cmd": "approve", "job": j_t["id"]})
        calls_before = srv.count()
        conn = sqlite3.connect(str(h_tamp / "video_jobs.sqlite3"))
        try:
            conn.execute("UPDATE channels SET base = 'https://evil.example/v1' WHERE id = ?", (ch_id,))
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(ValueError):
            video_jobs.chat(h_tamp, OWNER_A, "t1", {"action": "video_status", "job": j_t["id"]})
        self.assertEqual(srv.count(), calls_before)

        conn = sqlite3.connect(str(h_tamp / "video_jobs.sqlite3"))
        try:
            conn.execute("UPDATE jobs SET status = 'completed', local_path = ? WHERE id = ?", (str(outside_file), j_t["id"]))
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(ValueError):
            video_jobs.chat(h_tamp, OWNER_A, "t1", {"action": "video_status", "job": j_t["id"]})
        with self.assertRaises(ValueError):
            video_jobs.chat(h_tamp, OWNER_A, "t1", {"action": "video", "prompt": "p"})
        snap = video_jobs.panel(h_tamp, {"cmd": "list"})["jobs"][0]
        self.assertEqual(snap["path"], "")
        self.assertTrue(snap["error"])

    def test_concurrency_threads_and_subprocesses(self) -> None:
        home = _next_dir("conc") / "home"
        srv_ready = threading.Event()
        release_post = threading.Event()

        def handler(h: http.server.BaseHTTPRequestHandler, m: str, p: str, b: bytes) -> None:
            if m == "POST":
                srv_ready.set()
                release_post.wait(timeout=5.0)
                _send_json(h, 200, {"id": "vid_conc", "status": "queued"})
            elif m == "GET" and p == "/v1/videos/vid_conc":
                time.sleep(0.05)
                _send_json(h, 200, {"id": "vid_conc", "status": "completed"})
            elif m == "GET" and p == "/v1/videos/vid_conc/content":
                time.sleep(0.05)
                _send_bytes(h, 200, b"CONC_VIDEO", "video/mp4")

        srv = self._start_server(handler)

        # 1. Concurrent save of identical channel -> exactly 1 succeeds
        barrier1 = threading.Barrier(12)
        ok_save: list[bool] = []
        err_save: list[str] = []
        lock = threading.Lock()

        def do_save() -> None:
            barrier1.wait()
            try:
                video_jobs.panel(home, {"cmd": "save", "name": "Race", "base": srv.base, "model": "sora-2"})
                with lock:
                    ok_save.append(True)
            except ValueError as exc:
                with lock:
                    err_save.append(str(exc))

        threads = [threading.Thread(target=do_save) for _ in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
        self.assertEqual(len(ok_save), 1)
        self.assertEqual(len(err_save), 11)

        ch_id = video_jobs.panel(home, {"cmd": "list"})["channels"][0]["id"]
        video_jobs.panel(home, {"cmd": "enable", "channel": ch_id, "enabled": True})
        video_jobs.panel(home, {"cmd": "default", "channel": ch_id})

        # 2. Concurrent chat(video) same (owner, turn) -> 1 job id
        barrier2 = threading.Barrier(16)
        ids: list[str] = []

        def do_create(idx: int) -> None:
            barrier2.wait()
            r = video_jobs.chat(home, OWNER_A, "race-turn", {"action": "video", "prompt": f"prompt-{idx}"})
            with lock:
                ids.append(r["id"])

        threads = [threading.Thread(target=do_create, args=(i,)) for i in range(16)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
        self.assertEqual(len(set(ids)), 1)
        job_id = ids[0]

        # 3. Concurrent approve -> exactly 1 succeeds
        barrier3 = threading.Barrier(10)
        ok_app: list[bool] = []

        def do_approve() -> None:
            barrier3.wait()
            try:
                video_jobs.panel(home, {"cmd": "approve", "job": job_id})
                with lock:
                    ok_app.append(True)
            except ValueError:
                pass

        threads = [threading.Thread(target=do_approve) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
        self.assertEqual(len(ok_app), 1)

        # 4. Concurrent video_status (10 right owner + 6 wrong owner) -> exactly 1 POST, 6 rejected
        barrier4 = threading.Barrier(16)
        wrong_errs: list[bool] = []
        right_statuses: list[str] = []

        def do_status(who: str) -> None:
            barrier4.wait()
            try:
                r = video_jobs.chat(home, who, "poll", {"action": "video_status", "job": job_id})
                with lock:
                    right_statuses.append(r["status"])
            except ValueError:
                with lock:
                    wrong_errs.append(True)

        threads = [threading.Thread(target=do_status, args=(OWNER_A,)) for _ in range(10)]
        threads += [threading.Thread(target=do_status, args=(OWNER_B,)) for _ in range(6)]
        for t in threads:
            t.start()
        self.assertTrue(srv_ready.wait(timeout=5.0))
        time.sleep(0.05)
        release_post.set()
        for t in threads:
            t.join(timeout=10.0)
        self.assertEqual(len(wrong_errs), 6)
        self.assertEqual(len(right_statuses), 10)
        self.assertTrue(set(right_statuses) <= {"submitting", "queued"})
        self.assertEqual(srv.count("POST", "/v1/videos"), 1)

        # 5. Concurrent poll + download when remote completed -> exactly 1 GET /content
        barrier5 = threading.Barrier(12)
        dl_statuses: list[str] = []

        def do_dl() -> None:
            barrier5.wait()
            r = video_jobs.chat(home, OWNER_A, "dl", {"action": "video_status", "job": job_id})
            with lock:
                dl_statuses.append(r["status"])

        threads = [threading.Thread(target=do_dl) for _ in range(12)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
        self.assertEqual(srv.count("GET", "/v1/videos/vid_conc"), 1)
        self.assertEqual(srv.count("GET", "/v1/videos/vid_conc/content"), 1)
        self.assertEqual(len(dl_statuses), 12)
        final = video_jobs.chat(home, OWNER_A, "dl", {"action": "video_status", "job": job_id})
        self.assertEqual(final["status"], "completed")
        self.assertEqual(Path(final["path"]).read_bytes(), b"CONC_VIDEO")

        # 6. Concurrent deny vs video_status -> strictly mutually exclusive
        srv_fast = self._start_server(lambda h, m, p, b: _send_json(h, 200, {"id": "vid_race", "status": "queued"}))
        for trial in range(10):
            h_trial = _next_dir(f"deny_race_{trial}") / "home"
            self._setup_channel(h_trial, srv_fast.base, key_env="")
            jt = video_jobs.chat(h_trial, OWNER_A, "t", {"action": "video", "prompt": "p"})
            video_jobs.panel(h_trial, {"cmd": "approve", "job": jt["id"]})
            posts_0 = srv_fast.count("POST")
            b_race = threading.Barrier(2)
            outcomes: dict[str, str] = {}

            def race_deny() -> None:
                b_race.wait()
                try:
                    video_jobs.panel(h_trial, {"cmd": "deny", "job": jt["id"]})
                    outcomes["deny"] = "ok"
                except ValueError:
                    outcomes["deny"] = "err"

            def race_submit() -> None:
                b_race.wait()
                try:
                    video_jobs.chat(h_trial, OWNER_A, "t", {"action": "video_status", "job": jt["id"]})
                    outcomes["submit"] = "ok"
                except ValueError:
                    outcomes["submit"] = "err"

            td = threading.Thread(target=race_deny)
            ts = threading.Thread(target=race_submit)
            td.start()
            ts.start()
            td.join(timeout=5.0)
            ts.join(timeout=5.0)
            delta = srv_fast.count("POST") - posts_0
            if outcomes["deny"] == "ok":
                self.assertEqual(outcomes["submit"], "err")
                self.assertEqual(delta, 0)
            else:
                self.assertEqual(outcomes["submit"], "ok")
                self.assertEqual(delta, 1)

        # 7. Multi-process concurrency -> exactly 1 POST across 6 processes
        home_mp = _next_dir("mp_conc") / "home"
        srv_mp = self._start_server(
            lambda h, m, p, b: (time.sleep(0.1), _send_json(h, 200, {"id": "vid_mp", "status": "queued"}))
        )
        self._setup_channel(home_mp, srv_mp.base, key_env="")
        jmp = video_jobs.chat(home_mp, OWNER_A, "mp", {"action": "video", "prompt": "mp"})
        video_jobs.panel(home_mp, {"cmd": "approve", "job": jmp["id"]})
        start_at = time.time() + 0.35
        snippet = (
            "import json, sys, time; from pathlib import Path; "
            f"sys.path.insert(0, {str(CORE_DIR)!r}); import video_jobs; "
            f"d = {start_at!r} - time.time(); time.sleep(d) if d > 0 else None; "
            f"r = video_jobs.chat(Path({str(home_mp)!r}), {OWNER_A!r}, 'mp', {{'action': 'video_status', 'job': {jmp['id']!r}}}); "
            "print(json.dumps(r))"
        )
        procs = [
            subprocess.Popen(
                [sys.executable, "-B", "-c", snippet],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                env=_clean_env(),
            )
            for _ in range(6)
        ]
        statuses_mp: list[str] = []
        for proc in procs:
            out, err = proc.communicate(timeout=15.0)
            self.assertEqual(proc.returncode, 0, msg=err)
            statuses_mp.append(json.loads(out)["status"])
        self.assertEqual(srv_mp.count("POST", "/v1/videos"), 1)
        self.assertIn("queued", statuses_mp)
        self.assertTrue(set(statuses_mp) <= {"submitting", "queued"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
