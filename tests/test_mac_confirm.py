"""Offline unit tests for Mac native confirmation channel, peer verification, and 3-order queue."""

import hashlib
import json
import os
import select
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import clients
import legion as L


def _bind_unix_in_dir(conf_dir: Path, sock_name: str = "ui.sock") -> socket.socket:
    conf_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    conf_dir.chmod(0o700)
    fd = os.open(str(conf_dir), os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0))
    libc = clients._darwin_libc()
    srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        assert libc.pthread_fchdir_np(fd) == 0
        try:
            srv.bind(sock_name)
            os.chmod(sock_name, 0o600)
            srv.listen(16)
        finally:
            libc.pthread_fchdir_np(-1)
    finally:
        os.close(fd)
    return srv


class SimulatedConfirmServer:
    """In-process Unix domain socket server speaking the v1 native confirm protocol."""

    def __init__(self, home_dir: Path):
        self.home_dir = home_dir
        self.conf_dir = home_dir / "confirm"
        self.sock = _bind_unix_in_dir(self.conf_dir)
        self.sock.settimeout(0.05)
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self.pending = {}  # req_id -> (conn, req_dict)
        self.order = []
        self.withdrawn = []
        self.raw_connections = 0
        self.bytes_before_close = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()
        self._thread.join(timeout=2.0)
        with self.lock:
            conns = [c for c, _ in self.pending.values()]
            self.pending.clear()
        for c in conns:
            try:
                c.close()
            except OSError:
                pass
        try:
            self.sock.close()
        except OSError:
            pass

    def _loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                self._poll_disconnects()
                continue
            except OSError:
                break
            with self.lock:
                self.raw_connections += 1
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()
            self._poll_disconnects()

    def _handle_client(self, conn: socket.socket):
        conn.settimeout(1.0)
        buf = bytearray()
        try:
            while b"\n" not in buf:
                part = conn.recv(16384)
                if not part:
                    with self.lock:
                        self.bytes_before_close.append(bytes(buf))
                    conn.close()
                    return
                buf.extend(part)
        except OSError:
            conn.close()
            return
        line = bytes(buf.split(b"\n", 1)[0])
        req = json.loads(line.decode("utf-8"))
        req_id = req["id"]
        conn.setblocking(False)
        with self.cond:
            self.pending[req_id] = (conn, req)
            self.order.append(req_id)
            self.cond.notify_all()

    def _poll_disconnects(self):
        with self.cond:
            items = list(self.pending.items())
        for req_id, (conn, _) in items:
            try:
                r, _, _ = select.select([conn], [], [], 0)
                if r:
                    data = conn.recv(64)
                    if not data:
                        with self.cond:
                            if req_id in self.pending:
                                del self.pending[req_id]
                                self.withdrawn.append(req_id)
                                self.cond.notify_all()
                        conn.close()
            except OSError:
                with self.cond:
                    if req_id in self.pending:
                        del self.pending[req_id]
                        self.withdrawn.append(req_id)
                        self.cond.notify_all()

    def wait_for_count(self, count: int, timeout: float = 3.0):
        deadline = time.monotonic() + timeout
        with self.cond:
            while len(self.pending) < count:
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise AssertionError(f"Expected {count} queued items, got {len(self.pending)}")
                self.cond.wait(min(0.05, rem))
            return [self.pending[rid][1] for rid in self.order if rid in self.pending]

    def wait_for_withdrawn(self, count: int, timeout: float = 3.0):
        deadline = time.monotonic() + timeout
        with self.cond:
            while len(self.withdrawn) < count:
                self._poll_disconnects_locked()
                rem = deadline - time.monotonic()
                if rem <= 0:
                    raise AssertionError(f"Expected {count} withdrawn items, got {len(self.withdrawn)}")
                self.cond.wait(min(0.05, rem))
            return list(self.withdrawn)

    def _poll_disconnects_locked(self):
        for req_id, (conn, _) in list(self.pending.items()):
            try:
                r, _, _ = select.select([conn], [], [], 0)
                if r and not conn.recv(64):
                    del self.pending[req_id]
                    self.withdrawn.append(req_id)
                    conn.close()
            except OSError:
                self.pending.pop(req_id, None)
                self.withdrawn.append(req_id)
                try:
                    conn.close()
                except OSError:
                    pass

    def respond(self, req_id: str, approved: bool, *, override: dict | None = None, drop_eof: bool = False):
        with self.cond:
            conn, req = self.pending.pop(req_id)
        try:
            conn.setblocking(True)
            if drop_eof:
                return
            payload = {
                "v": 1,
                "id": req["id"],
                "sha256": req["sha256"],
                "length": req["length"],
                "approved": approved,
            }
            if approved:
                payload["proof"] = hashlib.sha256(
                    f"{req['id']}:{req['nonce']}:{req['sha256']}:approve".encode("utf-8")
                ).hexdigest()
            if override:
                payload.update(override)
            conn.sendall(json.dumps(payload, ensure_ascii=False).encode("utf-8") + b"\n")
        finally:
            conn.close()

    def reject_all_window_closed(self):
        with self.cond:
            ids = list(self.pending.keys())
        for rid in ids:
            self.respond(rid, False)


