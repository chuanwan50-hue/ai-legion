"""Configuration contract. No calls to installed tools or account services."""

import json, os, sys, tempfile, sqlite3, unittest, time
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import legion as L


def do(op, **kwargs):
    return L.action(dict(v=1, op=op, **kwargs))


class Setup(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.path = str(self.root / "codebuddy")
        Path(self.path).touch(mode=0o700)
        self.tools = [dict(kind="codebuddy", path=self.path, name="CodeBuddy")]
        self.models = ["workbuddy/deepseek-v4", "workbuddy/glm-5", "workbuddy/kimi-k3"]
        for ctx in [
            patch.dict(os.environ, LEGION_HOME=t.name, HOME=t.name),
            patch.object(L.clients, "paths", return_value=[self.root]),
            patch.object(L.clients, "scan", return_value=self.tools),
            patch.object(L.clients, "discover", return_value=self.models),
            patch.object(L.clients, "activate"),
            patch.object(
                L.clients, "call", return_value={"answer": "LEGION_OK", "served": ""}
            ),
        ]:
            ctx.start()
            self.addCleanup(ctx.stop)

    def test_two_clicks(self):
        self.models.append(self.models[0])
        p = do("plan")
        self.assertEqual(len(p["items"]), 3)
        self.assertEqual(len(set(p["pick"])), 3)
        self.assertTrue(all(i["platform"] == "巴迪" for i in p["items"]))
        self.assertEqual(do("state")["members"], [])
        do("save_plan", token=p["token"])
        self.assertTrue(do("settings")["draft"])
        L.clients.call.assert_not_called()
        p = do("plan", mode="draft")
        do("apply_plan", token=p["token"])
        s = do("state")
        self.assertEqual(len(s["sources"]), 1)
        self.assertEqual(L.clients.call.call_count, 3)
        self.assertEqual(len(set(do("settings")["active"])), 3)
        self.assertRaises(ValueError, do, "apply_plan", token=p["token"])

    def test_stop(self):
        self.models[1:] = []
        p = do("plan")
        self.assertIn("自查", p["summary"])
        self.assertIn("河狸工坊最多发起 1 次短测试", p["summary"])
        do("apply_plan", token=p["token"])
        self.assertEqual(L.clients.call.call_count, 1)
        old = do("settings")["active"]
        t = do("preview", prompt="hello")
        do("pause", paused=True)
        self.assertRaises(ValueError, do, "run", ticket=t["ticket"])
        self.assertRaises(ValueError, do, "preview", prompt="hello")
        self.assertRaises(ValueError, do, "select", role="lead", id=old[0])
        do("pause", paused=False)
        self.assertEqual(old, do("settings")["active"])
        self.assertRaises(
            ValueError, do, "preview", kind="critic", author="human", prompt="test"
        )
        self.assertEqual(L.clients.call.call_count, 1)

    def test_stop_inflight(self):
        def stop(*a, **kw):
            do("pause", paused=True)
            return dict(answer="LEGION_OK")

        L.clients.call.side_effect = stop
        self.assertRaises(ValueError, do, "apply_plan", token=do("plan")["token"])
        self.assertEqual(L.clients.call.call_count, 1)
        L.clients.activate.assert_not_called()
        self.assertEqual(do("state")["members"], [])

    def test_rules(self):
        a = do("settings")
        p = do("plan")
        self.assertEqual((len(a["groups"]), len(a["features"])), (7, 6))
        key = a["groups"][1]["id"]
        do("rule", id=key, text="交付时加上本次范围", rev=a["rev"])
        self.assertRaises(ValueError, do, "apply_plan", token=p["token"])
        self.assertRaises(ValueError, do, "rule", id=key, text="旧", rev=a["rev"])
        b = do("settings")
        self.assertIn("本次范围", b["groups"][1]["text"])
        do("rule", id="*", reset=True, rev=b["rev"])
        self.assertEqual(do("settings")["groups"], a["groups"])

    def test_no_tools(self):
        self.tools.clear()
        p = do("plan")
        self.assertEqual(p["pick"], ["", "", ""])
        self.assertRaises(ValueError, do, "apply_plan", token=p["token"])
        L.clients.call.assert_not_called()

    def test_failed_activation(self):
        L.clients.activate.side_effect = OSError()
        self.assertRaises(ValueError, do, "apply_plan", token=do("plan")["token"])
        self.assertEqual(do("state")["members"], [])

    def test_partial(self):
        L.clients.call.side_effect = [dict(answer="LEGION_OK"), TimeoutError()]
        self.assertRaises(ValueError, do, "apply_plan", token=do("plan")["token"])
        self.assertEqual(do("state")["members"], [])
        self.assertEqual(L.clients.call.call_count, 2)
        self.assertIn("待核查", do("settings")["notice"])

    def test_manual(self):
        p = do("plan")
        ids = p["pick"][:]
        ids[2] = ids[1]
        q = do("quote", token=p["token"], pick=ids, locked=[False, False, True])
        self.assertRaises(ValueError, do, "apply_plan", token=p["token"])
        do("apply_plan", token=q["token"])
        self.assertEqual(L.clients.call.call_count, 2)
        self.assertEqual(do("plan")["pick"][2], ids[2])

    def test_migrate(self):
        do("state")
        with sqlite3.connect(self.root / "legion.sqlite3") as db:
            db.execute("pragma user_version=1")
        do("settings")
        with sqlite3.connect(self.root / "legion.sqlite3") as db:
            self.assertEqual(db.execute("pragma user_version").fetchone()[0], 3)
        self.assertTrue(list(self.root.glob("*.backup")))

    def test_cross_account_and_same_model(self):
        import providers

        with patch.object(providers, "vault_put"):
            for key in ("fake-one", "fake-two"):
                do(
                    "add",
                    kind="openai",
                    endpoint="https://example.com/v1",
                    model="qwen-plus",
                    key=key,
                )
        rows = [x for x in do("plan")["items"] if x["platform"] == "千问"]
        self.assertEqual(len(set(x["id"] for x in rows)), 2)
        self.assertEqual(len(set(x["source"] for x in rows)), 2)
        self.assertNotIn("fake-one", json.dumps(do("state")))

    def test_replay_parallel(self):
        import concurrent.futures

        token = do("plan")["token"]

        def submit(i):
            try:
                do("apply_plan", token=token)
                return 1
            except ValueError:
                return 0

        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            self.assertEqual(sum(pool.map(submit, range(4))), 1)
        self.assertEqual(L.clients.call.call_count, 3)
        self.assertEqual(L.clients.activate.call_count, 1)

    def test_real_reader_closed_and_alias(self):
        import setup_flow

        path = self.root / ".codebuddy/models.json"
        path.parent.mkdir()
        path.write_text(
            json.dumps(
                dict(
                    models=[
                        dict(id=x, enabled=i != 1) for i, x in enumerate(self.models)
                    ]
                )
            )
        )
        self.models.extend(["custom-local:workbuddy/deepseek-v4", "qwen/qwen-3"])
        with patch.object(setup_flow.Path, "home", return_value=self.root):
            p = do("plan")
            self.assertEqual(len(p["items"]), 4)
            closed = [i for i in p["items"] if not i["selectable"]]
            self.assertEqual(len(closed), 1)
            self.assertNotIn(closed[0]["id"], p["pick"])
            path.write_text('{"models":[]}')
            self.assertRaises(ValueError, do, "apply_plan", token=p["token"])
            L.clients.call.assert_not_called()

    def test_foreign_roles_expiry(self):
        a = do("plan")
        self.assertRaises(
            ValueError,
            do,
            "quote",
            token=a["token"],
            pick=["outsider"] * 3,
            locked=[True] * 3,
        )
        with patch("time.time", return_value=time.time() + 301):
            self.assertRaises(ValueError, do, "apply_plan", token=a["token"])
        L.clients.call.assert_not_called()

    def test_preview_invalidated_after_apply(self):
        do("apply_plan", token=do("plan")["token"])
        t = do("preview", prompt="已授权旧单")
        do("apply_plan", token=do("plan")["token"])
        self.assertRaises(ValueError, do, "run", ticket=t["ticket"])

    def test_no_leak_to_critic(self):
        do("apply_plan", token=do("plan")["token"])
        a = do("settings")
        do("rule", id="review", text="独立审稿不能泄露这个观点", rev=a["rev"])
        t = do("preview", kind="review", prompt="材料")
        do("run", ticket=t["ticket"])
        self.assertIn("不能泄露", L.clients.call.call_args.args[3])
        t = do("preview", kind="critic", author="human", prompt="原始材料")
        do("run", ticket=t["ticket"])
        self.assertNotIn("不能泄露", L.clients.call.call_args.args[3])
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="critic",
            author="kimi,glm,deepseek",
            prompt="材料",
        )

    def test_await_resolution(self):
        L.clients.call.side_effect = TimeoutError()
        self.assertRaises(ValueError, do, "apply_plan", token=do("plan")["token"])
        self.assertRaises(ValueError, do, "apply_plan", token=do("plan")["token"])
        self.assertEqual(L.clients.call.call_count, 1)
        j = do("state")["jobs"][0]
        self.assertEqual(j["status"], "待核查")
        do("resolve", id=j["id"])
        L.clients.call.side_effect = None
        do("apply_plan", token=do("plan")["token"])

    def test_error_no_auto_swap(self):
        do("apply_plan", token=do("plan")["token"])
        old = do("settings")["active"]
        t = do("preview", prompt="失效")
        L.clients.call.side_effect = TimeoutError()
        self.assertRaises(ValueError, do, "run", ticket=t["ticket"])
        self.assertRaises(ValueError, do, "preview", prompt="已失效")
        self.assertIn(
            "本单临时切换", do("preview", prompt="手选", member=old[2])["summary"]
        )
        self.assertEqual(old, do("settings")["active"])

    def test_unavailable_does_not_omit_other_sources(self):
        import providers

        do("add", kind="ollama", model="qwen2", endpoint="http://127.0.0.1:11434")
        with patch.object(providers, "discover", side_effect=TimeoutError()) as network:
            do("plan")
            network.assert_not_called()
            p = do("plan", online=True)
            self.assertEqual(network.call_count, 1)
            self.assertIn("读取失败", str(p["notes"]))
            self.assertTrue(all(p["pick"]))

    def test_lead_cannot_change_policies(self):
        a = do("settings")
        with patch.dict(os.environ, LEGION_LAUNCH="test"):
            self.assertRaises(
                ValueError, do, "rule", id="work", text="越权", rev=a["rev"]
            )
            self.assertRaises(ValueError, do, "pause", paused=False)
            self.assertRaises(ValueError, do, "guidance")
        self.assertEqual(len(do("guidance")["groups"]), 7)

    def test_changes_do_not_escape(self):
        self.models[:] = ["workbuddy/glm-5", "workbuddy/kimi-k3"]
        p = do("plan")
        self.assertEqual(len(set(p["pick"])), 2)
        self.assertEqual(p["pick"][0], p["pick"][1])
        do("apply_plan", token=p["token"])
        previous = do("settings")["active"]
        L.clients.call.side_effect = TimeoutError()
        self.assertRaises(ValueError, do, "apply_plan", token=do("plan")["token"])
        self.assertEqual(do("settings")["active"], previous)

    def test_paused_during_binding(self):
        L.clients.activate.side_effect = lambda *args: do("pause", paused=True)
        self.assertRaises(ValueError, do, "apply_plan", token=do("plan")["token"])
        self.assertEqual(do("state")["members"], [])
        self.assertTrue(do("state")["paused"])
