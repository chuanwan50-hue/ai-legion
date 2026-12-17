"""Offline isolated tests for beaver_wire and beaver_live redacted finish diagnostics."""

from __future__ import annotations

import copy
import http.client
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

WORK_ROOT = Path(__file__).resolve().parent.parent
VERIFY_DIR = WORK_ROOT / "验证"
CORE_DIR = WORK_ROOT / "源码" / "core"

# Enforce strict isolation before touching project code.
for _var in ("HOME", "TMPDIR"):
    _val = os.environ.get(_var)
    if not _val:
        raise RuntimeError(f"{_var} must be set inside {VERIFY_DIR}")
    _resolved = Path(_val).resolve()
    try:
        _resolved.relative_to(VERIFY_DIR.resolve())
    except ValueError as exc:
        raise RuntimeError(f"{_var}={_resolved} is outside {VERIFY_DIR}") from exc

sys.path.insert(0, str(CORE_DIR))
import beaver_live  # noqa: E402
import beaver_register  # noqa: E402
import beaver_view  # noqa: E402
import beaver_wire  # noqa: E402
import legion as L  # noqa: E402

RUN_BASE = Path(os.environ["LEGION_HOME"]).resolve() / f"py_suite_{int(time.time())}_{os.getpid()}"
RUN_BASE.mkdir(parents=True, exist_ok=True)
_CASE_SEQ = 0

FAKE_SECRET_KEY = "sk-fake-secret-do-not-leak-987654"
FAKE_RAW_BODY_SECRET = "RAW-BODY-SECRET-DO-NOT-LEAK-654321"
FAKE_FINISH_SECRET = "vendor_secret_finish_321987"
FAKE_ERR_SECRET = "ERR-PAYLOAD-SECRET-112233"
FAKE_REFUSAL_SECRET = "REFUSAL-SECRET-445566"
FAKE_LOC_SECRET = "LOC-SECRET-778899"
FAKE_LINE1_SECRET = "LINE1-PRIVATE-SECRET-246810"
FAKE_LINE3_SECRET = "LINE3-PRIVATE-SECRET-135791"

LEAD_PROVIDER = "fakeprov"
LEAD_MODEL = "fake-lead-1"
HELPER_MODEL = "fake-helper-1"
HELPER_MODEL_2 = "fake-helper-2"
KEY_ENV_NAME = "BEAVER_KEY_FAKE_OFFLINE"


def next_case_dir(name: str) -> Path:
    global _CASE_SEQ
    _CASE_SEQ += 1
    safe = "".join(ch if ch.isalnum() or ch in ("_", "-") else "_" for ch in name)[:48]
    d = RUN_BASE / f"{_CASE_SEQ:03d}_{safe}"
    d.mkdir(parents=True, exist_ok=False)
    return d


def make_team(
    *,
    flags: list[bool] | None = None,
    helper_model: str = HELPER_MODEL,
    helper_effort_idx: int = 0,
) -> dict:
    # KINDS = ['codex', 'agy', 'claude', 'codebuddy']
    # Lead is claude (idx 2), primary helper is codex (idx 0).
    return {
        "kinds": ["codex", "agy", "claude", "codebuddy"],
        "r": [2, 0, -1],
        "enabled": [True, False, True, False],
        "roles": [
            [False, True, False],  # codex: work
            [False, False, False],
            [True, False, False],  # claude: lead
            [False, False, False],
        ],
        "catalog": [
            [helper_model, HELPER_MODEL_2],
            ["fake-agy-1"],
            [LEAD_MODEL],
            ["fake-cb-1"],
        ],
        "model": [
            [[0, helper_effort_idx]] * 4,
            [[0, 0]] * 4,
            [[0, 0]] * 4,
            [[0, 0]] * 4,
        ],
        "audits": [0, 0, 0, 0],
        "flags": list(flags) if flags is not None else [True, True, True, True, False, True],
        "order": [0],
        "review": -1,
        "old": 0,
        "term": 0,
        "previous": [],
        "until": 0,
    }


def make_chat_response(
    *,
    resp_id: str | None = "resp-fake-1",
    model: str | None = HELPER_MODEL,
    obj: str | None = "chat.completion",
    finish_reason: object = "stop",
    include_finish_reason: bool = True,
    content: object = "fake-ok-answer",
    role: object = "assistant",
    tool_calls: object = None,
    function_call: object = None,
    refusal: object = None,
    choices: object = None,
    error: object = None,
    delta: object = None,
    choice_index: object = 0,
    include_message: bool = True,
) -> bytes:
    if error is not None:
        return json.dumps({"error": error}, ensure_ascii=False).encode("utf-8")
    payload: dict = {}
    if resp_id is not None:
        payload["id"] = resp_id
    if obj is not None:
        payload["object"] = obj
    if model is not None:
        payload["model"] = model
    if choices is not None:
        payload["choices"] = choices
    else:
        choice: dict = {"index": choice_index}
        if include_finish_reason:
            choice["finish_reason"] = finish_reason
        if delta is not None:
            choice["delta"] = delta
        if include_message:
            msg: dict = {"role": role, "content": content}
            if tool_calls is not None:
                msg["tool_calls"] = tool_calls
            if function_call is not None:
                msg["function_call"] = function_call
            if refusal is not None:
                msg["refusal"] = refusal
            choice["message"] = msg
        payload["choices"] = [choice]
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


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
    headers: list[str] = [f"HTTP/1.1 {status}"]
    if content_type is not None:
        headers.append(f"Content-Type: {content_type}")
    if chunked:
        headers.append("Transfer-Encoding: chunked")
    elif not omit_length:
        cl = len(body) if content_length is None else content_length
        headers.append(f"Content-Length: {cl}")
    if extra_headers:
        for k, v in extra_headers:
            headers.append(f"{k}: {v}")
    headers.append("Connection: close")
    head = ("\r\n".join(headers) + "\r\n\r\n").encode("latin-1")
    if chunked:
        framed = f"{len(body):x}\r\n".encode("ascii") + body + b"\r\n0\r\n\r\n"
        return head + framed
    return head + body