@unittest.skipUnless(sys.platform == "darwin", "macOS Unix domain socket peer checks only")
class MacNativeConfirmTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="mac_confirm_")
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.py_exe = Path(sys.executable).resolve()

        for p in [
            mock.patch.dict(os.environ, LEGION_HOME=str(self.base)),
            mock.patch.object(L.clients, "executable", side_effect=lambda k, path: path),
            mock.patch.object(L.clients, "activate"),
            mock.patch.object(L.clients, "scan", return_value=[]),
            mock.patch.object(L.quota, "cached", return_value="未知"),
        ]:
            p.start()
            self.addCleanup(p.stop)

        self.call_mock = mock.patch.object(
            L.clients,
            "call",
            side_effect=lambda k, ep, m, msg, stop=None: {"answer": f"完成:{m}:{msg.splitlines()[-1]}"},
        ).start()
        self.addCleanup(mock.patch.stopall)

        self.lead_id = self._add_member("gpt-6", "codex")
        self._do("select", role="lead", id=self.lead_id, leadMode="cli")
        self.w1 = self._add_member("x/deepseek-v4")
        self.w2 = self._add_member("k/kimi-k3")
        self.w3 = self._add_member("q/qwen-3")

    def _do(self, op, **kw):
        return L.action(dict(v=1, op=op, **kw))

    def _add_member(self, model, kind="codebuddy"):
        m = self._do("add", kind=kind, model=model, endpoint="/fake/" + kind)
        self._do("edit", id=m["id"], enabled=True)
        return m["id"]

    def _lead_env(self):
        with L.store() as team:
            return mock.patch.dict(
                os.environ,
                LEGION_LAUNCH=team["leadLaunch"],
                CODEX_THREAD_ID="lead-session-mac",
            )

    def test_no_service_rejects_and_never_falls_back_to_osascript(self):
        with (
            mock.patch.object(clients, "bundled_app_executable", return_value=self.py_exe),
            mock.patch.object(subprocess, "run") as sp_run,
            self._lead_env(),
        ):
            self._do("guidance")
            with self.assertRaisesRegex(ValueError, "没有授权"):
                self._do("dispatch", prompt="无界面服务不可发送")
            sp_run.assert_not_called()
        with L.store() as d:
            self.assertEqual(d["tickets"], [])
            self.assertEqual(d["jobs"], [])
        self.call_mock.assert_not_called()

    def test_unpackaged_and_non_bundled_peer_rejected_before_material_sent(self):
        # 1. Source copy outside Contents/Resources/core -> bundled_app_executable() is None
        self.assertIsNone(clients.bundled_app_executable())
        self.assertFalse(clients.confirm("未打包源目录测试"))

        # 2. Fake server running as python3.12 while bundled_app_executable expects another binary
        fake_bundle_exe = self.base / "FakeApp.app/Contents/MacOS/河狸工坊"
        fake_bundle_exe.parent.mkdir(parents=True)
        fake_bundle_exe.write_bytes(b"#!/bin/sh\nexit 0\n")
        fake_bundle_exe.chmod(0o700)

        srv = SimulatedConfirmServer(self.base)
        self.addCleanup(srv.close)
        secret_text = "绝密正文_严禁发给非同包主程序_9981"
        with mock.patch.object(clients, "bundled_app_executable", return_value=fake_bundle_exe.resolve()):
            self.assertFalse(clients.confirm(secret_text))

        deadline = time.monotonic() + 1.0
        while not srv.bytes_before_close and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertEqual(len(srv.pending), 0)
        for captured in srv.bytes_before_close:
            self.assertEqual(captured, b"")

    def test_bundled_app_executable_layout_check(self):
        app = self.base / "河狸工坊.app/Contents"
        core_file = app / "Resources/core/clients.py"
        macos_exe = app / "MacOS/河狸工坊"
        core_file.parent.mkdir(parents=True)
        macos_exe.parent.mkdir(parents=True)
        core_file.write_text("# stub\n", encoding="utf-8")
        macos_exe.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        macos_exe.chmod(0o700)

        with mock.patch.object(clients, "__file__", str(core_file)):
            self.assertEqual(clients.bundled_app_executable(), macos_exe.resolve())

        # Symlinked executable must be rejected
        sym_app = self.base / "Sym.app/Contents"
        sym_core = sym_app / "Resources/core/clients.py"
        sym_exe = sym_app / "MacOS/河狸工坊"
        sym_core.parent.mkdir(parents=True)
        sym_exe.parent.mkdir(parents=True)
        sym_core.write_text("# stub\n", encoding="utf-8")
        sym_exe.symlink_to(macos_exe)
        with mock.patch.object(clients, "__file__", str(sym_core)):
            self.assertIsNone(clients.bundled_app_executable())

    def test_insecure_directory_permissions_and_symlink_rejected(self):
        srv = SimulatedConfirmServer(self.base)
        self.addCleanup(srv.close)

        # Too-open confirm directory (0755 instead of 0700) must fail closed
        (self.base / "confirm").chmod(0o755)
        try:
            with mock.patch.object(clients, "bundled_app_executable", return_value=self.py_exe):
                self.assertFalse(clients.confirm("权限过宽应拒绝"))
        finally:
            (self.base / "confirm").chmod(0o700)

        # Symlinked confirm directory in another home must fail closed via O_NOFOLLOW
        alt_home = self.base / "alt_home"
        alt_home.mkdir(mode=0o700)
        (alt_home / "confirm").symlink_to(self.base / "confirm")
        with (
            mock.patch.dict(os.environ, LEGION_HOME=str(alt_home)),
            mock.patch.object(clients, "bundled_app_executable", return_value=self.py_exe),
        ):
            self.assertFalse(clients.confirm("符号链接目录应拒绝"))

    def test_three_parallel_dispatches_out_of_order_no_cross_order_and_zero_disk_spill(self):
        srv = SimulatedConfirmServer(self.base)
        self.addCleanup(srv.close)
        marker_prefix = "不落盘校验标记_"

        with (
            mock.patch.object(clients, "bundled_app_executable", return_value=self.py_exe),
            self._lead_env(),
        ):
            self._do("guidance")
            pid = self._do(
                "create_project",
                title="三单并行同屏队列测试",
                parts=[
                    dict(title="子项甲", prompt=f"{marker_prefix}第一单任务⚠️核对A"),
                    dict(title="子项乙", prompt=f"{marker_prefix}第二单任务⚠️核对B"),
                    dict(title="子项丙", prompt=f"{marker_prefix}第三单任务⚠️核对C"),
                ],
            )["id"]
            parts = self._do("state")["projects"][0]["parts"]

            def dispatch_part(idx, member_id):
                return self._do(
                    "dispatch",
                    project=pid,
                    part=parts[idx]["id"],
                    member=member_id,
                    prompt=parts[idx]["prompt"],
                )

            with ThreadPoolExecutor(max_workers=3) as pool:
                try:
                    f0 = pool.submit(dispatch_part, 0, self.w1)
                    f1 = pool.submit(dispatch_part, 1, self.w2)
                    f2 = pool.submit(dispatch_part, 2, self.w3)

                    queued = srv.wait_for_count(3)
                    self.assertEqual(len(queued), 3)

                    # Verify confirm material is not written into any file under confirm/
                    confirm_files = [p for p in (self.base / "confirm").rglob("*") if p.is_file()]
                    self.assertEqual(confirm_files, [])

                    by_part = {}
                    for req in queued:
                        summary = req["summary"]
                        self.assertIn("单号 ", summary)
                        self.assertIn("实际发送全文\n", summary)
                        self.assertEqual(req["length"], len(summary))
                        self.assertEqual(req["sha256"], hashlib.sha256(summary.encode("utf-8")).hexdigest())
                        for idx in range(3):
                            if parts[idx]["prompt"] in summary:
                                by_part[idx] = req["id"]

                    self.assertEqual(set(by_part.keys()), {0, 1, 2})
                    self.assertEqual(len(set(by_part.values())), 3)

                    # Out-of-order per-order actions: Approve #2, Cancel #1, Approve #3
                    srv.respond(by_part[1], True)
                    res1 = f1.result(timeout=3.0)
                    self.assertIn("第二单任务⚠️核对B", res1["answer"])
                    self.assertIn("k/kimi-k3", res1["answer"])

                    srv.respond(by_part[0], False)
                    with self.assertRaisesRegex(ValueError, "没有授权"):
                        f0.result(timeout=3.0)

                    srv.respond(by_part[2], True)
                    res2 = f2.result(timeout=3.0)
                    self.assertIn("第三单任务⚠️核对C", res2["answer"])
                    self.assertIn("q/qwen-3", res2["answer"])
                finally:
                    srv.reject_all_window_closed()

        self.assertEqual(self.call_mock.call_count, 2)
        jobs = self._do("state")["jobs"]
        self.assertEqual(len(jobs), 2)

    def test_cross_order_tampered_proof_window_close_disconnect_and_timeout(self):
        srv = SimulatedConfirmServer(self.base)
        self.addCleanup(srv.close)

        with mock.patch.object(clients, "bundled_app_executable", return_value=self.py_exe):
            # 1. Tampered proof / wrong id / wrong sha256 / non-bool approved must all reject
            for bad_override in (
                {"id": "0" * 32},
                {"sha256": "f" * 64},
                {"length": 1},
                {"proof": "a" * 64},
                {"approved": "true"},
            ):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    fut = pool.submit(clients.confirm, "篡改响应校验全文")
                    req = srv.wait_for_count(1)[0]
                    srv.respond(req["id"], True, override=bad_override)
                    self.assertFalse(fut.result(timeout=2.0))

            # 2. EOF / display fault / broken connection must reject
            with ThreadPoolExecutor(max_workers=1) as pool:
                fut = pool.submit(clients.confirm, "断线拒绝测试")
                req = srv.wait_for_count(1)[0]
                srv.respond(req["id"], True, drop_eof=True)
                self.assertFalse(fut.result(timeout=2.0))

            # 3. Window close rejects all pending items simultaneously
            with ThreadPoolExecutor(max_workers=2) as pool:
                fa = pool.submit(clients.confirm, "关窗待决单A")
                fb = pool.submit(clients.confirm, "关窗待决单B")
                srv.wait_for_count(2)
                srv.reject_all_window_closed()
                self.assertFalse(fa.result(timeout=2.0))
                self.assertFalse(fb.result(timeout=2.0))

            # 4. Client timeout withdraws from server queue while sibling request stays valid
            with ThreadPoolExecutor(max_workers=2) as pool:
                try:
                    f_keep = pool.submit(clients.confirm, "保持连接正常单")
                    keep_req = srv.wait_for_count(1)[0]

                    def short_timeout_confirm():
                        with mock.patch.object(clients, "CONFIRM_TIMEOUT", 0.18):
                            return clients.confirm("短超时自动断开单")

                    f_short = pool.submit(short_timeout_confirm)
                    reqs = srv.wait_for_count(2)
                    short_req = next(r for r in reqs if "短超时" in r["summary"])

                    self.assertFalse(f_short.result(timeout=2.0))
                    withdrawn = srv.wait_for_withdrawn(1)
                    self.assertIn(short_req["id"], withdrawn)

                    srv.respond(keep_req["id"], True)
                    self.assertTrue(f_keep.result(timeout=2.0))
                finally:
                    srv.reject_all_window_closed()

    def test_rework_dispatch_retry_requires_separate_confirmation(self):
        srv = SimulatedConfirmServer(self.base)
        self.addCleanup(srv.close)

        with (
            mock.patch.object(clients, "bundled_app_executable", return_value=self.py_exe),
            self._lead_env(),
        ):
            self._do("guidance")
            with ThreadPoolExecutor(max_workers=1) as pool:
                f_init = pool.submit(self._do, "dispatch", member=self.w1, prompt="初稿任务要求")
                req1 = srv.wait_for_count(1)[0]
                srv.respond(req1["id"], True)
                first = f_init.result(timeout=3.0)

            job1 = self._do("state")["jobs"][0]
            self._do("assess", id=first["id"], decision="rework", evidence="补齐第二段数据", receipt=job1["receipt"])

            # Canceling rework confirmation rejects sending and keeps job awaiting rework
            with ThreadPoolExecutor(max_workers=1) as pool:
                f_retry_cancel = pool.submit(self._do, "dispatch_retry", id=first["id"])
                req_cancel = srv.wait_for_count(1)[0]
                self.assertIn("退回原执行者", req_cancel["summary"])
                self.assertIn("补齐第二段数据", req_cancel["summary"])
                self.assertNotEqual(req_cancel["id"], req1["id"])
                srv.respond(req_cancel["id"], False)
                with self.assertRaisesRegex(ValueError, "没有授权"):
                    f_retry_cancel.result(timeout=3.0)

            self.assertEqual(self.call_mock.call_count, 1)

            # Approving rework confirmation dispatches rework job
            with ThreadPoolExecutor(max_workers=1) as pool:
                f_retry_ok = pool.submit(self._do, "dispatch_retry", id=first["id"])
                req_ok = srv.wait_for_count(1)[0]
                srv.respond(req_ok["id"], True)
                second = f_retry_ok.result(timeout=3.0)

            self.assertNotEqual(second["id"], first["id"])
            self.assertEqual(self.call_mock.call_count, 2)

    def test_long_chinese_legion_home_isolation_and_windows_preserved(self):
        # 1. Deep path > 120 UTF-8 bytes exceeding sockaddr_un.sun_path 104-byte limit
        long_home = self.base / ("深层中文隔离目录_" * 6) / "工坊数据根目录"
        long_home.mkdir(mode=0o700, parents=True)
        self.assertGreater(len(str(long_home / "confirm/ui.sock").encode("utf-8")), 120)

        other_home = self.base / "另一套独立隔离目录"
        other_home.mkdir(mode=0o700, parents=True)

        srv_long = SimulatedConfirmServer(long_home)
        self.addCleanup(srv_long.close)

        with mock.patch.object(clients, "bundled_app_executable", return_value=self.py_exe):
            # Isolated other_home cannot see srv_long
            with mock.patch.dict(os.environ, LEGION_HOME=str(other_home)):
                self.assertFalse(clients.confirm("隔离目录不可串通"))

            # Matching long_home connects and approves cleanly
            with mock.patch.dict(os.environ, LEGION_HOME=str(long_home)):
                with ThreadPoolExecutor(max_workers=1) as pool:
                    fut = pool.submit(clients.confirm, "超长中文目录全文确认通过")
                    req = srv_long.wait_for_count(1)[0]
                    srv_long.respond(req["id"], True)
                    self.assertTrue(fut.result(timeout=2.0))

        # 2. Windows MessageBoxW paging branch remains intact
        calls = []

        def fake_msgbox(hwnd, text, title, flags):
            calls.append((title, text, flags))
            return 7 if len(calls) == 1 else 6  # 7=No(Next page), 6=Yes(Send this order)

        fake_windll = SimpleNamespace(user32=SimpleNamespace(MessageBoxW=fake_msgbox))
        with (
            mock.patch.object(clients, "WIN", True),
            mock.patch.object(clients.ctypes, "windll", fake_windll, create=True),
        ):
            self.assertTrue(clients.confirm("页内容\n" * 30))
        self.assertEqual(len(calls), 2)
