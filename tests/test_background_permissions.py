"""Offline tests for safe probe directories, permission-denial pause/recovery, and export denial."""

from concurrent.futures import ThreadPoolExecutor
import errno
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import agy_quota
import legion as L


def do(op, **kw):
    return L.action(dict(v=1, op=op, **kw))


def _agy_usage_json(pct):
    return json.dumps(
        {"group": "Gemini Models", "five_hour": {"remainingPercent": pct}}
    )


class BackgroundPermissionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="legion-bg-test-")
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.home_dir = self.base / "home"
        self.legion_dir = self.base / "legion_home"
        self.home_dir.mkdir(mode=0o700)
        self.legion_dir.mkdir(mode=0o700)
        for p in [
            mock.patch.dict(
                os.environ,
                LEGION_HOME=str(self.legion_dir),
                HOME=str(self.home_dir),
            ),
            mock.patch.object(L.clients.Path, "home", return_value=self.home_dir),
            mock.patch.object(L.quota.Path, "home", return_value=self.home_dir),
            mock.patch.object(L.clients, "activate"),
            mock.patch.object(L.clients, "scan", return_value=[]),
            mock.patch.object(L.clients, "call", return_value={"answer": "文字回执"}),
        ]:
            p.start()
            self.addCleanup(p.stop)

    def _make_fake_exe(self, kind, body="#!/bin/sh\nexit 0\n"):
        folder = self.base / ("bin_" + L.uid()[:8])
        folder.mkdir(mode=0o700)
        suffix = ".exe" if L.clients.WIN else ""
        exe = folder / (kind + suffix)
        exe.write_text(body, encoding="utf-8")
        if not L.clients.WIN:
            exe.chmod(0o700)
        return exe

    def _add_enabled(self, model, kind, endpoint):
        m = do("add", kind=kind, model=model, endpoint=str(endpoint))
        do("edit", id=m["id"], enabled=True)
        sid = L.by(do("state"), "members", m["id"])["source"]
        return m["id"], sid

    def test_internal_subprocesses_use_safe_directory_not_desktop(self):
        fake_desk = self.base / ("Desk" + "top") / "project"
        fake_desk.mkdir(parents=True, mode=0o700)
        old_cwd = os.getcwd()
        os.chdir(fake_desk)
        self.addCleanup(os.chdir, old_cwd)

        # Even if an executable sits in current working directory and PATH has "." or "",
        # clients.scan() must never probe or pick up relative/cwd binaries.
        decoy = fake_desk / ("codex.exe" if L.clients.WIN else "codex")
        decoy.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        if not L.clients.WIN:
            decoy.chmod(0o700)
        with mock.patch.dict(os.environ, PATH=f".{os.pathsep}{os.pathsep}/nonexistent"):
            with mock.patch.object(L.clients, "paths", return_value=[]):
                self.assertEqual(L.clients.search("codex"), "")

        seen_cwds = []

        def fake_run(cmd, **kwargs):
            cwd = kwargs.get("cwd")
            self.assertIsNotNone(cwd, f"subprocess {cmd} missing explicit cwd")
            cwd_path = Path(cwd).resolve()
            self.assertTrue(cwd_path.is_dir())
            self.assertNotEqual(cwd_path, fake_desk.resolve())
            self.assertNotIn(fake_desk.parent.resolve(), cwd_path.parents)
            self.assertEqual(cwd_path, Path(cwd_path))
            seen_cwds.append(cwd_path)
            if "usage" in cmd:
                out = _agy_usage_json(88)
                return subprocess.CompletedProcess(cmd, 0, out, "")
            return subprocess.CompletedProcess(cmd, 0, b"gemini-4-neon-high\n", b"")

        exe = self._make_fake_exe("agy")
        # Also poison TMPDIR to point inside fake_desk to verify fallback to safe system temp
        with (
            mock.patch.object(tempfile, "gettempdir", return_value=str(fake_desk)),
            mock.patch.object(subprocess, "run", side_effect=fake_run),
        ):
            models = L.clients.discover("agy", str(exe))
            self.assertEqual(models, ["gemini-4-neon-high"])
            q = agy_quota.agy(str(exe))
            self.assertEqual(q["five"], 88.0)

        self.assertEqual(len(seen_cwds), 2)
        for p in seen_cwds:
            self.assertFalse(p.exists(), "temporary probe cwd should be cleaned up")

        if os.name != "nt":
            cwd_log = self.base / "observed_cwd.txt"
            real_script = self._make_fake_exe(
                "agy",
                "#!/bin/sh\n"
                f'pwd >> "{cwd_log}"\n'
                'if [ "$1" = "models" ]; then echo "gemini-4-neon-high"; exit 0; fi\n'
                'echo \'{"group":"Gemini Models","five_hour":{"remainingPercent":77}}\'\n',
            )
            self.assertEqual(L.clients.discover("agy", str(real_script)), ["gemini-4-neon-high"])
            _, sid = self._add_enabled("gemini-4-neon-high", "agy", real_script)
            do("refresh")
            src = L.by(do("state"), "sources", sid)
            self.assertIn("77%", src["quota"])
            logged = [Path(line).resolve() for line in cwd_log.read_text().splitlines() if line]
            self.assertEqual(len(logged), 2)
            for p in logged:
                self.assertNotEqual(p, fake_desk.resolve())
                self.assertNotIn(fake_desk.parent.resolve(), p.parents)

    def test_permission_denial_preserves_cache_persists_across_rounds_and_restart(self):
        exe1 = self._make_fake_exe("agy")
        exe2 = self._make_fake_exe("agy")
        with mock.patch.object(L.clients, "executable", side_effect=lambda k, p: p):
            _, sid1 = self._add_enabled("gemini-4-neon-high", "agy", exe1)
            _, sid2 = self._add_enabled("gemini-4-carbon-high", "agy", exe2)

        t0 = 1_800_000_000.0
        responses = {
            str(exe1): ("5h余 82% / 周余 91% · 09:30", 82.0),
            str(exe2): ("5h余 64% · 09:30", 64.0),
        }

        def fake_read_agy(path):
            val = responses[path]
            if isinstance(val, BaseException):
                raise val
            return val

        with (
            mock.patch.object(L.clients, "executable", side_effect=lambda k, p: p),
            mock.patch.object(L.quota, "read_agy", side_effect=fake_read_agy) as mock_agy,
            mock.patch.object(time, "time", return_value=t0),
        ):
            do("refresh")
            st1 = do("state")
            s1 = L.by(st1, "sources", sid1)
            s2 = L.by(st1, "sources", sid2)
            self.assertIs(s1["refreshBlocked"], False)
            self.assertEqual(s1["refreshReason"], "")
            self.assertEqual(s1["quota"], "5h余 82% / 周余 91% · 09:30")
            self.assertEqual(s1["checked"], t0)
            self.assertIs(s2["refreshBlocked"], False)
            self.assertEqual(mock_agy.call_count, 2)

        # Round 2: sid1 hits EPERM, while sid2 updates normally to 58%.
        t1 = t0 + 8000.0
        responses[str(exe1)] = PermissionError(errno.EPERM, "Operation not permitted")
        responses[str(exe2)] = ("5h余 58% · 11:45", 58.0)
        calls_round2 = []

        def track_round2(path):
            calls_round2.append(path)
            return fake_read_agy(path)

        with (
            mock.patch.object(L.clients, "executable", side_effect=lambda k, p: p),
            mock.patch.object(L.quota, "read_agy", side_effect=track_round2),
            mock.patch.object(time, "time", return_value=t1),
        ):
            do("refresh")
            st2 = do("state")
            s1 = L.by(st2, "sources", sid1)
            s2 = L.by(st2, "sources", sid2)
            self.assertEqual(calls_round2, [str(exe1), str(exe2)])
            # sid1 preserved prior cache & checked timestamp, marked blocked with reason
            self.assertIs(s1["refreshBlocked"], True)
            self.assertIsInstance(s1["refreshReason"], str)
            self.assertIn("EPERM", s1["refreshReason"])
            self.assertEqual(s1["quota"], "5h余 82% / 周余 91% · 09:30")
            self.assertEqual(s1["checked"], t0)
            self.assertEqual(s1["remaining"], 82.0)
            # sid2 refreshed normally
            self.assertIs(s2["refreshBlocked"], False)
            self.assertEqual(s2["refreshReason"], "")
            self.assertEqual(s2["quota"], "5h余 58% · 11:45")
            self.assertEqual(s2["checked"], t1)

        # Round 3: Simulate background polls across multiple intervals (and non-manual calls).
        # sid1 must NOT be retried at all; sid2 continues refreshing normally.
        t2 = t1 + 9000.0
        responses[str(exe2)] = ("5h余 51% · 14:15", 51.0)
        calls_round3 = []

        def track_round3(path):
            calls_round3.append(path)
            return fake_read_agy(path)

        with (
            mock.patch.object(L.clients, "executable", side_effect=lambda k, p: p),
            mock.patch.object(L.quota, "read_agy", side_effect=track_round3),
            mock.patch.object(time, "time", return_value=t2),
        ):
            do("refresh")
            do("refresh", id=sid1)
            do("refresh", id=sid1, manual=False)
            do("quota", id=sid1)
            self.assertEqual(calls_round3, [str(exe2)])
            s1 = L.by(do("state"), "sources", sid1)
            self.assertIs(s1["refreshBlocked"], True)
            self.assertEqual(s1["checked"], t0)
            self.assertEqual(s1["quota"], "5h余 82% / 周余 91% · 09:30")

        # Round 4: Real separate core process restart check against SQLite database!
        env = dict(
            os.environ,
            LEGION_HOME=str(self.legion_dir),
            HOME=str(self.home_dir),
        )
        cmd = [
            sys.executable,
            "-IB",
            str(Path(__file__).resolve().parents[1] / "core/legion.py"),
        ]
        proc_state = subprocess.run(
            cmd,
            input=json.dumps({"v": 1, "op": "state"}),
            capture_output=True,
            text=True,
            env=env,
            timeout=15,
            check=True,
        )
        restarted_state = json.loads(proc_state.stdout)["data"]
        rs1 = L.by(restarted_state, "sources", sid1)
        self.assertIs(rs1["refreshBlocked"], True)
        self.assertTrue(rs1["refreshReason"])
        self.assertEqual(rs1["quota"], "5h余 82% / 周余 91% · 09:30")
        self.assertEqual(rs1["checked"], t0)

    def test_subprocess_denial_detection_and_manual_single_source_recovery(self):
        exe1 = self._make_fake_exe("agy")
        exe2 = self._make_fake_exe("agy")
        _, sid1 = self._add_enabled("gemini-4-neon-high", "agy", exe1)
        _, sid2 = self._add_enabled("gemini-4-carbon-high", "agy", exe2)

        t0 = 1_800_100_000.0
        # Initial success via subprocess.run
        with (
            mock.patch.object(
                subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    [], 0, _agy_usage_json(75), ""
                ),
            ),
            mock.patch.object(time, "time", return_value=t0),
        ):
            do("refresh")

        # Subprocess child reports EPERM/EACCES on both sources
        t1 = t0 + 8000.0
        denials = {
            str(exe1): subprocess.CompletedProcess(
                [], 1, "", "Error: EACCES: permission denied, open 'auth.json'"
            ),
            str(exe2): subprocess.CompletedProcess(
                [], 1, '{"status":"ERROR","error":"EPERM: operation not permitted"}', ""
            ),
        }
        with (
            mock.patch.object(
                subprocess, "run", side_effect=lambda cmd, **kw: denials[cmd[0]]
            ),
            mock.patch.object(time, "time", return_value=t1),
        ):
            do("refresh")

        st = do("state")
        self.assertIs(L.by(st, "sources", sid1)["refreshBlocked"], True)
        self.assertIn("EACCES", L.by(st, "sources", sid1)["refreshReason"])
        self.assertIs(L.by(st, "sources", sid2)["refreshBlocked"], True)
        self.assertIn("EPERM", L.by(st, "sources", sid2)["refreshReason"])

        # Managed lead and worker MUST NOT be allowed to unblock or manually refresh
        with mock.patch.dict(os.environ, LEGION_LAUNCH="lead-token"):
            with self.assertRaisesRegex(ValueError, "主导会话不能自行"):
                do("refresh", id=sid1, manual=True)
            with self.assertRaisesRegex(ValueError, "主导会话不能自行"):
                do("quota", id=sid1)
        with mock.patch.dict(os.environ, LEGION_WORKER="1"):
            with self.assertRaisesRegex(ValueError, "执行会话"):
                do("refresh", id=sid1, manual=True)

        # Invalid manual arguments rejected
        with self.assertRaises(ValueError):
            do("refresh", id=sid1, manual="true")
        with self.assertRaises(ValueError):
            do("refresh", manual=True)
        with self.assertRaises(ValueError):
            do("refresh", id="nonexistent-source", manual=True)

        # Manual retry on sid1 when still denied: probes ONLY sid1, keeps both blocked & cache intact
        probed = []
        with mock.patch.object(
            subprocess,
            "run",
            side_effect=lambda cmd, **kw: (
                probed.append(cmd[0]),
                subprocess.CompletedProcess([], 126, "", "sh: agy: Permission denied"),
            )[1],
        ):
            res_denied = do("refresh", id=sid1, manual=True)
        self.assertEqual(probed, [str(exe1)])
        self.assertIs(L.by(res_denied, "sources", sid1)["refreshBlocked"], True)
        self.assertEqual(L.by(res_denied, "sources", sid1)["checked"], t0)
        self.assertIs(L.by(res_denied, "sources", sid2)["refreshBlocked"], True)

        # Manual retry on sid1 when ordinary timeout occurs: still does not prematurely clear block
        with mock.patch.object(
            subprocess, "run", side_effect=subprocess.TimeoutExpired("agy", 35)
        ):
            res_timeout = do("refresh", id=sid1, manual=True)
        self.assertIs(L.by(res_timeout, "sources", sid1)["refreshBlocked"], True)
        self.assertEqual(L.by(res_timeout, "sources", sid1)["checked"], t0)

        # Manual retry on sid1 after permission restored: recovers sid1 ONLY, sid2 stays blocked!
        t2 = t1 + 300.0
        probed.clear()
        with (
            mock.patch.object(
                subprocess,
                "run",
                side_effect=lambda cmd, **kw: (
                    probed.append(cmd[0]),
                    subprocess.CompletedProcess(
                        [], 0, _agy_usage_json(93), ""
                    ),
                )[1],
            ),
            mock.patch.object(time, "time", return_value=t2),
        ):
            res_ok = do("refresh", id=sid1, manual=True)
        self.assertEqual(probed, [str(exe1)])
        s1_after = L.by(res_ok, "sources", sid1)
        s2_after = L.by(res_ok, "sources", sid2)
        self.assertIs(s1_after["refreshBlocked"], False)
        self.assertEqual(s1_after["refreshReason"], "")
        self.assertIn("93%", s1_after["quota"])
        self.assertEqual(s1_after["checked"], t2)
        self.assertIs(s2_after["refreshBlocked"], True)

        # Subsequent background poll now refreshes recovered sid1 again, still skips sid2
        t3 = t2 + 8000.0
        probed.clear()
        with (
            mock.patch.object(
                subprocess,
                "run",
                side_effect=lambda cmd, **kw: (
                    probed.append(cmd[0]),
                    subprocess.CompletedProcess(
                        [], 0, _agy_usage_json(90), ""
                    ),
                )[1],
            ),
            mock.patch.object(time, "time", return_value=t3),
        ):
            do("refresh")
        self.assertEqual(probed, [str(exe1)])
        self.assertIn("90%", L.by(do("state"), "sources", sid1)["quota"])

    def test_ordinary_failures_never_lock_source(self):
        exe = self._make_fake_exe("agy")
        _, sid = self._add_enabled("gemini-4-neon-high", "agy", exe)
        now = 1_800_200_000.0

        ordinary_failures = [
            subprocess.TimeoutExpired(["agy"], 35),
            FileNotFoundError(errno.ENOENT, "No such file or directory"),
            subprocess.CompletedProcess([], 1, "", "connect ECONNREFUSED 127.0.0.1:443"),
            subprocess.CompletedProcess([], 1, "", "Error: 401 Unauthorized - not logged in"),
            subprocess.CompletedProcess(
                [],
                1,
                '{"error":{"code":403,"status":"PERMISSION_DENIED","message":"API disabled"}}',
                "",
            ),
            subprocess.CompletedProcess([], 1, "", "HTTP 403 Forbidden: Permission denied"),
            subprocess.CompletedProcess([], 0, "not-json-{{{", ""),
            subprocess.CompletedProcess([], 1, "", ""),
        ]

        for idx, failure in enumerate(ordinary_failures):
            now += 9000.0
            side_effect = (
                failure if isinstance(failure, BaseException) else lambda *a, f=failure, **kw: f
            )
            with (
                mock.patch.object(subprocess, "run", side_effect=side_effect),
                mock.patch.object(time, "time", return_value=now),
            ):
                do("refresh")
            src = L.by(do("state"), "sources", sid)
            self.assertIs(
                src["refreshBlocked"],
                False,
                f"ordinary failure #{idx} ({failure}) falsely locked source",
            )
            self.assertEqual(src["refreshReason"], "")

        # Source automatically recovers on the next normal background poll without manual intervention
        now += 9000.0
        with (
            mock.patch.object(
                subprocess,
                "run",
                return_value=subprocess.CompletedProcess(
                    [], 0, _agy_usage_json(84), ""
                ),
            ),
            mock.patch.object(time, "time", return_value=now),
        ):
            do("refresh")
        src = L.by(do("state"), "sources", sid)
        self.assertIs(src["refreshBlocked"], False)
        self.assertIn("84%", src["quota"])

    def test_local_magpie_quota_permission_denial_and_recovery(self):
        exe = self._make_fake_exe("codex")
        _, sid = self._add_enabled("gpt-6", "codex", exe)
        magpie_dir = self.home_dir / ".config/magpie"
        magpie_dir.mkdir(parents=True, mode=0o700)
        qfile = magpie_dir / "quotas.json"
        qfile.write_text(
            json.dumps(
                {
                    "acc1": {
                        "quota": {
                            "provider": "codex",
                            "readAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                            "windows": [{"name": "5h", "used": 15}],
                        }
                    }
                }
            ),
            encoding="utf-8",
        )
        s0 = L.by(do("state"), "sources", sid)
        self.assertIn("85%", s0["quota"])
        self.assertIs(s0["refreshBlocked"], False)
        cached_checked = s0["checked"]

        # Simulate OS EPERM reading quotas.json
        with mock.patch.object(
            L.quota, "cached", side_effect=PermissionError(errno.EPERM, "Operation not permitted")
        ) as blocked_cached:
            s_denied = L.by(do("state"), "sources", sid)
            self.assertIs(s_denied["refreshBlocked"], True)
            self.assertIn("EPERM", s_denied["refreshReason"])
            self.assertIn("85%", s_denied["quota"])
            self.assertEqual(s_denied["checked"], cached_checked)
            self.assertEqual(blocked_cached.call_count, 1)

            # Subsequent state & background refresh must NOT touch quotas.json while blocked
            do("state")
            do("refresh")
            self.assertEqual(blocked_cached.call_count, 1)

        # Manual retry restores normal reading
        res = do("refresh", id=sid, manual=True)
        s_recovered = L.by(res, "sources", sid)
        self.assertIs(s_recovered["refreshBlocked"], False)
        self.assertEqual(s_recovered["refreshReason"], "")
        self.assertIn("85%", s_recovered["quota"])

    def test_explicit_export_file_permission_denial_no_migrate_no_retry(self):
        exe_lead = self._make_fake_exe("codex")
        exe_work = self._make_fake_exe("codebuddy")
        lead_id, _ = self._add_enabled("gpt-6", "codex", exe_lead)
        work_id, _ = self._add_enabled("x/deepseek-v4", "codebuddy", exe_work)
        do("select", role="lead", id=lead_id)

        export_dir = self.base / "exports"
        export_dir.mkdir(mode=0o700)
        target_file = export_dir / "报告.md"

        # 1. Pre-dispatch folder permission denial in preview: zero paid calls, keeps path in message
        orig_is_dir = Path.is_dir

        def deny_export_dir(path_obj):
            if path_obj == export_dir:
                raise PermissionError(errno.EPERM, "Operation not permitted")
            return orig_is_dir(path_obj)

        with mock.patch.object(Path, "is_dir", autospec=True, side_effect=deny_export_dir):
            with self.assertRaises(ValueError) as ctx:
                do(
                    "preview",
                    prompt="生成报告",
                    member=work_id,
                    folder=str(export_dir),
                    output="报告.md",
                )
        self.assertIn("权限", str(ctx.exception))
        self.assertIn(str(target_file), str(ctx.exception))
        self.assertIn("未迁移", str(ctx.exception))
        L.clients.call.assert_not_called()

        if os.name != "nt" and os.geteuid() != 0:
            ro_dir = self.base / "ro_exports"
            ro_dir.mkdir(mode=0o555)
            self.addCleanup(ro_dir.chmod, 0o700)
            with self.assertRaises(ValueError) as ro_ctx:
                do(
                    "preview",
                    prompt="只读目录导出",
                    member=work_id,
                    folder=str(ro_dir),
                    output="只读.md",
                )
            self.assertIn("权限", str(ro_ctx.exception))
            self.assertIn(str(ro_dir / "只读.md"), str(ro_ctx.exception))
            L.clients.call.assert_not_called()

        # 2. Write-time permission denial in run: preserves original job["output"], no migration, no retry
        ticket = do(
            "preview",
            prompt="生成报告",
            member=work_id,
            folder=str(export_dir),
            output="报告.md",
        )["ticket"]
        expected_output = str(export_dir.resolve() / "报告.md")

        orig_open = Path.open

        def deny_export_open(path_obj, mode="r", *args, **kwargs):
            if str(path_obj) == expected_output and "x" in mode:
                raise PermissionError(errno.EACCES, "Permission denied")
            return orig_open(path_obj, mode, *args, **kwargs)

        with mock.patch.object(Path, "open", autospec=True, side_effect=deny_export_open):
            with self.assertRaises(ValueError) as run_ctx:
                do("run", ticket=ticket)

        err_msg = str(run_ctx.exception)
        self.assertIn("权限", err_msg)
        self.assertIn(expected_output, err_msg)
        self.assertIn("未迁移", err_msg)
        self.assertEqual(L.clients.call.call_count, 1)
        self.assertFalse(Path(expected_output).exists())
        self.assertEqual(list(self.legion_dir.glob("*.md")), [])

        job = do("state")["jobs"][0]
        self.assertEqual(job["status"], "待核查")
        self.assertEqual(job["output"], expected_output)
        self.assertIn("文字回执", job["answer"])
        self.assertIn(expected_output, job["answer"])

    def test_concurrent_refresh_atomic_and_spends_no_model_quota(self):
        exe = self._make_fake_exe("agy")
        _, sid = self._add_enabled("gemini-4-neon-high", "agy", exe)
        entered = threading.Event()
        release = threading.Event()
        probe_calls = []

        def slow_probe(path):
            probe_calls.append(path)
            entered.set()
            release.wait(4)
            return ("5h余 95% · 10:00", 95.0)

        with mock.patch.object(L.quota, "read_agy", side_effect=slow_probe):
            with ThreadPoolExecutor(max_workers=4) as pool:
                f1 = pool.submit(do, "refresh")
                self.assertTrue(entered.wait(3))
                others = [pool.submit(do, "refresh") for _ in range(3)]
                for f in others:
                    self.assertEqual(f.result(), {})
                release.set()
                self.assertEqual(f1.result(), {})

        self.assertEqual(len(probe_calls), 1)
        L.clients.call.assert_not_called()
        src = L.by(do("state"), "sources", sid)
        self.assertIn("95%", src["quota"])
        self.assertIs(src["refreshBlocked"], False)

    def test_executable_mode_winerror5_macos_equivalents_and_source_hygiene(self):
        # 1. Windows winerror=5 and macOS Keychain / Cocoa / WinError output equivalents
        win_exc = OSError(errno.EACCES, "Access is denied")
        setattr(win_exc, "winerror", 5)
        self.assertTrue(L.clients.is_permission_denied(win_exc))

        for err_output in (
            "[WinError 5] Access is denied",
            "security: errSecInteractionNotAllowed: User interaction is not allowed",
            'Error Domain=NSCocoaErrorDomain Code=257 "you don’t have permission to view it"',
            "Sandbox: agy(999) deny(1) file-read-data",
        ):
            reason = L.clients.detect_output_permission_denial(1, "", err_output)
            self.assertTrue(reason, f"expected denial reason for: {err_output}")

        # 2. POSIX executable losing X_OK permission pauses refresh and recovers on manual retry
        if os.name != "nt" and os.geteuid() != 0:
            exe = self._make_fake_exe(
                "agy",
                "#!/bin/sh\n"
                'echo \'{"group":"Gemini Models","five_hour":{"remainingPercent":71}}\'\n',
            )
            _, sid = self._add_enabled("gemini-4-neon-high", "agy", exe)
            t0 = 1_800_500_000.0
            with mock.patch.object(time, "time", return_value=t0):
                do("refresh")
            s0 = L.by(do("state"), "sources", sid)
            self.assertIn("71%", s0["quota"])
            self.assertEqual(s0["checked"], t0)

            exe.chmod(0o644)
            self.addCleanup(lambda: exe.exists() and exe.chmod(0o700))
            with mock.patch.object(time, "time", return_value=t0 + 8000.0):
                do("refresh")
            s_blocked = L.by(do("state"), "sources", sid)
            self.assertIs(s_blocked["refreshBlocked"], True)
            self.assertIn("EACCES", s_blocked["refreshReason"])
            self.assertIn("71%", s_blocked["quota"])
            self.assertEqual(s_blocked["checked"], t0)

            exe.chmod(0o700)
            with mock.patch.object(time, "time", return_value=t0 + 8500.0):
                res = do("refresh", id=sid, manual=True)
            s_ok = L.by(res, "sources", sid)
            self.assertIs(s_ok["refreshBlocked"], False)
            self.assertEqual(s_ok["refreshReason"], "")
            self.assertEqual(s_ok["checked"], t0 + 8500.0)

        # 3. Hygiene: no personal paths or user-folder literals in modified files
        root = Path(__file__).resolve().parents[1]
        for rel in (
            "core/clients.py",
            "core/agy_quota.py",
            "core/quota.py",
            "core/legion.py",
            "tests/test_background_permissions.py",
        ):
            src = (root / rel).read_text(encoding="utf-8")
            for forbidden in ("/" + "Users/", "C:\\" + "Users\\", "/" + "home/", "Desk" + "top"):
                self.assertNotIn(forbidden, src, f"{forbidden} found in {rel}")


if __name__ == "__main__":
    unittest.main()