class RawLocalServer:
    """Minimal raw-socket 127.0.0.1:0 server for exact framing/timeout tests."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self._stop = threading.Event()
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        self._threads: list[threading.Thread] = []
        self._accept_thread = threading.Thread(target=self._serve, daemon=True)
        self._accept_thread.start()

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
            t = threading.Thread(target=self._handle_conn, args=(conn,), daemon=True)
            t.start()
            self._threads.append(t)

    def _read_request(self, conn: socket.socket) -> dict:
        conn.settimeout(2.0)
        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            chunk = conn.recv(4096)
            if not chunk:
                break
            buf.extend(chunk)
        head_raw, _, rest = bytes(buf).partition(b"\r\n\r\n")
        lines = head_raw.decode("latin-1", errors="replace").split("\r\n")
        req_line = lines[0] if lines else ""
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
        parsed_json = None
        try:
            parsed_json = json.loads(bytes(body).decode("utf-8"))
        except Exception:
            pass
        return {
            "line": req_line,
            "headers": headers,
            "body_bytes": bytes(body),
            "json": parsed_json,
        }

    def _handle_conn(self, conn: socket.socket) -> None:
        try:
            req = self._read_request(conn)
            with self._lock:
                idx = len(self.requests)
                self.requests.append(req)
            self._handler(conn, req, idx)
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

    def __enter__(self) -> RawLocalServer:
        return self

    def __exit__(self, *_args) -> None:
        self.close()


def unused_local_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class SandboxEnv:
    def __init__(
        self,
        name: str,
        url: str,
        *,
        scope: str = "marked",
        calls: int = 5,
        limit: int = 1,
        remaining: int | None = None,
        allow_unknown: bool = True,
        flags: list[bool] | None = None,
        manual: bool = False,
        timeout: float | None = 2.0,
        key_env: str | None = KEY_ENV_NAME,
        helper_model: str = HELPER_MODEL,
        helper_effort: str = "default",
    ) -> None:
        self.root = next_case_dir(name)
        self.home = (self.root / "home").resolve()
        self.project = (self.root / "proj").resolve()
        self.oc_cfg = (self.root / "oc_cfg").resolve()
        self.home.mkdir()
        self.project.mkdir()
        self.oc_cfg.mkdir()

        team = make_team(flags=flags, helper_model=helper_model)
        with L.use_home(self.home), L.store() as d:
            d["panelActive"] = copy.deepcopy(team)
            d["panelBook"] = 2
            d["paused"] = False
            d["rev"] = 1

        conn: dict = {
            "url": url,
            "source": "fake-src-1",
            "family": "gpt",
            "models": {helper_model: [helper_effort]},
            "remaining": remaining,
            "allow_unknown": allow_unknown,
            "limit": limit,
        }
        if key_env is not None:
            conn["key_env"] = key_env
        if timeout is not None:
            conn["timeout"] = timeout

        spec = {
            "projects": {str(self.project): {"scope": scope, "handoff": False}},
            "expires": time.time() + 3600,
            "calls": calls,
            "permission": "allow",
            "lead": {
                "kind": "claude",
                "provider": LEAD_PROVIDER,
                "model": LEAD_MODEL,
                "family": "claude",
            },
            "connections": {"codex": conn},
            "flags": list(flags) if flags is not None else [True, True, True, True, False, True],
            "manual": manual,
            "old": "none",
            "allow_rules": True,
        }
        self.grant = beaver_register.register(self.home, self.oc_cfg, spec)
        self.plugin_path = self.oc_cfg / "plugins" / "beaver-workshop.js"
        self.db_path = self.home / "legion.sqlite3"
        self.sid = "sid-fake-1"
        self.instance = "inst-fake-1"
        self.rev = 1
        self._cid_seq = 0

    def payload(
        self,
        args: dict,
        *,
        text: str | None = None,
        turn: str = "turn-1",
        sid: str | None = None,
        grant: str | None = None,
        rev: int | None = None,
        model: str | None = None,
        cid: str | None = None,
        guide: bool = False,
    ) -> dict:
        self._cid_seq += 1
        if text is None:
            text = (
                f"第1行背景 {FAKE_LINE1_SECRET}\n"
                "可发：请用一句话概括河狸筑坝的步骤\n"
                f"第3行保密备注 {FAKE_LINE3_SECRET}"
            )
        if guide:
            return {
                "guide": True,
                "model": model or f"{LEAD_PROVIDER}/{LEAD_MODEL}",
                "text": text,
                "project": str(self.project),
                "instance": self.instance,
                "grant": grant or self.grant,
            }
        return {
            "sid": sid or self.sid,
            "rev": self.rev if rev is None else rev,
            "turn": turn,
            "cid": cid or f"call-{self._cid_seq}",
            "model": model or f"{LEAD_PROVIDER}/{LEAD_MODEL}",
            "text": text,
            "args": args,
            "project": str(self.project),
            "instance": self.instance,
            "grant": grant or self.grant,
        }

    def run_cli(
        self,
        payload: dict,
        *,
        extra_env: dict[str, str | None] | None = None,
    ) -> tuple[int, str, object]:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": os.environ["HOME"],
            "TMPDIR": os.environ["TMPDIR"],
            "XDG_CONFIG_HOME": os.environ.get("XDG_CONFIG_HOME", os.environ["HOME"]),
            "XDG_DATA_HOME": os.environ.get("XDG_DATA_HOME", os.environ["LEGION_HOME"]),
            "XDG_CACHE_HOME": os.environ.get("XDG_CACHE_HOME", os.environ["TMPDIR"]),
            "LEGION_HOME": str(self.home),
            KEY_ENV_NAME: FAKE_SECRET_KEY,
        }
        if extra_env:
            for k, v in extra_env.items():
                if v is None:
                    env.pop(k, None)
                else:
                    env[k] = v
        proc = subprocess.run(
            [sys.executable, "-IB", str(CORE_DIR / "beaver_live.py"), str(self.home)],
            input=json.dumps(payload, ensure_ascii=False),
            text=True,
            capture_output=True,
            cwd=str(self.home),
            env=env,
            timeout=30,
        )
        parsed = json.loads(proc.stdout) if proc.stdout.strip() else None
        return proc.returncode, proc.stdout, parsed

    def run_inproc(self, payload: dict):
        with mock.patch.dict(os.environ, {KEY_ENV_NAME: FAKE_SECRET_KEY}, clear=False):
            return beaver_live.run(self.home, payload)

    def read_db_job(self, jid: str) -> dict | None:
        conn = sqlite3.connect(self.db_path)
        try:
            row = conn.execute("SELECT body FROM beaver WHERE id=?", (jid,)).fetchone()
            return json.loads(row[0]) if row else None
        finally:
            conn.close()

    def all_db_jobs(self) -> list[dict]:
        conn = sqlite3.connect(self.db_path)
        try:
            exists = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='beaver'"
            ).fetchone()
            if not exists:
                return []
            return [json.loads(r[0]) for r in conn.execute("SELECT body FROM beaver").fetchall()]
        finally:
            conn.close()

    def read_state(self) -> dict:
        conn = sqlite3.connect(self.db_path)
        try:
            return json.loads(conn.execute("SELECT body FROM team WHERE id=1").fetchone()[0])
        finally:
            conn.close()

    def mutate_state(self, fn) -> None:
        with L.use_home(self.home), L.store() as d:
            fn(d)

    def db_bytes(self) -> bytes:
        return self.db_path.read_bytes()


def assert_no_secrets(tc: unittest.TestCase, blob: str | bytes, extras: tuple[str, ...] = ()) -> None:
    text = blob.decode("utf-8", errors="replace") if isinstance(blob, bytes) else blob
    for secret in (
        FAKE_SECRET_KEY,
        FAKE_RAW_BODY_SECRET,
        FAKE_FINISH_SECRET,
        FAKE_ERR_SECRET,
        FAKE_REFUSAL_SECRET,
        FAKE_LOC_SECRET,
        KEY_ENV_NAME if False else "",  # checked explicitly in credential leak tests
        *extras,
    ):
        if secret:
            tc.assertNotIn(secret, text)


def assert_diag_schema(tc: unittest.TestCase, diag: object) -> None:
    tc.assertIsInstance(diag, dict)
    assert isinstance(diag, dict)
    tc.assertTrue({"category", "code", "stage"} <= set(diag) <= {"category", "code", "stage", "finish_reason", "http_status"})
    tc.assertIn(diag["code"], beaver_live._CODE_CATEGORY)
    tc.assertEqual(diag["category"], beaver_live._CODE_CATEGORY[diag["code"]])
    tc.assertIn(diag["stage"], beaver_live._DIAG_STAGES)
    if "finish_reason" in diag:
        tc.assertIn(diag["finish_reason"], beaver_wire.FINISH_LABELS)
    if "http_status" in diag:
        tc.assertIs(type(diag["http_status"]), int)
        tc.assertTrue(100 <= diag["http_status"] <= 599)


class TestBeaverDiagnostics(unittest.TestCase):
    def test_00_code_table_parity(self) -> None:
        self.assertEqual(beaver_wire.WIRE_CODES - set(beaver_live._CODE_CATEGORY), frozenset())
        self.assertEqual(
            set(beaver_live._CODE_CATEGORY) - beaver_wire.WIRE_CODES,
            {"complete", "unauthorized", "rev_changed", "sibling_unknown", "unexpected_error"},
        )
        self.assertNotIn("stop", beaver_wire._KNOWN_FINISH_REASONS)
        self.assertIn("stop", beaver_wire.FINISH_LABELS)
        self.assertTrue(issubclass(beaver_wire.WireError, ValueError))

    def test_01_normal_marked_row2_cli_accept_and_view(self) -> None:
        def handler(conn, _req, _idx):
            body = make_chat_response(content="河狸先砍木头再堆坝。")
            conn.sendall(http_frame(body))

        with RawLocalServer(handler) as srv:
            sb = SandboxEnv("normal_row2", srv.url, scope="marked", calls=3, remaining=2)
            # Guide exposes only line 2 as eligible.
            rc, _raw, g_out = sb.run_cli(sb.payload({}, guide=True))
            self.assertEqual(rc, 0)
            self.assertIn("[2]", g_out["guide"])

            # Work selects row 2.
            rc, raw, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            self.assertEqual(rc, 0)
            self.assertEqual(len(srv.requests), 1)
            req = srv.requests[0]
            self.assertEqual(req["headers"].get("authorization"), f"Bearer {FAKE_SECRET_KEY}")
            sent_text = req["json"]["messages"][0]["content"]
            self.assertIn("可发：请用一句话概括河狸筑坝的步骤", sent_text)
            self.assertNotIn(FAKE_LINE1_SECRET, sent_text)
            self.assertNotIn(FAKE_LINE3_SECRET, sent_text)
            self.assertFalse(req["json"]["stream"])

            self.assertIsInstance(out, list)
            self.assertEqual(len(out), 1)
            item = out[0]
            self.assertEqual(item["status"], "received")
            self.assertEqual(item["answer"], "河狸先砍木头再堆坝。")
            expected_diag = {"category": "ok", "code": "complete", "stage": "parse", "finish_reason": "stop"}
            self.assertEqual(item["diag"], expected_diag)
            assert_no_secrets(self, raw)

            row = sb.read_db_job(item["id"])
            self.assertIsNotNone(row)
            self.assertEqual(row["status"], "received")
            self.assertEqual(row["diag"], expected_diag)
            self.assertNotIn("url", row)
            self.assertNotIn("key_env", row)

            # Read by id and without id.
            for r_args in ({"action": "read", "job": item["id"]}, {"action": "read"}):
                rc, _raw, r_out = sb.run_cli(sb.payload(r_args))
                self.assertEqual(rc, 0)
                self.assertEqual(r_out["id"], item["id"])
                self.assertEqual(r_out["diag"], expected_diag)
                self.assertEqual(r_out["answer"], "河狸先砍木头再堆坝。")

            # Accept transitions to accepted while preserving diag.
            rc, _raw, a_out = sb.run_cli(
                sb.payload(
                    {
                        "action": "accept",
                        "job": item["id"],
                        "digest": item["digest"],
                        "basis": "已核对原答，结论与第2行一致。",
                    }
                )
            )
            self.assertEqual(rc, 0)
            self.assertEqual(a_out["status"], "accepted")
            self.assertEqual(a_out["diag"], expected_diag)

            # beaver_view stays compatible when diag is present (Python 3.10+ for zip strict).
            if sys.version_info >= (3, 10):
                projected = beaver_view.project(sb.home)
                self.assertEqual(len(projected), 1)
                self.assertEqual(projected[0]["kind"], "done")
                self.assertEqual(projected[0]["served"], HELPER_MODEL)
                self.assertNotIn("河狸先砍木头", json.dumps(projected, ensure_ascii=False))

    def test_02_normal_chunked_and_manual_accept(self) -> None:
        def handler(conn, _req, _idx):
            body = make_chat_response(content="分块完整回复")
            conn.sendall(http_frame(body, chunked=True))

        with RawLocalServer(handler) as srv:
            sb = SandboxEnv("normal_chunked", srv.url, manual=True)
            rc, _raw, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            self.assertEqual(rc, 0)
            item = out[0]
            self.assertEqual(item["status"], "received")
            self.assertEqual(item["diag"]["finish_reason"], "stop")
            rc, _raw, a_out = sb.run_cli(
                sb.payload(
                    {
                        "action": "accept",
                        "job": item["id"],
                        "digest": item["digest"],
                        "basis": "人工确认模式下核对完毕。",
                    }
                )
            )
            self.assertEqual(rc, 0)
            self.assertEqual(a_out["status"], "manual")
            self.assertEqual(a_out["diag"]["finish_reason"], "stop")

    def test_03_truncation_finish_reason_and_framing(self) -> None:
        cases = [
            (
                "fr_length",
                lambda c, _r, _i: c.sendall(
                    http_frame(make_chat_response(finish_reason="length", content=FAKE_RAW_BODY_SECRET))
                ),
                {"category": "incomplete", "code": "incomplete_finish", "stage": "parse", "finish_reason": "length"},
            ),
            (
                "fr_max_tokens",
                lambda c, _r, _i: c.sendall(
                    http_frame(make_chat_response(finish_reason="max_tokens", content=FAKE_RAW_BODY_SECRET))
                ),
                {"category": "incomplete", "code": "incomplete_finish", "stage": "parse", "finish_reason": "max_tokens"},
            ),
            (
                "cl_truncated",
                lambda c, _r, _i: c.sendall(
                    http_frame(make_chat_response(content=FAKE_RAW_BODY_SECRET), content_length=500)
                ),
                {"category": "incomplete", "code": "response_truncated", "stage": "body"},
            ),
            (
                "chunked_no_terminator",
                lambda c, _r, _i: (
                    lambda b: c.sendall(
                        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
                        + f"{len(b):x}\r\n".encode()
                        + b
                        + b"\r\n"
                    )
                )(make_chat_response(content=FAKE_RAW_BODY_SECRET)),
                {"category": "incomplete", "code": "response_truncated", "stage": "body"},
            ),
            (
                "chunked_mid_eof",
                lambda c, _r, _i: (
                    lambda b: c.sendall(
                        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
                        + f"{len(b):x}\r\n".encode()
                        + b[:18]
                    )
                )(make_chat_response(content=FAKE_RAW_BODY_SECRET)),
                {"category": "incomplete", "code": "response_truncated", "stage": "body"},
            ),
            (
                "close_delimited_half_json",
                lambda c, _r, _i: c.sendall(
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nConnection: close\r\n\r\n{\"id\":\"r1\",\"model\":\""
                    + FAKE_RAW_BODY_SECRET.encode()
                ),
                {"category": "invalid_response", "code": "invalid_json", "stage": "parse"},
            ),
        ]
        for label, handler, expected_diag in cases:
            with self.subTest(label=label), RawLocalServer(handler) as srv:
                sb = SandboxEnv(f"trunc_{label}", srv.url, calls=5, limit=1)
                rc, raw, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
                self.assertEqual(rc, 0)
                item = out[0]
                self.assertEqual(item["status"], "unknown")
                self.assertNotIn("answer", item)
                self.assertNotIn("digest", item)
                self.assertEqual(item["diag"], expected_diag)
                assert_no_secrets(self, raw)

                row = sb.read_db_job(item["id"])
                self.assertEqual(row["status"], "unknown")
                self.assertNotIn("reply", row)
                self.assertEqual(row["diag"], expected_diag)
                assert_no_secrets(self, sb.db_bytes())

                # Read surfaces the same diag.
                rc, raw_r, r_out = sb.run_cli(sb.payload({"action": "read", "job": item["id"]}))
                self.assertEqual(rc, 0)
                self.assertEqual(r_out["diag"], expected_diag)
                assert_no_secrets(self, raw_r)

                # Unknown blocks new turn on same source (limit=1) and blocks accept/repair.
                rc, _r2, out2 = sb.run_cli(
                    sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}, turn="turn-2")
                )
                self.assertEqual(rc, 0)
                self.assertIn("stop", out2)
                for bad_args in (
                    {"action": "accept", "job": item["id"], "digest": "x", "basis": "尝试验收未决单"},
                    {"action": "repair", "job": item["id"], "digest": "x", "issue": "遗漏"},
                ):
                    rc, _rb, ob = sb.run_cli(sb.payload(bad_args))
                    self.assertEqual(rc, 0)
                    self.assertIn("stop", ob)
                self.assertEqual(len(srv.requests), 1)

    def test_04_sibling_held_after_unknown(self) -> None:
        def handler(conn, _req, _idx):
            conn.sendall(http_frame(make_chat_response(finish_reason="length", content=FAKE_RAW_BODY_SECRET)))

        with RawLocalServer(handler) as srv:
            sb = SandboxEnv("sibling_held", srv.url, calls=5, limit=1)
            text = "可发：第一件事\n可发：第二件事"
            rc, _raw, out = sb.run_cli(
                sb.payload(
                    {"action": "work", "parts": [{"slot": 0, "lines": [1]}, {"slot": 0, "lines": [2]}]},
                    text=text,
                )
            )
            self.assertEqual(rc, 0)
            self.assertEqual(len(out), 2)
            self.assertEqual(len(srv.requests), 1)
            statuses = {o["status"]: o["diag"] for o in out}
            self.assertIn("unknown", statuses)
            self.assertIn("held", statuses)
            self.assertEqual(statuses["unknown"]["finish_reason"], "length")
            self.assertEqual(
                statuses["held"],
                {"category": "held", "code": "sibling_unknown", "stage": "dispatch"},
            )

    def test_05_finish_reason_known_missing_empty_unknown(self) -> None:
        cases: list[tuple[str, dict, str]] = [
            ("none", {"finish_reason": None}, "missing"),
            ("absent", {"include_finish_reason": False}, "missing"),
            ("empty_str", {"finish_reason": ""}, "empty"),
            ("blank_str", {"finish_reason": "   \t "}, "empty"),
            ("unknown_secret", {"finish_reason": FAKE_FINISH_SECRET}, "other"),
            ("uppercase_STOP", {"finish_reason": "STOP"}, "other"),
            ("trailing_space_stop", {"finish_reason": "stop "}, "other"),
            ("int_val", {"finish_reason": 123}, "other"),
            ("bool_val", {"finish_reason": True}, "other"),
            ("list_val", {"finish_reason": ["stop"]}, "other"),
        ]
        for known in sorted(beaver_wire._KNOWN_FINISH_REASONS):
            cases.append((f"known_{known}", {"finish_reason": known}, known))

        for label, kwargs, expected_fr in cases:
            with self.subTest(label=label):
                body = make_chat_response(content=FAKE_RAW_BODY_SECRET, **kwargs)
                with RawLocalServer(lambda c, _r, _i, b=body: c.sendall(http_frame(b))) as srv:
                    sb = SandboxEnv(f"fr_{label}", srv.url)
                    rc, raw, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
                    self.assertEqual(rc, 0)
                    item = out[0]
                    self.assertEqual(item["status"], "unknown")
                    self.assertEqual(
                        item["diag"],
                        {
                            "category": "incomplete",
                            "code": "incomplete_finish",
                            "stage": "parse",
                            "finish_reason": expected_fr,
                        },
                    )
                    assert_no_secrets(self, raw)
                    assert_no_secrets(self, sb.db_bytes())

    def test_06_stop_but_incomplete_or_invalid_structure(self) -> None:
        cases = [
            ("empty_content", make_chat_response(content=""), "incomplete", "empty_content", "stop"),
            ("blank_content", make_chat_response(content=" \n\t "), "incomplete", "empty_content", "stop"),
            ("none_content", make_chat_response(content=None), "incomplete", "empty_content", "stop"),
            ("list_content", make_chat_response(content=[{"type": "text", "text": "x"}]), "incomplete", "invalid_content", "stop"),
            ("missing_message", make_chat_response(include_message=False), "incomplete", "missing_message", "stop"),
            ("wrong_role", make_chat_response(role="user"), "incomplete", "unexpected_role", "stop"),
            ("tool_calls", make_chat_response(tool_calls=[{"id": "t1"}]), "incomplete", "unexpected_tool_call", "stop"),
            ("function_call", make_chat_response(function_call={"name": "f"}), "incomplete", "unexpected_tool_call", "stop"),
            ("refusal", make_chat_response(refusal=FAKE_REFUSAL_SECRET), "incomplete", "refusal", "stop"),
            ("missing_id", make_chat_response(resp_id=None), "invalid_response", "missing_id", None),
            ("missing_model", make_chat_response(model=None), "invalid_response", "missing_model", None),
            ("model_mismatch", make_chat_response(model="other-secret-model"), "invalid_response", "model_mismatch", None),
            ("empty_choices", make_chat_response(choices=[]), "invalid_response", "invalid_choices", None),
            ("two_choices", make_chat_response(choices=[{}, {}]), "invalid_response", "invalid_choices", None),
            ("choice_not_obj", make_chat_response(choices=["x"]), "invalid_response", "invalid_choice", None),
            ("choice_index_1", make_chat_response(choice_index=1), "invalid_response", "unexpected_choice_index", None),
            ("streaming_delta", make_chat_response(delta={"content": "hi"}), "invalid_response", "unexpected_delta", None),
            ("bad_object", make_chat_response(obj="chat.completion.chunk"), "invalid_response", "unexpected_object", None),
            ("json_list", b"[1,2,3]", "invalid_response", "invalid_response", None),
            ("json_nan", b'{"id":"1","x":NaN}', "invalid_response", "invalid_json", None),
            ("invalid_utf8", b"\xff\xfe\xfd", "invalid_response", "invalid_utf8", None),
        ]
        for label, body, exp_cat, exp_code, exp_fr in cases:
            with self.subTest(label=label):
                with RawLocalServer(lambda c, _r, _i, b=body: c.sendall(http_frame(b))) as srv:
                    sb = SandboxEnv(f"struct_{label}", srv.url)
                    rc, raw, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
                    self.assertEqual(rc, 0)
                    item = out[0]
                    self.assertEqual(item["status"], "unknown")
                    expected = {"category": exp_cat, "code": exp_code, "stage": "parse"}
                    if exp_fr is not None:
                        expected["finish_reason"] = exp_fr
                    self.assertEqual(item["diag"], expected)
                    assert_no_secrets(self, raw, extras=("other-secret-model",))
                    assert_no_secrets(self, sb.db_bytes(), extras=("other-secret-model",))

    def test_07_errors_credentials_exceptions_and_tampered_diag(self) -> None:
        http_cases = [
            (
                "http_500",
                lambda c, _r, _i: c.sendall(http_frame(FAKE_ERR_SECRET.encode(), status="500 Internal Server Error")),
                {"category": "error", "code": "http_error", "stage": "response", "http_status": 500},
            ),
            (
                "http_429",
                lambda c, _r, _i: c.sendall(http_frame(FAKE_ERR_SECRET.encode(), status="429 Too Many Requests")),
                {"category": "error", "code": "http_error", "stage": "response", "http_status": 429},
            ),
            (
                "http_401",
                lambda c, _r, _i: c.sendall(http_frame(FAKE_ERR_SECRET.encode(), status="401 Unauthorized")),
                {"category": "error", "code": "http_error", "stage": "response", "http_status": 401},
            ),
            (
                "redirect_302",
                lambda c, _r, _i: c.sendall(
                    http_frame(
                        b"moved",
                        status="302 Found",
                        extra_headers=[("Location", f"https://example.invalid/{FAKE_LOC_SECRET}")],
                    )
                ),
                {"category": "error", "code": "redirect", "stage": "response", "http_status": 302},
            ),
            (
                "upstream_error_200",
                lambda c, _r, _i: c.sendall(http_frame(make_chat_response(error={"message": FAKE_ERR_SECRET}))),
                {"category": "error", "code": "upstream_error", "stage": "parse"},
            ),
            (
                "sse_content_type",
                lambda c, _r, _i: c.sendall(http_frame(b"data: {}\n\n", content_type="text/event-stream")),
                {"category": "invalid_response", "code": "unexpected_content_type", "stage": "response"},
            ),
            (
                "gzip_encoding",
                lambda c, _r, _i: c.sendall(
                    http_frame(make_chat_response(), extra_headers=[("Content-Encoding", "gzip")])
                ),
                {"category": "invalid_response", "code": "unsupported_encoding", "stage": "response"},
            ),
            (
                "conflicting_framing",
                lambda c, _r, _i: c.sendall(
                    b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 2\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n"
                ),
                {"category": "invalid_response", "code": "invalid_headers", "stage": "response"},
            ),
            (
                "empty_cl_0",
                lambda c, _r, _i: c.sendall(http_frame(b"")),
                {"category": "incomplete", "code": "empty_response", "stage": "response"},
            ),
            (
                "malformed_status",
                lambda c, _r, _i: c.sendall(b"NOT-HTTP " + FAKE_ERR_SECRET.encode() + b"\r\n\r\n"),
                {"category": "invalid_response", "code": "malformed_http", "stage": "response"},
            ),
            (
                "remote_closed",
                lambda c, _r, _i: None,
                {"category": "network", "code": "connection_closed", "stage": "response"},
            ),
        ]
        for label, handler, expected in http_cases:
            with self.subTest(label=label), RawLocalServer(handler) as srv:
                sb = SandboxEnv(f"err_{label}", srv.url)
                rc, raw, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
                self.assertEqual(rc, 0)
                item = out[0]
                self.assertEqual(item["status"], "unknown")
                self.assertEqual(item["diag"], expected)
                assert_diag_schema(self, item["diag"])
                assert_no_secrets(self, raw)
                assert_no_secrets(self, sb.db_bytes())

        # Connection refused on unused port.
        dead_port = unused_local_port()
        sb_ref = SandboxEnv("err_conn_refused", f"http://127.0.0.1:{dead_port}/v1/chat/completions")
        rc, raw, out = sb_ref.run_cli(sb_ref.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
        self.assertEqual(rc, 0)
        self.assertEqual(
            out[0]["diag"],
            {"category": "network", "code": "connection_refused", "stage": "connect"},
        )
        assert_no_secrets(self, raw)

        # Missing & invalid credential env var must not leak env name or value.
        with RawLocalServer(lambda c, _r, _i: c.sendall(http_frame(make_chat_response()))) as srv:
            sb_mc = SandboxEnv("err_missing_cred", srv.url)
            rc, raw, out = sb_mc.run_cli(
                sb_mc.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}),
                extra_env={KEY_ENV_NAME: None},
            )
            self.assertEqual(rc, 0)
            self.assertIn("未发出、未扣次", out["stop"])
            self.assertNotIn(KEY_ENV_NAME, raw)
            self.assertEqual(len(srv.requests), 0)

            sb_ic = SandboxEnv("err_invalid_cred", srv.url)
            bad_tok = "sk-bad\r\nX-Injected: 1"
            rc, raw, out = sb_ic.run_cli(
                sb_ic.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}),
                extra_env={KEY_ENV_NAME: bad_tok},
            )
            self.assertEqual(rc, 0)
            self.assertIn("未发出、未扣次", out["stop"])
            self.assertNotIn("sk-bad", raw)
            self.assertNotIn(KEY_ENV_NAME, raw)
            self.assertEqual(len(srv.requests), 0)

        # Arbitrary exceptions and malformed return from send() never leak.
        for label, side_effect, exp in (
            ("runtime_err", RuntimeError(f"boom {FAKE_SECRET_KEY}"), {"category": "unknown", "code": "unexpected_error", "stage": "unknown"}),
            ("plain_value_err", ValueError(f"raw {FAKE_RAW_BODY_SECRET}"), {"category": "unknown", "code": "unexpected_error", "stage": "unknown"}),
            ("bare_timeout", TimeoutError(f"to {FAKE_SECRET_KEY}"), {"category": "timeout", "code": "timeout", "stage": "unknown"}),
            ("bad_dict_return", lambda *_a, **_k: {"id": "1"}, {"category": "invalid_response", "code": "invalid_response", "stage": "parse"}),
        ):
            with self.subTest(label=label):
                sb = SandboxEnv(f"arb_{label}", f"http://127.0.0.1:{dead_port}/v1/chat/completions")
                with mock.patch.object(beaver_live, "send", side_effect=side_effect):
                    out = sb.run_inproc(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
                self.assertEqual(out[0]["status"], "unknown")
                self.assertEqual(out[0]["diag"], exp)
                assert_no_secrets(self, json.dumps(out, ensure_ascii=False))
                assert_no_secrets(self, sb.db_bytes())

        # Unexpected ValueError raised inside http.client during send() is redacted.
        with RawLocalServer(lambda c, _r, _i: c.sendall(http_frame(make_chat_response()))) as srv:
            route = {"url": srv.url, "model": HELPER_MODEL, "effort": "default", "timeout": 2.0}
            with mock.patch.object(
                http.client.HTTPConnection,
                "getresponse",
                side_effect=ValueError(f"stdlib-leak-{FAKE_SECRET_KEY}"),
            ):
                with self.assertRaises(beaver_wire.WireError) as ctx:
                    beaver_wire.send(route, "hello", "job-1")
            self.assertNotIn(FAKE_SECRET_KEY, str(ctx.exception))
            self.assertEqual(ctx.exception.diagnostic(), {"code": "malformed_http", "stage": "response"})

        # Tampered diag in DB is sanitized on read; legacy row without diag stays without diag.
        sb_t = SandboxEnv("tampered_diag", f"http://127.0.0.1:{dead_port}/v1/chat/completions")
        with mock.patch.object(beaver_live, "send", side_effect=RuntimeError("x")):
            out = sb_t.run_inproc(sb_t.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
        jid = out[0]["id"]
        with L.use_home(sb_t.home), L.store(with_db=True) as (_d, db):
            j = beaver_live.load(db, jid)
            j["diag"] = {
                "category": "forged",
                "code": "incomplete_finish",
                "stage": "forged_stage",
                "finish_reason": FAKE_FINISH_SECRET,
                "http_status": 9999,
                "extra": FAKE_SECRET_KEY,
            }
            beaver_live.put(db, j)
        rc, raw, r_out = sb_t.run_cli(sb_t.payload({"action": "read", "job": jid}))
        self.assertEqual(rc, 0)
        self.assertEqual(
            r_out["diag"],
            {"category": "incomplete", "code": "incomplete_finish", "stage": "unknown", "finish_reason": "other"},
        )
        assert_no_secrets(self, raw)

        # Legacy row without diag key.
        with L.use_home(sb_t.home), L.store(with_db=True) as (_d, db):
            j = beaver_live.load(db, jid)
            j.pop("diag", None)
            beaver_live.put(db, j)
        rc, _raw, r_old = sb_t.run_cli(sb_t.payload({"action": "read", "job": jid}))
        self.assertEqual(rc, 0)
        self.assertNotIn("diag", r_old)

    def test_08_bounds_and_wire_limits(self) -> None:
        with RawLocalServer(lambda c, _r, _i: c.sendall(http_frame(make_chat_response()))) as srv:
            sb = SandboxEnv("bounds_live", srv.url, scope="marked", calls=20, limit=8)
            base_text = "未标记第一行\n可发：正常第二行\n可发：正常第三行\n可发：含保密第四行"
            bad_cases = [
                ("line_0", {"action": "work", "parts": [{"slot": 0, "lines": [0]}]}, base_text),
                ("line_neg", {"action": "work", "parts": [{"slot": 0, "lines": [-1]}]}, base_text),
                ("line_over", {"action": "work", "parts": [{"slot": 0, "lines": [5]}]}, base_text),
                ("line_unsorted", {"action": "work", "parts": [{"slot": 0, "lines": [3, 2]}]}, base_text),
                ("line_dup", {"action": "work", "parts": [{"slot": 0, "lines": [2, 2]}]}, base_text),
                ("line_bool", {"action": "work", "parts": [{"slot": 0, "lines": [True]}]}, base_text),
                (
                    "cross_part_dup",
                    {"action": "work", "parts": [{"slot": 0, "lines": [2]}, {"slot": 0, "lines": [2]}]},
                    base_text,
                ),
                ("unmarked_line1", {"action": "work", "parts": [{"slot": 0, "lines": [1]}]}, base_text),
                ("deny_word_line4", {"action": "work", "parts": [{"slot": 0, "lines": [4]}]}, base_text),
                ("slot_neg", {"action": "work", "parts": [{"slot": -1, "lines": [2]}]}, base_text),
                ("slot_4", {"action": "work", "parts": [{"slot": 4, "lines": [2]}]}, base_text),
                ("slot_bool", {"action": "work", "parts": [{"slot": True, "lines": [2]}]}, base_text),
                ("parts_empty", {"action": "work", "parts": []}, base_text),
                (
                    "parts_9",
                    {"action": "work", "parts": [{"slot": 0, "lines": [i]} for i in range(1, 10)]},
                    "\n".join(f"可发：第{i}行" for i in range(1, 12)),
                ),
                ("text_over_64k", {"action": "work", "parts": [{"slot": 0, "lines": [1]}]}, "可发：" + "a" * 64001),
            ]
            for idx, (label, args, txt) in enumerate(bad_cases):
                with self.subTest(label=label):
                    rc, _raw, out = sb.run_cli(sb.payload(args, text=txt, turn=f"bt-{idx}"))
                    self.assertEqual(rc, 0)
                    self.assertIn("stop", out)
            self.assertEqual(len(srv.requests), 0)
            self.assertEqual(sb.read_state()["beaverGrant"]["used"], 0)
            self.assertEqual(sb.all_db_jobs(), [])

        # Wire-level input bounds.
        for label, route_patch, text, exp_code in (
            ("req_too_large", {}, "a" * (beaver_wire.MAX_REQUEST_BYTES + 1), "request_too_large"),
            ("timeout_0", {"timeout": 0}, "hi", "invalid_request"),
            ("timeout_neg", {"timeout": -1}, "hi", "invalid_request"),
            ("timeout_over", {"timeout": beaver_wire.MAX_TIMEOUT + 1}, "hi", "invalid_request"),
            ("timeout_nan", {"timeout": float("nan")}, "hi", "invalid_request"),
            ("timeout_inf", {"timeout": float("inf")}, "hi", "invalid_request"),
            ("timeout_bool", {"timeout": True}, "hi", "invalid_request"),
            ("timeout_huge_int", {"timeout": 10**400}, "hi", "invalid_request"),
            ("http_non_loopback", {"url": "http://example.invalid:80/v1/chat/completions"}, "hi", "invalid_request"),
            ("url_query", {"url": "http://127.0.0.1:9999/v1/chat?k=1"}, "hi", "invalid_request"),
            ("url_frag", {"url": "http://127.0.0.1:9999/v1/chat#f"}, "hi", "invalid_request"),
            ("url_userinfo", {"url": "http://u:p@127.0.0.1:9999/v1/chat"}, "hi", "invalid_request"),
            ("url_port_0", {"url": "http://127.0.0.1:0/v1/chat"}, "hi", "invalid_request"),
            ("url_port_65536", {"url": "http://127.0.0.1:65536/v1/chat"}, "hi", "invalid_request"),
            ("url_root_path", {"url": "http://127.0.0.1:9999/"}, "hi", "invalid_request"),
        ):
            with self.subTest(label=label):
                route = {"url": "http://127.0.0.1:9999/v1/chat/completions", "model": HELPER_MODEL, "effort": "default"}
                route.update(route_patch)
                with self.assertRaises(beaver_wire.WireError) as ctx:
                    beaver_wire.send(route, text, "j-bound")
                self.assertEqual(ctx.exception.code, exp_code)
                self.assertEqual(ctx.exception.stage, "request")

        # Wire response size bounds: Content-Length > MAX, huge digits CL, chunked > MAX.
        with RawLocalServer(
            lambda c, _r, _i: c.sendall(
                f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {beaver_wire.MAX_RESPONSE_BYTES + 1}\r\n\r\n".encode()
            )
        ) as srv:
            sb = SandboxEnv("resp_cl_over", srv.url)
            _, _, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            self.assertEqual(out[0]["diag"], {"category": "limit", "code": "response_too_large", "stage": "response"})

        with RawLocalServer(
            lambda c, _r, _i: c.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: " + b"9" * 50 + b"\r\n\r\n"
            )
        ) as srv:
            sb = SandboxEnv("resp_cl_huge_digits", srv.url)
            _, _, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            self.assertEqual(out[0]["diag"], {"category": "limit", "code": "response_too_large", "stage": "response"})

        def chunked_over(conn, _req, _idx):
            conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n")
            block = b"x" * 65536
            hdr = f"{len(block):x}\r\n".encode()
            for _ in range(40):  # 2.5 MiB
                try:
                    conn.sendall(hdr + block + b"\r\n")
                except OSError:
                    break
            try:
                conn.sendall(b"0\r\n\r\n")
            except OSError:
                pass

        with RawLocalServer(chunked_over) as srv:
            sb = SandboxEnv("resp_chunked_over", srv.url)
            _, _, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            self.assertEqual(out[0]["diag"], {"category": "limit", "code": "response_too_large", "stage": "body"})

    def test_09_timeout_response_and_body_no_resend(self) -> None:
        release = threading.Event()

        def hang_headers(_conn, _req, _idx):
            release.wait(timeout=3.0)

        try:
            with RawLocalServer(hang_headers) as srv:
                sb = SandboxEnv("timeout_hdr", srv.url, timeout=0.15, calls=5)
                rc, _raw, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
                self.assertEqual(rc, 0)
                self.assertEqual(out[0]["status"], "unknown")
                self.assertEqual(out[0]["diag"], {"category": "timeout", "code": "timeout", "stage": "response"})
                # Repeat same turn must NOT resend.
                rc, _raw, out2 = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
                self.assertEqual(rc, 0)
                self.assertEqual(out2[0]["id"], out[0]["id"])
                self.assertEqual(out2[0]["diag"], out[0]["diag"])
                self.assertEqual(len(srv.requests), 1)
                self.assertEqual(sb.read_state()["beaverGrant"]["used"], 1)
        finally:
            release.set()

        release2 = threading.Event()

        def hang_body(conn, _req, _idx):
            conn.sendall(
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 400\r\n\r\n{\"id\":\"r1\",\"partial\":\""
            )
            release2.wait(timeout=3.0)

        try:
            with RawLocalServer(hang_body) as srv:
                sb = SandboxEnv("timeout_body", srv.url, timeout=0.15)
                rc, _raw, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
                self.assertEqual(rc, 0)
                self.assertEqual(out[0]["status"], "unknown")
                self.assertEqual(out[0]["diag"], {"category": "timeout", "code": "timeout", "stage": "body"})
        finally:
            release2.set()

    def test_10_revocation_and_in_flight_auth_loss(self) -> None:
        with RawLocalServer(lambda c, _r, _i: c.sendall(http_frame(make_chat_response()))) as srv:
            sb = SandboxEnv("auth_basic", srv.url, calls=5)
            _, _, out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            jid = out[0]["id"]

            # Different session cannot read.
            _, _, r_other = sb.run_cli(sb.payload({"action": "read", "job": jid}, sid="sid-other"))
            self.assertIn("stop", r_other)
            # Wrong grant.
            _, _, r_grant = sb.run_cli(sb.payload({"action": "read", "job": jid}, grant="deadbeef" * 4))
            self.assertIn("stop", r_grant)
            # Wrong rev.
            _, _, r_rev = sb.run_cli(sb.payload({"action": "read", "job": jid}, rev=999))
            self.assertIn("stop", r_rev)
            # Paused.
            sb.mutate_state(lambda d: d.__setitem__("paused", True))
            _, _, r_paused = sb.run_cli(sb.payload({"action": "read", "job": jid}))
            self.assertIn("stop", r_paused)
            sb.mutate_state(lambda d: d.__setitem__("paused", False))
            # Expired.
            sb.mutate_state(lambda d: d["beaverGrant"].__setitem__("expires", time.time() - 10))
            _, _, r_exp = sb.run_cli(sb.payload({"action": "read", "job": jid}))
            self.assertIn("stop", r_exp)
            sb.mutate_state(lambda d: d["beaverGrant"].__setitem__("expires", time.time() + 3600))
            # Narrowing keyword blocks new work.
            _, _, r_narrow = sb.run_cli(
                sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [1]}]}, text="可发：我自己做吧", turn="t-nar")
            )
            self.assertIn("stop", r_narrow)
            # Plugin file tampered.
            sb.plugin_path.write_text(sb.plugin_path.read_text() + "\n//tampered\n", encoding="utf-8")
            _, _, r_tamp = sb.run_cli(sb.payload({"action": "read", "job": jid}))
            self.assertIn("stop", r_tamp)
            self.assertEqual(len(srv.requests), 1)

        # In-flight pause and rev change -> held at receipt, answer withheld.
        for label, mutator, exp_code in (
            ("inflight_pause", lambda d: d.__setitem__("paused", True), "unauthorized"),
            ("inflight_rev", lambda d: d.__setitem__("rev", d["rev"] + 1), "rev_changed"),
        ):
            with self.subTest(label=label):
                entered = threading.Event()
                proceed = threading.Event()

                def slow_ok(conn, _req, _idx):
                    entered.set()
                    proceed.wait(timeout=3.0)
                    conn.sendall(http_frame(make_chat_response(content=FAKE_RAW_BODY_SECRET)))

                with RawLocalServer(slow_ok) as srv:
                    sb = SandboxEnv(label, srv.url, timeout=3.0)
                    holder: dict = {}

                    def runner():
                        holder["res"] = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))

                    t = threading.Thread(target=runner)
                    t.start()
                    self.assertTrue(entered.wait(timeout=2.0))
                    sb.mutate_state(mutator)
                    proceed.set()
                    t.join(timeout=5.0)
                    rc, raw, out = holder["res"]
                    self.assertEqual(rc, 0)
                    item = out[0]
                    self.assertEqual(item["status"], "held")
                    self.assertNotIn("answer", item)
                    self.assertNotIn("digest", item)
                    self.assertEqual(
                        item["diag"],
                        {"category": "held", "code": exp_code, "stage": "receipt", "finish_reason": "stop"},
                    )
                    assert_no_secrets(self, raw)

                    # Even after restoring auth/rev, held job never returns answer.
                    sb.mutate_state(lambda d: (d.__setitem__("paused", False), d.__setitem__("rev", 1)))
                    rc, raw_r, r_out = sb.run_cli(sb.payload({"action": "read", "job": item["id"]}))
                    self.assertEqual(rc, 0)
                    self.assertEqual(r_out["status"], "held")
                    self.assertNotIn("answer", r_out)
                    assert_no_secrets(self, raw_r)

        # Pre-dispatch auth loss on queued 2nd part (limit=1).
        entered = threading.Event()
        proceed = threading.Event()

        def first_ok(conn, _req, _idx):
            entered.set()
            proceed.wait(timeout=3.0)
            conn.sendall(http_frame(make_chat_response(content="first-answer")))

        with RawLocalServer(first_ok) as srv:
            sb = SandboxEnv("predispatch_pause", srv.url, limit=1, calls=4, timeout=3.0)
            holder: dict = {}
            text = "可发：第一\n可发：第二"

            def runner():
                holder["res"] = sb.run_cli(
                    sb.payload(
                        {"action": "work", "parts": [{"slot": 0, "lines": [1]}, {"slot": 0, "lines": [2]}]},
                        text=text,
                    )
                )

            t = threading.Thread(target=runner)
            t.start()
            self.assertTrue(entered.wait(timeout=2.0))
            sb.mutate_state(lambda d: d.__setitem__("paused", True))
            proceed.set()
            t.join(timeout=5.0)
            rc, _raw, out = holder["res"]
            self.assertEqual(rc, 0)
            self.assertEqual(len(srv.requests), 1)
            stages = sorted(o["diag"]["stage"] for o in out)
            self.assertEqual(stages, ["dispatch", "receipt"])
            self.assertTrue(all(o["status"] == "held" for o in out))

    def test_11_duplicate_claim_same_turn(self) -> None:
        with RawLocalServer(lambda c, _r, _i: c.sendall(http_frame(make_chat_response(content="only-once")))) as srv:
            sb = SandboxEnv("dup_ok", srv.url, calls=5, remaining=4)
            text = "可发：行一\n可发：行二"
            _, _, out1 = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [1]}]}, text=text))
            # Different cid and different parts in same turn still returns prior job.
            _, _, out2 = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}, text=text))
            self.assertEqual(out1, out2)
            self.assertEqual(len(srv.requests), 1)
            st = sb.read_state()["beaverGrant"]
            self.assertEqual(st["used"], 1)
            self.assertEqual(st["connections"]["codex"]["remaining"], 3)

        with RawLocalServer(
            lambda c, _r, _i: c.sendall(http_frame(make_chat_response(finish_reason="content_filter", content=FAKE_RAW_BODY_SECRET)))
        ) as srv:
            sb = SandboxEnv("dup_unknown", srv.url, calls=5, remaining=4)
            _, _, out1 = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            _, _, out2 = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            self.assertEqual(out1, out2)
            self.assertEqual(out1[0]["status"], "unknown")
            self.assertEqual(out1[0]["diag"]["finish_reason"], "content_filter")
            self.assertEqual(len(srv.requests), 1)
            self.assertEqual(sb.read_state()["beaverGrant"]["used"], 1)

    def test_12_repair_linkage_and_over_limit(self) -> None:
        replies = [
            make_chat_response(resp_id="r1", content="初稿答复"),
            make_chat_response(resp_id="r2", content="补全后答复"),
        ]

        def handler(conn, _req, idx):
            conn.sendall(http_frame(replies[idx]))

        with RawLocalServer(handler) as srv:
            sb = SandboxEnv("repair_ok", srv.url, calls=10, remaining=10)
            _, _, w_out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            j1 = w_out[0]

            # Wrong digest rejected.
            _, _, bad_d = sb.run_cli(
                sb.payload({"action": "repair", "job": j1["id"], "digest": "wrong", "issue": "遗漏"})
            )
            self.assertIn("stop", bad_d)
            # Cross-turn repair rejected.
            _, _, bad_t = sb.run_cli(
                sb.payload({"action": "repair", "job": j1["id"], "digest": j1["digest"], "issue": "遗漏"}, turn="turn-2")
            )
            self.assertIn("stop", bad_t)
            # flags[2]=False rejected.
            sb.mutate_state(lambda d: d["beaverGrant"]["flags"].__setitem__(2, False))
            _, _, bad_f = sb.run_cli(
                sb.payload({"action": "repair", "job": j1["id"], "digest": j1["digest"], "issue": "遗漏"})
            )
            self.assertIn("stop", bad_f)
            sb.mutate_state(lambda d: d["beaverGrant"]["flags"].__setitem__(2, True))
            # Model changed rejected.
            sb.mutate_state(lambda d: d["panelActive"]["model"][0][0].__setitem__(0, 1))
            sb.mutate_state(lambda d: d["beaverGrant"]["connections"]["codex"]["models"].__setitem__(HELPER_MODEL_2, ["default"]))
            _, _, bad_m = sb.run_cli(
                sb.payload({"action": "repair", "job": j1["id"], "digest": j1["digest"], "issue": "遗漏"})
            )
            self.assertIn("stop", bad_m)
            sb.mutate_state(lambda d: d["panelActive"]["model"][0][0].__setitem__(0, 0))

            # Valid single repair.
            _, _, rep_out = sb.run_cli(
                sb.payload({"action": "repair", "job": j1["id"], "digest": j1["digest"], "issue": "遗漏"})
            )
            self.assertIsInstance(rep_out, list)
            j2 = rep_out[0]
            self.assertNotEqual(j2["id"], j1["id"])
            self.assertEqual(j2["status"], "received")
            self.assertEqual(j2["answer"], "补全后答复")
            self.assertEqual(j2["diag"]["finish_reason"], "stop")

            # Prompt sent to same helper includes issue and original line 2.
            prompt2 = srv.requests[1]["json"]["messages"][0]["content"]
            self.assertIn("修正遗漏", prompt2)
            self.assertIn("可发：请用一句话概括河狸筑坝的步骤", prompt2)

            # DB linkage and same worker identity.
            r1 = sb.read_db_job(j1["id"])
            r2 = sb.read_db_job(j2["id"])
            self.assertEqual(r1["status"], "replaced")
            self.assertEqual(r1["successor"], j2["id"])
            self.assertFalse(r1["repaired"])
            self.assertEqual(r2["parent"], j1["id"])
            self.assertTrue(r2["repaired"])
            for k in ("kind", "model", "effort", "source"):
                self.assertEqual(r1[k], r2[k])

            # Read on j1 returns successor link; read on j2 returns j2.
            _, _, read1 = sb.run_cli(sb.payload({"action": "read", "job": j1["id"]}))
            self.assertEqual(read1["status"], "replaced")
            self.assertEqual(read1["successor"], j2["id"])
            _, _, read2 = sb.run_cli(sb.payload({"action": "read", "job": j2["id"]}))
            self.assertEqual(read2["id"], j2["id"])

            # Repair again on j1 -> rejected; repair on j2 (2nd repair) -> rejected.
            _, _, again1 = sb.run_cli(
                sb.payload({"action": "repair", "job": j1["id"], "digest": j1["digest"], "issue": "遗漏"})
            )
            self.assertIn("stop", again1)
            _, _, again2 = sb.run_cli(
                sb.payload({"action": "repair", "job": j2["id"], "digest": j2["digest"], "issue": "事实错误"})
            )
            self.assertIn("stop", again2)
            self.assertEqual(len(srv.requests), 2)

        # Repair returning truncated length leaves j2 unknown with diag and j1 replaced.
        replies2 = [
            make_chat_response(resp_id="r1", content="初稿"),
            make_chat_response(resp_id="r2", finish_reason="length", content=FAKE_RAW_BODY_SECRET),
        ]
        with RawLocalServer(lambda c, _r, i: c.sendall(http_frame(replies2[i]))) as srv:
            sb = SandboxEnv("repair_trunc", srv.url, calls=5)
            _, _, w_out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            j1 = w_out[0]
            _, raw, rep_out = sb.run_cli(
                sb.payload({"action": "repair", "job": j1["id"], "digest": j1["digest"], "issue": "格式错误"})
            )
            j2 = rep_out[0]
            self.assertEqual(j2["status"], "unknown")
            self.assertEqual(j2["diag"]["finish_reason"], "length")
            assert_no_secrets(self, raw)
            self.assertEqual(sb.read_db_job(j1["id"])["status"], "replaced")
            self.assertEqual(sb.read_db_job(j1["id"])["successor"], j2["id"])
            self.assertEqual(sb.read_db_job(j2["id"])["parent"], j1["id"])

        # Over call quota: calls=1 -> repair and new work both rejected; j1 rolls back cleanly.
        with RawLocalServer(lambda c, _r, _i: c.sendall(http_frame(make_chat_response(content="ok")))) as srv:
            sb = SandboxEnv("over_calls_1", srv.url, calls=1)
            _, _, w_out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            j1 = w_out[0]
            _, _, rep_over = sb.run_cli(
                sb.payload({"action": "repair", "job": j1["id"], "digest": j1["digest"], "issue": "遗漏"})
            )
            self.assertIn("stop", rep_over)
            self.assertIn("次数", rep_over["stop"])
            # Transaction rolled back: j1 stays received with no successor.
            r1 = sb.read_db_job(j1["id"])
            self.assertEqual(r1["status"], "received")
            self.assertNotIn("successor", r1)
            _, _, work_over = sb.run_cli(
                sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}, turn="turn-2")
            )
            self.assertIn("stop", work_over)
            self.assertEqual(len(srv.requests), 1)
            self.assertEqual(sb.read_state()["beaverGrant"]["used"], 1)

        # Over call quota: calls=2, requesting 3 parts at once rejected atomically.
        with RawLocalServer(lambda c, _r, _i: c.sendall(http_frame(make_chat_response()))) as srv:
            sb = SandboxEnv("over_calls_batch", srv.url, calls=2, limit=3)
            _, _, batch_over = sb.run_cli(
                sb.payload(
                    {"action": "work", "parts": [{"slot": 0, "lines": [1]}, {"slot": 0, "lines": [2]}, {"slot": 0, "lines": [3]}]},
                    text="可发：一\n可发：二\n可发：三",
                )
            )
            self.assertIn("stop", batch_over)
            self.assertEqual(len(srv.requests), 0)
            self.assertEqual(sb.read_state()["beaverGrant"]["used"], 0)

        # Exhausted source remaining=1 with calls=5 rejected.
        with RawLocalServer(lambda c, _r, _i: c.sendall(http_frame(make_chat_response()))) as srv:
            sb = SandboxEnv("over_remaining", srv.url, calls=5, remaining=1)
            _, _, w_out = sb.run_cli(sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}))
            self.assertEqual(w_out[0]["status"], "received")
            _, _, next_out = sb.run_cli(
                sb.payload({"action": "work", "parts": [{"slot": 0, "lines": [2]}]}, turn="turn-2")
            )
            self.assertIn("stop", next_out)
            self.assertEqual(len(srv.requests), 1)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(TestBeaverDiagnostics)
    runner = unittest.TextTestRunner(verbosity=2, stream=sys.stdout)
    res = runner.run(suite)
    sys.exit(0 if res.wasSuccessful() else 1)
