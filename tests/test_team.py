import unittest, tempfile, os, sys, time, threading, sqlite3
from unittest import mock
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import legion as L


def do(op, **kw):
    return L.action(dict(v=1, op=op, **kw))


def add(model, kind="codebuddy", **kw):
    x = do("add", kind=kind, model=model, endpoint="/fake/" + kind, **kw)
    assert not x["enabled"]
    do("edit", id=x["id"], enabled=True)
    return x["id"]


def pre(text="任务", **kw):
    return do("preview", prompt=text, **kw)["ticket"]


def run(ticket):
    return do("run", ticket=ticket)


class Team(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(prefix="测试 目录")
        self.addCleanup(self.t.cleanup)
        self.base = Path(self.t.name)
        for p in [
            mock.patch.dict(os.environ, LEGION_HOME=self.t.name),
            mock.patch.object(L.clients, "executable", side_effect=lambda k, p: p),
            mock.patch.object(L.clients, "activate"),
            mock.patch.object(L.clients, "scan", return_value=[]),
            mock.patch.object(L.quota, "cached", return_value="未知"),
        ]:
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(do("state")["members"], [])
        self.main = add("gpt-6", "codex")
        do("select", role="lead", id=self.main, leadMode="cli")
        self.one = add("x/deepseek-v4")
        self.two = add("k/kimi-k3")
        self.s = L.by(do("state"), "members", self.one)["source"]
        self.fake = mock.patch.object(
            L.clients, "call", return_value={"answer": "回执"}
        )
        self.call = self.fake.start()
        self.addCleanup(self.fake.stop)

    def test_start(self):
        self.assertEqual(len(do("state")["sources"]), 2)
        with self.assertRaises(ValueError):
            add("x/deepseek-v4")
        self.assertNotEqual(add("x/deepseek-v4", "agy"), self.one)
        with self.assertRaises(ValueError):
            do("limit", id=self.s, limit=0)

    def test_expiry(self):
        do("select", role="prefer", id=self.one)
        do("select", role="prefer", id=self.two, days=1)
        self.assertEqual(do("state")["prefer"], self.two)
        with mock.patch.object(time, "time", return_value=time.time() + 87000):
            self.assertEqual(do("state")["prefer"], self.one)

    def test_missing(self):
        do("select", role="prefer", id=self.one)
        do("select", role="prefer", id=self.two, days=3)
        do("remove", id=self.one)
        with mock.patch.object(time, "time", return_value=time.time() + 4 * 86400):
            self.assertEqual(do("state")["prefer"], "")

    def test_lead_removed(self):
        do("edit", id=self.main, enabled=False)
        self.assertFalse(do("state")["lead"])
        with self.assertRaises(ValueError):
            pre()

    def test_switch_fails(self):
        L.clients.activate.side_effect = OSError()
        with self.assertRaises(ValueError):
            do("select", role="lead", id=self.two)
        self.assertEqual(do("state")["lead"], self.main)

    def test_exclude(self):
        for bad in (self.main, self.one, add("another/gpt-9"), add("mystery")):
            with self.assertRaises(ValueError):
                pre(kind="blind", member=bad, author="deepseek")
        with self.assertRaises(ValueError):
            pre(kind="critic")
        self.assertEqual(
            do("preview", prompt="审", kind="critic", author="deepseek")["member"],
            self.two,
        )
        self.assertFalse(self.call.called)

    def test_no_request(self):
        t = pre()
        self.assertFalse(self.call.called)
        do("edit", id=self.two, enabled=False)
        with self.assertRaises(ValueError):
            run(t)
        with self.assertRaises(ValueError):
            run("no")
        self.assertFalse(self.call.called)

    def test_one_shot(self):
        t = pre()
        self.assertEqual(run(t)["answer"], "回执")
        with self.assertRaises(ValueError):
            run(t)
        self.assertEqual(self.call.call_count, 1)

    def test_no_cross(self):
        self.call.side_effect = TimeoutError()
        with self.assertRaises(ValueError):
            run(pre())
        self.assertEqual(self.call.call_count, 1)
        j = do("state")["jobs"][0]
        self.assertEqual(j["status"], "待核查")
        do("resolve", id=j["id"])
        self.assertEqual(do("state")["jobs"][0]["status"], "已核查")

    def test_simultaneous(self):
        event = threading.Event()

        def wait(*args):
            event.set()
            release.wait(5)
            return {"answer": "done"}

        release = threading.Event()
        self.call.side_effect = wait
        do("limit", id=self.s, limit=1)
        t = pre("A", member=self.one)
        with ThreadPoolExecutor() as pool:
            f = pool.submit(run, t)
            self.assertTrue(event.wait(3))
            try:
                with self.assertRaises(ValueError):
                    pre("B", member=self.two)
                with self.assertRaises(ValueError):
                    run(pre("A", member=self.main))
                do("remove", id=self.one)
                do("select", role="lead", id=self.two)
            finally:
                release.set()
            self.assertEqual(f.result()["answer"], "done")
        self.assertEqual(do("state")["jobs"][0]["member"], self.one)

    def test_files(self):
        for name in ("../bad.md", "a/b.txt", ".env", "bad.exe"):
            with self.assertRaises(ValueError):
                pre(folder=self.t.name, output=name)
        t = pre(folder=self.t.name, output="样本.md")
        run(t)
        self.assertEqual((self.base / "样本.md").read_text(), "回执")
        with self.assertRaises(ValueError):
            pre(folder=self.t.name, output="样本.md")

    def test_backup(self):
        r = do("backup")
        with sqlite3.connect(r["path"]) as c:
            self.assertEqual(c.execute("pragma integrity_check").fetchone()[0], "ok")

    def test_new_version(self):
        with sqlite3.connect(self.base / "legion.sqlite3") as c:
            c.execute("PRAGMA user_version=7")
        with self.assertRaises(ValueError):
            do("state")

    def test_no_dispatch(self):
        with mock.patch.dict(os.environ, CODEX_THREAD_ID=""):
            with self.assertRaises(ValueError):
                do("dispatch", prompt="test")
        self.call.assert_not_called()

    def test_cancel(self):
        def cancel(*args):
            j = do("state")["jobs"][0]
            do("cancel", id=j["id"])
            self.assertTrue(args[-1]())
            raise TimeoutError()

        self.call.side_effect = cancel
        with self.assertRaises(ValueError):
            run(pre())
        self.assertEqual(do("state")["jobs"][0]["status"], "待核查")

    def test_restore(self):
        snap = do("backup")
        do("remove", id=self.one)
        do("restore", id=snap["id"])
        self.assertEqual(len(do("state")["members"]), 3)
        self.assertFalse(do("state")["lead"])

    def test_output_collision(self):
        a = pre("甲", folder=self.t.name, output="a.md")
        b = pre("乙", folder=self.t.name, output="a.md")

        def check(*args):
            with self.assertRaises(ValueError):
                run(b)
            return {"answer": "first"}

        self.call.side_effect = check
        run(a)
        self.assertEqual((self.base / "a.md").read_text(), "first")

    def test_race(self):
        a = pre("甲", folder=self.t.name, output="a.md")
        (self.base / "a.md").write_text("已有内容")
        with self.assertRaises(ValueError):
            run(a)
        self.assertEqual((self.base / "a.md").read_text(), "已有内容")

    def test_withdrawn(self):
        t = pre(member=self.one)
        do("edit", id=self.one, roles=[])
        with self.assertRaises(ValueError):
            run(t)
        self.call.assert_not_called()

    def test_smart_review(self):
        do("select", role="review", id=self.one)
        with self.assertRaises(ValueError):
            pre(kind="critic", author="deepseek")
        do("select", role="review", id="")
        self.assertEqual(
            do("preview", kind="critic", prompt="abc", author="deepseek")["member"],
            self.two,
        )

    def test_quota_and_expiry(self):
        agy = add("gemini-4-carbon-high", "agy")
        sid = L.by(do("state"), "members", agy)["source"]
        with L.store() as d:
            L.by(d, "sources", sid).update(remaining=0, checked=time.time())
        with self.assertRaises(ValueError):
            pre(member=agy)
        with L.store() as d:
            L.by(d, "sources", sid)["checked"] -= 20000
        self.assertEqual(do("preview", tier="heavy", prompt="写稿")["member"], agy)
        with L.store() as d:
            L.by(d, "sources", sid).update(remaining=4, checked=time.time())
        self.assertNotEqual(do("preview", prompt="未知额度不得判作零")["member"], agy)
        self.call.assert_not_called()

    def test_key_identifier(self):
        import providers

        with (
            mock.patch.object(providers, "vault_put") as save,
            mock.patch.object(providers, "vault_delete") as delete,
        ):
            v = do(
                "add",
                kind="openai",
                endpoint="https://api.example.com/v1",
                model="qwen",
                key="synthetic-value",
            )
            providers._validate_ref(v["source"])
            save.assert_called_once_with(v["source"], "synthetic-value")
            do("remove", id=v["id"])
            delete.assert_called_once_with(v["source"])
