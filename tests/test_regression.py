import os
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

CORE_DIR = Path(__file__).resolve().parents[1] / "core"

sys.path.insert(0, str(CORE_DIR))

import legion as L
import providers
from clients import activate as launch_session


def do(op, **kw):
    return L.action(dict(v=1, op=op, **kw))


def add(model, kind="codebuddy", **kw):
    endpoint = kw.pop("endpoint", None)
    if endpoint is None:
        endpoint = (
            "/fake/" + kind if kind in L.clients.TOOLS else "https://api.example.com/v1"
        )
    x = do("add", kind=kind, model=model, endpoint=endpoint, **kw)
    assert not x["enabled"]
    do("edit", id=x["id"], enabled=True)
    return x["id"]


def pre(text="任务", **kw):
    return do("preview", prompt=text, **kw)["ticket"]


def run(ticket):
    return do("run", ticket=ticket)


class RegressionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="reg_")
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for p in [
            mock.patch.dict(
                os.environ,
                LEGION_HOME=str(self.base),
                TMPDIR=str(self.base),
            ),
            mock.patch.object(L.clients, "executable", side_effect=lambda k, p: p),
            mock.patch.object(L.clients, "activate"),
            mock.patch.object(L.clients, "scan", return_value=[]),
            mock.patch.object(L.clients, "confirm", return_value=False),
            mock.patch.object(L.quota, "cached", return_value="未知"),
            mock.patch.object(L.quota, "read_agy", return_value=("未知", None)),
            mock.patch.object(providers, "vault_put"),
            mock.patch.object(providers, "vault_get", return_value="synthetic-key"),
            mock.patch.object(providers, "vault_delete"),
            mock.patch.object(providers, "discover", return_value=[]),
        ]:
            p.start()
            self.addCleanup(p.stop)

        self.fake_complete = mock.patch.object(
            providers,
            "complete",
            return_value={"answer": "接口回执", "served": ""},
        )
        self.complete = self.fake_complete.start()
        self.addCleanup(self.fake_complete.stop)

        self.fake_call = mock.patch.object(
            L.clients,
            "call",
            return_value={"answer": "回执"},
        )
        self.call = self.fake_call.start()
        self.addCleanup(self.fake_call.stop)

        self.assertEqual(do("state")["members"], [])
        self.main = add("gpt-6", "codex")
        do("select", role="lead", id=self.main, leadMode="cli")
        self.one = add("x/deepseek-v4")
        self.two = add("k/kimi-k3")
        self.three = add("q/qwen-3")

    def _run_two_concurrent(self, t1, t2):
        entered = []
        lock = threading.Lock()
        first_entered = threading.Event()
        release = threading.Event()

        def wait_call(kind, endpoint, model, msg, stopping):
            with lock:
                entered.append(model)
                if len(entered) == 1:
                    first_entered.set()
                elif len(entered) >= 2:
                    release.set()
            release.wait(1.5)
            return {"answer": f"结果:{model}", "served": model.split("/")[-1]}

        self.call.side_effect = wait_call
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(run, t1)
            self.assertTrue(first_entered.wait(1.5))
            f2 = pool.submit(run, t2)
            try:
                r2 = f2.result(timeout=1.5)
            finally:
                release.set()
            r1 = f1.result(timeout=1.5)
        return r1, r2, entered

    def test_concurrent_blind_different_reviewers_allowed(self):
        t1 = pre("同一份盲审方案", kind="blind", author="deepseek", member=self.two)
        t2 = pre("同一份盲审方案", kind="blind", author="deepseek", member=self.three)
        r1, r2, entered = self._run_two_concurrent(t1, t2)
        self.assertEqual(r1["answer"], "结果:k/kimi-k3")
        self.assertEqual(r2["answer"], "结果:q/qwen-3")
        self.assertEqual(set(entered), {"k/kimi-k3", "q/qwen-3"})
        jobs = do("state")["jobs"]
        self.assertEqual(len(jobs), 2)
        self.assertTrue(all(j["status"] == "异构未核实" and j["served"] for j in jobs))

    def test_concurrent_critic_different_reviewers_allowed(self):
        t1 = pre("同一份挑刺方案", kind="critic", author="deepseek", member=self.two)
        t2 = pre("同一份挑刺方案", kind="critic", author="deepseek", member=self.three)
        r1, r2, entered = self._run_two_concurrent(t1, t2)
        self.assertEqual(r1["answer"], "结果:k/kimi-k3")
        self.assertEqual(r2["answer"], "结果:q/qwen-3")
        self.assertEqual(set(entered), {"k/kimi-k3", "q/qwen-3"})
        jobs = do("state")["jobs"]
        self.assertEqual(len(jobs), 2)
        self.assertTrue(all(j["status"] == "异构未核实" and j["served"] for j in jobs))

    def test_concurrent_same_reviewer_rejected(self):
        for kind in ("blind", "critic"):
            with self.subTest(kind=kind):
                started = threading.Event()
                release = threading.Event()

                def hold_call(k, endpoint, model, msg, stopping):
                    started.set()
                    release.wait(1.5)
                    return {"answer": f"首单:{model}", "served": model.split("/")[-1]}

                self.call.side_effect = hold_call
                prompt = f"同目标并发防重-{kind}"
                t1 = pre(prompt, kind=kind, author="deepseek", member=self.two)
                t2 = pre(prompt, kind=kind, author="deepseek", member=self.two)
                with ThreadPoolExecutor(max_workers=2) as pool:
                    f1 = pool.submit(run, t1)
                    self.assertTrue(started.wait(1.5))
                    try:
                        with self.assertRaises(ValueError):
                            run(t2)
                    finally:
                        release.set()
                    self.assertEqual(f1.result(timeout=1.5)["answer"], "首单:k/kimi-k3")

    def test_concurrent_work_dedup_preserved(self):
        started = threading.Event()
        release = threading.Event()

        def hold_call(k, endpoint, model, msg, stopping):
            started.set()
            release.wait(1.5)
            return {"answer": "普通完成"}

        self.call.side_effect = hold_call
        t1 = pre("普通work并发防重", kind="work", member=self.one)
        t2 = pre("普通work并发防重", kind="work", member=self.two)
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(run, t1)
            self.assertTrue(started.wait(1.5))
            try:
                with self.assertRaises(ValueError):
                    run(t2)
            finally:
                release.set()
            self.assertEqual(f1.result(timeout=1.5)["answer"], "普通完成")
        self.assertEqual(self.call.call_count, 1)

    def test_prefer_same_member_same_days_no_extension(self):
        do("select", role="prefer", id=self.one)
        base = time.time()
        now = [base]
        with mock.patch.object(time, "time", side_effect=lambda: now[0]):
            do("select", role="prefer", id=self.two, days=3)
            s1 = do("state")
            self.assertEqual(s1["prefer"], self.two)
            self.assertEqual(s1["days"], 3)
            until1 = s1["until"]
            self.assertAlmostEqual(until1, base + 3 * 86400, places=3)

            now[0] = base + 43200
            do("select", role="prefer", id=self.two, days=3)
            s2 = do("state")
            self.assertEqual(s2["prefer"], self.two)
            self.assertEqual(s2["days"], 3)
            self.assertEqual(s2["until"], until1)

            now[0] = until1 + 60
            s3 = do("state")
            self.assertEqual(s3["prefer"], self.one)
            self.assertEqual(s3["days"], 0)
            self.assertEqual(s3["until"], 0)

    def test_prefer_same_member_same_days_no_prior_and_diff_change(self):
        self.assertEqual(do("state")["prefer"], "")
        base = time.time()
        now = [base]
        with mock.patch.object(time, "time", side_effect=lambda: now[0]):
            do("select", role="prefer", id=self.two, days=1)
            until1 = do("state")["until"]

            now[0] = base + 3600
            do("select", role="prefer", id=self.two, days=1)
            self.assertEqual(do("state")["until"], until1)

            now[0] = until1 + 10
            s_exp = do("state")
            self.assertEqual(s_exp["prefer"], "")
            self.assertEqual(s_exp["days"], 0)
            self.assertEqual(s_exp["until"], 0)

            do("select", role="prefer", id=self.two, days=1)
            until2 = do("state")["until"]
            self.assertGreater(until2, now[0])

            now[0] += 3600
            do("select", role="prefer", id=self.one, days=1)
            s_diff_m = do("state")
            self.assertEqual(s_diff_m["prefer"], self.one)
            self.assertGreater(s_diff_m["until"], until2)

            now[0] += 3600
            do("select", role="prefer", id=self.one, days=3)
            s_diff_d = do("state")
            self.assertEqual(s_diff_d["days"], 3)
            self.assertGreater(s_diff_d["until"], s_diff_m["until"] + 86400)

    def test_over_100k_tail_marker_recoverable_from_history(self):
        tail_mark = "TAIL_MARK_END_999"
        long_answer = "HEAD_MARK_START_001\n" + ("中" * 105000) + f"\n{tail_mark}"
        self.assertGreater(len(long_answer), 100000)
        self.call.return_value = {"answer": long_answer}
        t = pre("超长文本历史保留", member=self.one)
        res = run(t)
        self.assertIn(tail_mark, res["answer"])
        jobs = do("state")["jobs"]
        self.assertEqual(len(jobs), 1)
        hist = jobs[0]
        self.assertEqual(hist["id"], res["id"])
        self.assertEqual(hist["status"], "已完成")
        self.assertTrue(
            tail_mark in hist["answer"],
            f"历史回执(长度={len(hist['answer'])})未保留结尾标记，末尾片段: {hist['answer'][-80:]!r}",
        )

    def test_unknown_served_empty_on_blind_and_critic_not_verified(self):
        oai_blind = add("k/kimi-k3", "openai", endpoint="https://api-b.example.com/v1")
        oai_critic = add(
            "c/claude-4", "openai", endpoint="https://api-c.example.com/v1"
        )
        for label, kind, member, is_cli in [
            ("openai_blind", "blind", oai_blind, False),
            ("openai_critic", "critic", oai_critic, False),
            ("cli_blind", "blind", self.two, True),
        ]:
            with self.subTest(case=label):
                self.assertFalse(L.by(do("state"), "members", member)["verified"])
                if is_cli:
                    self.call.return_value = {"answer": "CLI盲审", "served": ""}
                else:
                    self.complete.return_value = {"answer": "API审稿", "served": ""}
                t = pre(
                    f"未知served-{label}", kind=kind, author="deepseek", member=member
                )
                self.assertEqual(run(t)["status"], "异构未核实")
                self.assertEqual(do("state")["jobs"][0]["status"], "异构未核实")
                self.assertFalse(L.by(do("state"), "members", member)["verified"])

    def test_unknown_served_unrecognized_family_and_positive_control(self):
        oai = add("k/kimi-k3", "openai", endpoint="https://api.example.com/v1")
        self.complete.return_value = {
            "answer": "未知家族结果",
            "served": "custom-unknown-proxy-v1",
        }
        t_bad = pre("未知家族模型", kind="blind", author="deepseek", member=oai)
        with self.assertRaises(ValueError):
            run(t_bad)
        s_after_bad = do("state")
        self.assertEqual(s_after_bad["jobs"][0]["status"], "待核查")
        self.assertFalse(L.by(s_after_bad, "members", oai)["verified"])

        self.complete.return_value = {"answer": "确认异构结果", "served": "kimi-k3"}
        t_ok = pre("确认异构模型", kind="critic", author="deepseek", member=oai)
        res = run(t_ok)
        self.assertEqual(res["served"], "kimi-k3")
        s_after_ok = do("state")
        self.assertEqual(
            s_after_ok["jobs"][0]["status"], "异构未核实"
        )  # 主导缺少实际回执
        self.assertTrue(L.by(s_after_ok, "members", oai)["verified"])

    def test_same_text_work_explicit_parallel_and_guard(self):
        t1 = pre("同文", member=self.one, parallel=True)
        t2 = pre("同文", member=self.two, parallel=True)
        r1, r2, entered = self._run_two_concurrent(t1, t2)
        self.assertEqual(len(entered), 2)
        self.assertEqual({r1["status"], r2["status"]}, {"已完成"})

    def test_same_output_rejected_even_for_two_reviewers(self):
        opts = dict(
            kind="blind", author="human", folder=str(self.base), output="共享.md"
        )
        other = pre("同文", member=self.two, **opts)

        def overlap(*args):
            with self.assertRaisesRegex(ValueError, "另一工单"):
                run(other)
            return {"answer": "一"}

        self.call.side_effect = overlap
        run(pre("同文", member=self.one, **opts))
        self.assertEqual((self.base / "共享.md").read_text(), "一")
        self.assertEqual(self.call.call_count, 1)

    def test_switch_binding(self):
        with L.store() as d:
            old = d["leadLaunch"]
        do("select", role="lead", id=self.two)
        self.assertEqual(L.clients.activate.call_args.args[2], "k/kimi-k3")
        self.assertNotIn("leadLaunch", do("state"))
        with mock.patch.dict(
            os.environ, LEGION_LAUNCH=old, CODEBUDDY_SESSION_ID="demo"
        ):
            with self.assertRaisesRegex(ValueError, "未绑定"):
                do("dispatch", prompt="被拒")
        self.call.assert_not_called()

    def test_unknown_and_same_family_exclusion(self):
        m = add("other/gpt-6")
        for k in ["blind", "critic"]:
            for mid, author in [
                (m, "human"),
                (self.one, "deepseek"),
                (self.one, "unknown"),
            ]:
                with self.assertRaises(ValueError):
                    pre(kind=k, member=mid, author=author)
        self.call.assert_not_called()

    def test_model_passed_to_cli(self):
        from unittest.mock import patch
        import subprocess
        import shlex

        for tool, model in [
            ("codebuddy", "workbuddy/kimi-k3-1"),
            ("agy", "gemini-4-neon-high"),
            ("codex", "gpt-6"),
            ("claude", "claude-sonnet"),
        ]:
            path = str(self.base / ("命令 有空格 " + tool))
            with (
                patch.object(L.clients, "WIN", False),
                patch.object(L.clients, "discover", return_value=[model]),
                patch.object(subprocess, "run") as start,
            ):
                scripts = []

                def simulate(cmd, **kwargs):
                    file = Path(cmd[-1])
                    scripts.append(file.read_text())
                    (file.parent / "started").write_text(str(os.getpid()))

                start.side_effect = simulate
                with (
                    patch.object(L.clients.time, "sleep"),
                    patch.object(L.clients.os, "kill"),
                ):
                    launch_session(tool, path, model, "test-session")
                command = Path(start.call_args.args[0][-1])
                self.assertFalse(command.exists())
                text = scripts[0]
                self.assertIn("unset CODEX_THREAD_ID", text)
                self.assertIn("LEGION_LAUNCH=test-session", text)
                expected = "custom-local:" + model if tool == "codebuddy" else model
                cmd = shlex.split(text.splitlines()[-1])
                self.assertEqual(cmd[:4], ["exec", path, "--model", expected])
                folder = Path(shlex.split(text.splitlines()[1])[1])
                self.assertEqual(folder.parent, self.base.resolve())
                if tool in ("claude", "codebuddy"):
                    self.assertEqual(cmd[4], "--append-system-prompt")
                    self.assertIn("guidance", cmd[5])
                    self.assertIn("legion.py", cmd[5])
                else:
                    self.assertEqual(len(cmd), 4)
                    self.assertIn("guidance", (folder / "AGENTS.md").read_text())
                    if tool == "agy":
                        self.assertTrue((folder / "GEMINI.md").is_file())
            with (
                patch.object(L.clients, "WIN", True),
                patch.object(L.clients, "discover", return_value=[model]),
                patch.object(subprocess, "CREATE_NEW_CONSOLE", 16, create=True),
                patch.object(subprocess, "Popen") as launch,
            ):
                launch.return_value.wait.side_effect = subprocess.TimeoutExpired(
                    "test", 0.35
                )
                launch_session(tool, path, model, "test-session")
                args = launch.call_args.args[0]
                self.assertEqual(args[:3], [path, "--model", expected])
                folder = launch.call_args.kwargs["cwd"]
                boot = args[-1] if tool in ("claude", "codebuddy") else (folder / "AGENTS.md").read_text()
                self.assertIn("legion.py", boot)
                self.assertIn("guidance", boot)
                self.assertEqual(
                    launch.call_args.kwargs["env"]["LEGION_LAUNCH"], "test-session"
                )
                self.assertNotIn("LEGION_LAUNCH", L.clients.environment())

    def test_alias_dedup(self):
        with self.assertRaises(ValueError):
            add("custom-local:k/kimi-k3")
        self.assertEqual(len(do("state")["members"]), 4)

    def test_launch_error_preserves_session(self):
        with L.store() as d:
            old = d["leadLaunch"]
        L.clients.activate.side_effect = ValueError("早退")
        with self.assertRaises(ValueError):
            do("select", role="lead", id=self.one)
        with L.store() as d:
            self.assertEqual(old, d["leadLaunch"])
            self.assertEqual(d["lead"], self.main)

    def test_receipt_independent_of_verification(self):
        run(pre("初单", member=self.one))
        answer = run(pre("独立审稿", kind="critic", author="human", member=self.one))
        self.assertEqual(answer["status"], "异构未核实")
        m = L.by(do("state"), "members", self.one)
        self.assertTrue(m["hasReply"])
        self.assertFalse(m["verified"])
        self.assertEqual(len(do("state")["jobs"]), 2)

    def test_delayed_mac_exit(self):
        with (
            mock.patch.object(L.clients, "WIN", False),
            mock.patch.object(L.clients, "discover", return_value=[]),
            mock.patch.object(L.clients.subprocess, "run") as start,
            mock.patch.object(L.clients.time, "sleep"),
            mock.patch.object(
                L.clients.os, "kill", side_effect=[None] * 8 + [ProcessLookupError()]
            ),
        ):

            def receipt(cmd, **kwargs):
                (Path(cmd[-1]).parent / "started").write_text("55555")

            start.side_effect = receipt
            with self.assertRaises(ProcessLookupError):
                launch_session("agy", "/fake/agy", "gemini-4", "binding")
            self.assertFalse(Path(start.call_args.args[0][-1]).exists())
