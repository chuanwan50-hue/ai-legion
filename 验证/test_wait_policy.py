"""Offline unit and loopback-socket tests for wait_policy and beaver_wire."""

from __future__ import annotations

from enum import IntEnum
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from types import MappingProxyType
import unittest
from unittest import mock

WORK_ROOT = Path(__file__).resolve().parent.parent
CORE_DIR = WORK_ROOT / "源码" / "core"

if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

import beaver_live  # noqa: E402
import beaver_wire  # noqa: E402
import wait_policy  # noqa: E402

HELPER_MODEL = "fake-wait-model-1"
SLOT_SECRET = "SECRET-SLOT-DO-NOT-LEAK-774411"


class _SlotEnum(IntEnum):
    ZERO = 0


def _make_body(content: str = "fake-wait-ok") -> bytes:
    payload = {
        "id": "resp-wait-1",
        "object": "chat.completion",
        "model": HELPER_MODEL,
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": content},
            }
        ],
    }
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _encode_chunk(data: bytes) -> bytes:
    return f"{len(data):x}\r\n".encode("ascii") + data + b"\r\n"


def _send_all_quiet(conn: socket.socket, data: bytes) -> bool:
    try:
        conn.sendall(data)
        return True
    except OSError:
        return False


class _LoopbackServer:
    """Minimal raw TCP 127.0.0.1:0 server for deterministic framing/timing tests."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(16)
        self._sock.settimeout(0.05)
        self._stop = threading.Event()
        self.requests: list[dict] = []
        self._lock = threading.Lock()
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
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            t = threading.Thread(target=self._handle, args=(conn,), daemon=True)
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
        return {
            "line": lines[0] if lines else "",
            "headers": headers,
            "body_bytes": bytes(body),
            "raw_head": head_raw,
        }

    def _handle(self, conn: socket.socket) -> None:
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
        self._accept.join(timeout=1.5)
        for t in self._threads:
            t.join(timeout=1.5)

    def __enter__(self) -> _LoopbackServer:
        return self

    def __exit__(self, *_args) -> None:
        self.close()


class _TrackerRecorder:
    """Wraps WaitPolicy.start to inspect WaitTracker instances without changing behavior."""

    def __init__(self) -> None:
        self.trackers: list[wait_policy.WaitTracker] = []
        orig = wait_policy.WaitPolicy.start
        trackers = self.trackers

        def _start(policy: wait_policy.WaitPolicy, now: float) -> wait_policy.WaitTracker:
            tracker = orig(policy, now)
            trackers.append(tracker)
            return tracker

        self.start = _start


def _patch_scaled_policy(base: float, ext: float, tail: float):
    scaled_slots = MappingProxyType({0: base, 1: base, 2: base, 3: base})
    return (
        mock.patch.object(wait_policy, "SLOT_TIMEOUTS", scaled_slots),
        mock.patch.object(wait_policy, "EXTENSION_SECONDS", ext),
        mock.patch.object(wait_policy, "TAIL_WINDOW_SECONDS", tail),
    )


class TestWaitPolicyResolution(unittest.TestCase):
    def test_constants_and_immutability(self) -> None:
        self.assertEqual(wait_policy.DEFAULT_TIMEOUT, 20.0)
        self.assertEqual(wait_policy.MAX_TIMEOUT, 3600.0)
        self.assertEqual(wait_policy.MAX_EXTENSIONS, 2)
        self.assertEqual(wait_policy.EXTENSION_SECONDS, 60.0)
        self.assertEqual(wait_policy.TAIL_WINDOW_SECONDS, 30.0)
        self.assertEqual(dict(wait_policy.SLOT_TIMEOUTS), {0: 180.0, 1: 600.0, 2: 90.0, 3: 180.0})
        self.assertEqual(
            dict(wait_policy.SLOT_MAX_TOTAL_TIMEOUTS),
            {0: 300.0, 1: 720.0, 2: 210.0, 3: 300.0},
        )
        self.assertEqual(wait_policy.MAX_DEFAULT_TOTAL_TIMEOUT, 720.0)
        with self.assertRaises(TypeError):
            wait_policy.SLOT_TIMEOUTS[0] = 1.0  # type: ignore[index]
        with self.assertRaises(TypeError):
            wait_policy.SLOT_MAX_TOTAL_TIMEOUTS[0] = 1.0  # type: ignore[index]

    def test_legacy_and_slot_defaults(self) -> None:
        for route in ({}, {"_slot": None}, {"timeout": None}, MappingProxyType({})):
            with self.subTest(route=route):
                p = wait_policy.resolve_policy(route)
                self.assertEqual(p.base_timeout, 20.0)
                self.assertEqual(p.max_extensions, 0)
                self.assertEqual(p.extension_seconds, 0.0)
                self.assertEqual(p.tail_window_seconds, 0.0)
                self.assertEqual(p.max_total_timeout, 20.0)
                self.assertFalse(p.explicit)
                self.assertIsNone(p.slot)

        for slot, exp_base, exp_max in (
            (0, 180.0, 300.0),
            (1, 600.0, 720.0),
            (2, 90.0, 210.0),
            (3, 180.0, 300.0),
        ):
            with self.subTest(slot=slot):
                frozen = MappingProxyType({"_slot": slot, "timeout": None})
                p = wait_policy.resolve_policy(frozen)
                self.assertEqual(p.base_timeout, exp_base)
                self.assertEqual(p.max_extensions, 2)
                self.assertEqual(p.extension_seconds, 60.0)
                self.assertEqual(p.tail_window_seconds, 30.0)
                self.assertEqual(p.max_total_timeout, exp_max)
                self.assertFalse(p.explicit)
                self.assertEqual(p.slot, slot)
                self.assertEqual(wait_policy.max_wait_for_slot(slot), exp_max)
        self.assertEqual(wait_policy.max_wait_for_slot(None), 20.0)

    def test_explicit_timeout_always_wins_without_extension(self) -> None:
        for route, exp_base, exp_slot in (
            ({"timeout": 5}, 5.0, None),
            ({"timeout": 5, "_slot": 1}, 5.0, 1),
            ({"timeout": 500.5, "_slot": 2}, 500.5, 2),
            ({"timeout": 180, "_slot": 0}, 180.0, 0),
            ({"timeout": 3600, "_slot": 3}, 3600.0, 3),
        ):
            with self.subTest(route=route):
                p = wait_policy.resolve_policy(route)
                self.assertEqual(p.base_timeout, exp_base)
                self.assertEqual(p.max_extensions, 0)
                self.assertEqual(p.max_total_timeout, exp_base)
                self.assertTrue(p.explicit)
                self.assertEqual(p.slot, exp_slot)

    def test_invalid_inputs_and_caps(self) -> None:
        with self.assertRaises(ValueError):
            wait_policy.resolve_policy("not-a-mapping")  # type: ignore[arg-type]

        for bad_slot in (True, False, -1, 4, 99, "0", 0.0, [0], _SlotEnum.ZERO, SLOT_SECRET):
            for base_route in ({}, {"timeout": 10}):
                route = dict(base_route, _slot=bad_slot)
                with self.subTest(route=route):
                    with self.assertRaises(ValueError) as ctx:
                        wait_policy.resolve_policy(route)
                    self.assertNotIn(SLOT_SECRET, str(ctx.exception))

        for bad_timeout in (0, -0.1, 3600.1, float("nan"), float("inf"), float("-inf"), True, False, "10", 10**400):
            with self.subTest(bad_timeout=bad_timeout):
                with self.assertRaises(ValueError):
                    wait_policy.resolve_policy({"timeout": bad_timeout, "_slot": 0})

        p_partial = wait_policy.resolve_policy({"_slot": 2}, max_timeout=100.0)
        self.assertEqual(p_partial.base_timeout, 90.0)
        self.assertEqual(p_partial.max_total_timeout, 100.0)
        self.assertEqual(p_partial.max_extensions, 2)

        p_exact = wait_policy.resolve_policy({"_slot": 2}, max_timeout=90.0)
        self.assertEqual(p_exact.base_timeout, 90.0)
        self.assertEqual(p_exact.max_extensions, 0)
        self.assertEqual(p_exact.max_total_timeout, 90.0)

        with self.assertRaises(ValueError):
            wait_policy.resolve_policy({"_slot": 2}, max_timeout=50.0)

        with self.assertRaises(ValueError):
            wait_policy.WaitPolicy(base_timeout=10.0, max_extensions=1, extension_seconds=5.0, tail_window_seconds=2.0, explicit=True)
        with self.assertRaises(ValueError):
            wait_policy.WaitPolicy(base_timeout=10.0, max_extensions=1, extension_seconds=5.0, tail_window_seconds=5.0)
        with self.assertRaises(ValueError):
            wait_policy.WaitPolicy(base_timeout=5.0, max_extensions=1, extension_seconds=10.0, tail_window_seconds=5.0)


class TestWaitTracker(unittest.TestCase):
    def test_production_window_and_two_extension_limit(self) -> None:
        policy = wait_policy.resolve_policy({"_slot": 0})
        tracker = policy.start(1000.0)
        self.assertEqual(tracker.deadline, 1180.0)
        self.assertEqual(tracker.hard_deadline, 1300.0)

        # Before tail window [1150, 1180): no extension even with growing bytes.
        self.assertFalse(tracker.record_progress(10, 1000.0))
        self.assertFalse(tracker.record_progress(50, 1149.9))
        self.assertEqual(tracker.deadline, 1180.0)

        # Inside tail window without new bytes: no extension.
        self.assertFalse(tracker.record_progress(50, 1150.0))
        self.assertFalse(tracker.record_progress(40, 1160.0))
        self.assertEqual(tracker.deadline, 1180.0)

        # Inside tail window with new bytes: 1st extension (+60s -> 1240.0).
        self.assertTrue(tracker.record_progress(51, 1150.0))
        self.assertEqual(tracker.deadline, 1240.0)
        self.assertEqual(tracker.extensions_used, 1)

        # Cooling period before next tail window [1210, 1240): no extension.
        self.assertFalse(tracker.record_progress(100, 1150.1))
        self.assertFalse(tracker.record_progress(200, 1209.9))
        self.assertEqual(tracker.deadline, 1240.0)

        # Next tail window with new bytes: 2nd extension (+60s -> 1300.0).
        self.assertTrue(tracker.record_progress(201, 1210.0))
        self.assertEqual(tracker.deadline, 1300.0)
        self.assertEqual(tracker.extensions_used, 2)

        # Further progress cannot grant a 3rd extension.
        self.assertFalse(tracker.record_progress(500, 1280.0))
        self.assertFalse(tracker.record_progress(900, 1299.9))
        self.assertEqual(tracker.deadline, 1300.0)
        self.assertEqual(tracker.extensions_used, 2)

    def test_heavy_slot_reaches_720_and_stops(self) -> None:
        tracker = wait_policy.resolve_policy({"_slot": 1}).start(0.0)
        self.assertEqual(tracker.deadline, 600.0)
        self.assertTrue(tracker.record_progress(1, 580.0))
        self.assertEqual(tracker.deadline, 660.0)
        self.assertTrue(tracker.record_progress(2, 640.0))
        self.assertEqual(tracker.deadline, 720.0)
        self.assertFalse(tracker.record_progress(3, 710.0))
        self.assertEqual(tracker.deadline, 720.0)

    def test_at_or_past_deadline_and_non_monotonic_ignored(self) -> None:
        tracker = wait_policy.resolve_policy({"_slot": 2}).start(10.0)  # deadline 100.0
        self.assertFalse(tracker.record_progress(5, 9.9))
        self.assertFalse(tracker.record_progress(5, float("nan")))
        self.assertFalse(tracker.record_progress(5, float("inf")))
        self.assertEqual(tracker.bytes_received, 0)
        self.assertFalse(tracker.record_progress(5, 100.0))
        self.assertFalse(tracker.record_progress(6, 100.5))
        self.assertEqual(tracker.deadline, 100.0)
        with self.assertRaises(ValueError):
            tracker.record_progress(-1, 50.0)
        with self.assertRaises(ValueError):
            tracker.record_progress(True, 50.0)  # type: ignore[arg-type]

    def test_explicit_legacy_and_hard_cap(self) -> None:
        for route, base in (({}, 20.0), ({"timeout": 20.0, "_slot": 1}, 20.0)):
            tr = wait_policy.resolve_policy(route).start(0.0)
            self.assertFalse(tr.record_progress(10, base - 0.5))
            self.assertEqual(tr.deadline, base)
            self.assertEqual(tr.extensions_used, 0)

        capped = wait_policy.resolve_policy({"_slot": 2}, max_timeout=100.0).start(0.0)
        self.assertTrue(capped.record_progress(10, 70.0))
        self.assertEqual(capped.deadline, 100.0)
        self.assertFalse(capped.record_progress(20, 85.0))
        self.assertEqual(capped.deadline, 100.0)
        self.assertEqual(capped.extensions_used, 1)


class TestBeaverWireWaitIntegration(unittest.TestCase):
    def _route(self, url: str, **extra) -> dict:
        route = {"url": url, "model": HELPER_MODEL, "effort": "default"}
        route.update(extra)
        return route

    def test_initial_connection_timeout_matches_slot_defaults(self) -> None:
        seen_timeouts: list[float] = []

        class _FakeConn:
            def __init__(self, _host, port=None, timeout=None, **_kw) -> None:
                seen_timeouts.append(timeout)
                self.sock = None

            def connect(self) -> None:
                raise socket.timeout("timed out")

            def close(self) -> None:
                pass

        cases = (
            ({}, 20.0),
            ({"_slot": None}, 20.0),
            ({"_slot": 0}, 180.0),
            ({"_slot": 1}, 600.0),
            ({"_slot": 2}, 90.0),
            ({"_slot": 3}, 180.0),
            ({"_slot": 1, "timeout": 12.5}, 12.5),
            ({"_slot": 2, "timeout": 250}, 250.0),
        )
        with mock.patch.object(http.client, "HTTPConnection", _FakeConn):
            for extra, exp in cases:
                with self.subTest(extra=extra):
                    with self.assertRaises(beaver_wire.WireError) as ctx:
                        beaver_wire.send(
                            self._route("http://127.0.0.1:1/v1/chat/completions", **extra),
                            "hello",
                            "job-conn",
                        )
                    self.assertEqual(ctx.exception.diagnostic(), {"code": "timeout", "stage": "connect"})
                    self.assertEqual(seen_timeouts[-1], exp)

    def test_send_stage_timeout_not_bypassed(self) -> None:
        with _LoopbackServer(lambda c, _r, _i: _send_all_quiet(c, b"")) as srv:
            with mock.patch.object(http.client.HTTPConnection, "send", side_effect=TimeoutError("send")):
                with self.assertRaises(beaver_wire.WireError) as ctx:
                    beaver_wire.send(self._route(srv.url, _slot=0), "hello", "job-send-to")
        self.assertEqual(ctx.exception.diagnostic(), {"code": "timeout", "stage": "send"})

    def test_delayed_within_base_succeeds_and_omits_slot_from_wire(self) -> None:
        body = _make_body("delayed-ok")

        def handler(conn, _req, _idx) -> None:
            time.sleep(0.15)
            head = (
                f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
            ).encode("ascii")
            _send_all_quiet(conn, head + body)

        rec = _TrackerRecorder()
        p1, p2, p3 = _patch_scaled_policy(base=0.45, ext=0.30, tail=0.15)
        with p1, p2, p3, mock.patch.object(wait_policy.WaitPolicy, "start", new=rec.start):
            with _LoopbackServer(handler) as srv:
                res = beaver_wire.send(self._route(srv.url, _slot=0), "ping", "job-delay-ok")
                self.assertEqual(res["text"], "delayed-ok")
                self.assertEqual(len(srv.requests), 1)
                req = srv.requests[0]
                self.assertEqual(req["headers"].get("x-beaver-job"), "job-delay-ok")
                self.assertNotIn(b"_slot", req["raw_head"])
                self.assertNotIn(b"_slot", req["body_bytes"])
        self.assertEqual(len(rec.trackers), 1)
        self.assertEqual(rec.trackers[0].extensions_used, 0)

    def test_complete_body_in_tail_window_does_not_extend(self) -> None:
        body = _make_body("tail-complete-ok")

        def handler(conn, _req, _idx) -> None:
            time.sleep(0.32)
            head = (
                f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
            ).encode("ascii")
            _send_all_quiet(conn, head + body)

        rec = _TrackerRecorder()
        p1, p2, p3 = _patch_scaled_policy(base=0.45, ext=0.30, tail=0.18)
        with p1, p2, p3, mock.patch.object(wait_policy.WaitPolicy, "start", new=rec.start):
            with _LoopbackServer(handler) as srv:
                res = beaver_wire.send(self._route(srv.url, _slot=0), "ping", "job-tail-done")
                self.assertEqual(res["text"], "tail-complete-ok")
                self.assertEqual(len(srv.requests), 1)
        self.assertEqual(rec.trackers[0].extensions_used, 0)

    def test_one_extension_succeeds_with_content_length(self) -> None:
        body = _make_body("ext-one-ok")
        done = threading.Event()

        def handler(conn, _req, _idx) -> None:
            head = (
                f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
            ).encode("ascii")
            if not _send_all_quiet(conn, head + body[:10]):
                return
            if done.wait(0.32):
                return
            if not _send_all_quiet(conn, body[10:25]):
                return
            if done.wait(0.22):
                return
            _send_all_quiet(conn, body[25:])

        rec = _TrackerRecorder()
        p1, p2, p3 = _patch_scaled_policy(base=0.42, ext=0.36, tail=0.18)
        try:
            with p1, p2, p3, mock.patch.object(wait_policy.WaitPolicy, "start", new=rec.start):
                with _LoopbackServer(handler) as srv:
                    t0 = time.monotonic()
                    res = beaver_wire.send(self._route(srv.url, _slot=0), "ping", "job-ext-1")
                    elapsed = time.monotonic() - t0
                    self.assertEqual(res["text"], "ext-one-ok")
                    self.assertGreater(elapsed, 0.42)
                    self.assertEqual(len(srv.requests), 1)
        finally:
            done.set()
        self.assertEqual(rec.trackers[0].extensions_used, 1)

    def test_two_extensions_succeed_with_chunked(self) -> None:
        body = _make_body("ext-two-chunked-ok")
        done = threading.Event()

        def handler(conn, _req, _idx) -> None:
            head = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
            if not _send_all_quiet(conn, head):
                return
            # Base 0.42, tail [0.24, 0.42) -> chunk at 0.30 extends to 0.78.
            if done.wait(0.30):
                return
            if not _send_all_quiet(conn, _encode_chunk(body[:16])):
                return
            # Next tail [0.60, 0.78) -> chunk at 0.66 extends to 1.14.
            if done.wait(0.36):
                return
            if not _send_all_quiet(conn, _encode_chunk(body[16:32])):
                return
            # Finish at 0.88 (past 0.78, within 1.14).
            if done.wait(0.22):
                return
            _send_all_quiet(conn, _encode_chunk(body[32:]) + b"0\r\n\r\n")

        rec = _TrackerRecorder()
        p1, p2, p3 = _patch_scaled_policy(base=0.42, ext=0.36, tail=0.18)
        try:
            with p1, p2, p3, mock.patch.object(wait_policy.WaitPolicy, "start", new=rec.start):
                with _LoopbackServer(handler) as srv:
                    t0 = time.monotonic()
                    res = beaver_wire.send(self._route(srv.url, _slot=3), "ping", "job-ext-2")
                    elapsed = time.monotonic() - t0
                    self.assertEqual(res["text"], "ext-two-chunked-ok")
                    self.assertGreater(elapsed, 0.78)
                    self.assertEqual(len(srv.requests), 1)
        finally:
            done.set()
        self.assertEqual(rec.trackers[0].extensions_used, 2)

    def test_no_progress_and_headers_only_do_not_extend(self) -> None:
        release = threading.Event()

        def hang_all(_conn, _req, _idx) -> None:
            release.wait(3.0)

        def headers_only_in_tail(conn, _req, _idx) -> None:
            if release.wait(0.24):
                return
            _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 200\r\n\r\n",
            )
            release.wait(3.0)

        def early_bytes_then_stall(conn, _req, _idx) -> None:
            _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 200\r\n\r\n{\"id\":\"x",
            )
            release.wait(3.0)

        p1, p2, p3 = _patch_scaled_policy(base=0.36, ext=0.36, tail=0.16)
        try:
            with p1, p2, p3:
                for label, fn, exp_stage in (
                    ("hang_headers", hang_all, "response"),
                    ("headers_only_tail", headers_only_in_tail, "body"),
                    ("early_bytes_stall", early_bytes_then_stall, "body"),
                ):
                    with self.subTest(label=label):
                        rec = _TrackerRecorder()
                        with mock.patch.object(wait_policy.WaitPolicy, "start", new=rec.start):
                            with _LoopbackServer(fn) as srv:
                                t0 = time.monotonic()
                                with self.assertRaises(beaver_wire.WireError) as ctx:
                                    beaver_wire.send(self._route(srv.url, _slot=0), "ping", f"job-{label}")
                                elapsed = time.monotonic() - t0
                                self.assertEqual(
                                    ctx.exception.diagnostic(),
                                    {"code": "timeout", "stage": exp_stage},
                                )
                                self.assertLess(elapsed, 0.65)
                                self.assertEqual(len(srv.requests), 1)
                        self.assertEqual(rec.trackers[0].extensions_used, 0)
        finally:
            release.set()

    def test_stall_after_first_extension_and_cap_at_two(self) -> None:
        release = threading.Event()

        def stall_after_one(conn, _req, _idx) -> None:
            _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 500\r\n\r\n",
            )
            if release.wait(0.26):
                return
            _send_all_quiet(conn, b"{\"partial\":\"a")
            release.wait(3.0)

        def trickle_forever(conn, _req, _idx) -> None:
            if not _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 5000\r\n\r\n",
            ):
                return
            while not release.is_set():
                if release.wait(0.06):
                    break
                if not _send_all_quiet(conn, b" "):
                    break

        p1, p2, p3 = _patch_scaled_policy(base=0.36, ext=0.32, tail=0.14)
        try:
            with p1, p2, p3:
                rec1 = _TrackerRecorder()
                with mock.patch.object(wait_policy.WaitPolicy, "start", new=rec1.start):
                    with _LoopbackServer(stall_after_one) as srv:
                        t0 = time.monotonic()
                        with self.assertRaises(beaver_wire.WireError) as ctx:
                            beaver_wire.send(self._route(srv.url, _slot=2), "ping", "job-stall-1")
                        elapsed = time.monotonic() - t0
                        self.assertEqual(ctx.exception.diagnostic(), {"code": "timeout", "stage": "body"})
                        self.assertGreater(elapsed, 0.36)
                        self.assertLess(elapsed, 0.92)
                        self.assertEqual(len(srv.requests), 1)
                self.assertEqual(rec1.trackers[0].extensions_used, 1)

                rec2 = _TrackerRecorder()
                with mock.patch.object(wait_policy.WaitPolicy, "start", new=rec2.start):
                    with _LoopbackServer(trickle_forever) as srv:
                        t0 = time.monotonic()
                        with self.assertRaises(beaver_wire.WireError) as ctx:
                            beaver_wire.send(self._route(srv.url, _slot=1), "ping", "job-cap-2")
                        elapsed = time.monotonic() - t0
                        self.assertEqual(ctx.exception.diagnostic(), {"code": "timeout", "stage": "body"})
                        self.assertGreater(elapsed, 0.68)
                        self.assertLess(elapsed, 1.28)
                        self.assertEqual(len(srv.requests), 1)
                self.assertEqual(rec2.trackers[0].extensions_used, 2)
        finally:
            release.set()

    def test_explicit_and_legacy_do_not_extend_even_when_trickling(self) -> None:
        release = threading.Event()

        def trickle(conn, _req, _idx) -> None:
            if not _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 5000\r\n\r\n",
            ):
                return
            while not release.is_set():
                if release.wait(0.04):
                    break
                if not _send_all_quiet(conn, b" "):
                    break

        try:
            with _LoopbackServer(trickle) as srv:
                rec_exp = _TrackerRecorder()
                with mock.patch.object(wait_policy.WaitPolicy, "start", new=rec_exp.start):
                    t0 = time.monotonic()
                    with self.assertRaises(beaver_wire.WireError) as ctx:
                        beaver_wire.send(self._route(srv.url, _slot=1, timeout=0.22), "ping", "job-exp")
                    elapsed = time.monotonic() - t0
                self.assertEqual(ctx.exception.diagnostic(), {"code": "timeout", "stage": "body"})
                self.assertLess(elapsed, 0.50)
                self.assertEqual(rec_exp.trackers[0].extensions_used, 0)
                self.assertEqual(len(srv.requests), 1)

                rec_leg = _TrackerRecorder()
                with (
                    mock.patch.object(beaver_wire, "DEFAULT_TIMEOUT", 0.22),
                    mock.patch.object(wait_policy.WaitPolicy, "start", new=rec_leg.start),
                ):
                    t0 = time.monotonic()
                    with self.assertRaises(beaver_wire.WireError) as ctx:
                        beaver_wire.send(self._route(srv.url), "ping", "job-leg")
                    elapsed = time.monotonic() - t0
                self.assertEqual(ctx.exception.diagnostic(), {"code": "timeout", "stage": "body"})
                self.assertLess(elapsed, 0.50)
                self.assertEqual(rec_leg.trackers[0].extensions_used, 0)
                self.assertEqual(len(srv.requests), 2)
        finally:
            release.set()

    def test_partial_results_and_size_limit_rejected(self) -> None:
        def cl_truncated(conn, _req, _idx) -> None:
            _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 300\r\n\r\n{\"id\":\"partial",
            )

        def chunked_truncated(conn, _req, _idx) -> None:
            _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n"
                + _encode_chunk(b"{\"id\":\"partial"),
            )

        def eof_partial_json(conn, _req, _idx) -> None:
            _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{\"id\":\"partial",
            )

        for label, fn, exp in (
            ("cl_truncated", cl_truncated, {"code": "response_truncated", "stage": "body"}),
            ("chunked_truncated", chunked_truncated, {"code": "response_truncated", "stage": "body"}),
            ("eof_partial_json", eof_partial_json, {"code": "invalid_json", "stage": "parse"}),
        ):
            with self.subTest(label=label):
                with _LoopbackServer(fn) as srv:
                    with self.assertRaises(beaver_wire.WireError) as ctx:
                        beaver_wire.send(self._route(srv.url, _slot=0), "ping", f"job-{label}")
                    self.assertEqual(ctx.exception.diagnostic(), exp)
                    self.assertEqual(len(srv.requests), 1)

        # Oversize response arriving during tail window fails immediately without extension.
        def oversize_in_tail(conn, _req, _idx) -> None:
            _send_all_quiet(
                conn,
                b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n",
            )
            time.sleep(0.24)
            _send_all_quiet(conn, _encode_chunk(b"x" * 2000))

        rec = _TrackerRecorder()
        p1, p2, p3 = _patch_scaled_policy(base=0.36, ext=0.30, tail=0.14)
        with (
            p1,
            p2,
            p3,
            mock.patch.object(beaver_wire, "MAX_RESPONSE_BYTES", 1024),
            mock.patch.object(wait_policy.WaitPolicy, "start", new=rec.start),
        ):
            with _LoopbackServer(oversize_in_tail) as srv:
                with self.assertRaises(beaver_wire.WireError) as ctx:
                    beaver_wire.send(self._route(srv.url, _slot=0), "ping", "job-over")
                self.assertEqual(ctx.exception.diagnostic(), {"code": "response_too_large", "stage": "body"})
                self.assertEqual(len(srv.requests), 1)
        self.assertEqual(rec.trackers[0].extensions_used, 0)

    def test_invalid_slot_redacted_and_sends_nothing(self) -> None:
        with _LoopbackServer(lambda c, _r, _i: _send_all_quiet(c, b"")) as srv:
            for bad in (True, False, -1, 4, SLOT_SECRET):
                with self.subTest(bad=bad):
                    with self.assertRaises(beaver_wire.WireError) as ctx:
                        beaver_wire.send(self._route(srv.url, _slot=bad), "ping", "job-bad-slot")
                    self.assertEqual(ctx.exception.diagnostic(), {"code": "invalid_request", "stage": "request"})
                    self.assertNotIn(SLOT_SECRET, str(ctx.exception))
            self.assertEqual(len(srv.requests), 0)

    def test_diag_tables_unchanged_and_isolated_spec_import(self) -> None:
        self.assertEqual(beaver_wire.DEFAULT_TIMEOUT, 20.0)
        self.assertEqual(beaver_wire.MAX_TIMEOUT, 3600.0)
        self.assertEqual(beaver_wire.WIRE_CODES - set(beaver_live._CODE_CATEGORY), frozenset())
        self.assertEqual(
            beaver_wire.WIRE_STAGES,
            frozenset({"request", "connect", "send", "response", "body", "parse", "unknown"}),
        )

        wire_path = str(CORE_DIR / "beaver_wire.py")
        code = (
            "import importlib.util, json, sys; "
            f"p = {wire_path!r}; "
            "spec = importlib.util.spec_from_file_location('beaver_wire', p); "
            "mod = importlib.util.module_from_spec(spec); "
            "sys.modules['beaver_wire'] = mod; "
            "spec.loader.exec_module(mod); "
            "pol = mod.wait_policy.resolve_policy({'_slot': 1}); "
            "print(json.dumps([mod.DEFAULT_TIMEOUT, pol.base_timeout, pol.max_total_timeout]))"
        )
        env = {k: v for k, v in os.environ.items() if k in ("HOME", "TMPDIR", "PATH", "LANG", "LC_ALL")}
        proc = subprocess.run(
            [sys.executable, "-IB", "-Xutf8", "-c", code],
            capture_output=True,
            text=True,
            timeout=10,
            env=env,
            cwd=str(WORK_ROOT),
            check=True,
        )
        self.assertEqual(json.loads(proc.stdout.strip()), [20.0, 600.0, 720.0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
