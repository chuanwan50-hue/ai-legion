"""Real local HTTP server and separate core processes, no external services."""

import json, sys, tempfile, threading, os, unittest, subprocess
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def response(self, obj, ack=False):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        if ack:
            self.send_header("X-Request-Id", "local-4298")
            self.send_header("X-Legion-Accepted-Model", "qwen:mini")
        self.end_headers()
        if ack:
            self.wfile.flush()
            self.server.release.wait(6)
        self.wfile.write(json.dumps(obj).encode())

    def do_GET(self):
        if self.path == "/api/tags":
            self.response({"models": [{"name": "qwen:mini"}]})
        elif self.path == "/v1/models":
            self.response({"data": [{"id": "glm-5"}, {"id": "kimi-k3"}]})
        else:
            self.send_error(404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append(body["model"])
        if self.path == "/v1/chat/completions":
            self.server.barrier.wait(6)
            self.response(
                {
                    "model": body["model"],
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": body["model"] + " 好",
                            }
                        }
                    ],
                }
            )
        elif self.path == "/api/chat":
            self.response(
                {"model": body["model"], "message": {"content": "本地回执"}},
                ack=hasattr(self.server, "release"),
            )
        else:
            self.send_error(404)


class Integration(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(prefix="联调 有空格")
        self.addCleanup(d.cleanup)
        self.folder = Path(d.name)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.seen = []
        self.server.barrier = threading.Barrier(2)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = "http://127.0.0.1:" + str(self.server.server_port)
        self.env = dict(
            os.environ, LEGION_HOME=d.name, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1"
        )

    def start(self, op, **kwargs):
        cmd = (
            [os.environ["LEGION_TEST_BIN"]]
            if os.getenv("LEGION_TEST_BIN")
            else [
                sys.executable,
                "-IB",
                str(Path(__file__).resolve().parents[1] / "core/legion.py"),
            ]
        )
        p = subprocess.Popen(
            cmd,
            env=self.env,
            cwd=self.folder,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        p.stdin.write(json.dumps(dict(v=1, op=op, **kwargs)).encode())
        p.stdin.close()
        return p

    def finish(self, p, expected=True):
        p.wait(18)
        with p.stdout, p.stderr:
            result = json.loads(p.stdout.read().decode("utf-8-sig"))
        self.assertEqual(result["ok"], expected, result.get("error"))
        return result.get("data")

    def req(self, op, **kw):
        return self.finish(self.start(op, **kw))

    def test_loop(self):
        self.assertFalse(self.req("state")["members"])
        spec = dict(kind="openai", endpoint=self.url + "/v1")
        models = self.req("discover", **spec)["models"]
        self.assertEqual(set(models), {"glm-5", "kimi-k3"})
        loc = dict(kind="ollama", endpoint=self.url)
        self.assertIn("qwen:mini", self.req("discover", **loc)["models"])
        l = (
            self.req(
                "add", kind="codex", model="gpt", endpoint=self.env["LEGION_TEST_CODEX"]
            )
            if os.getenv("LEGION_TEST_CODEX")
            else None
        )
        if not l:
            if os.name == "nt":
                self.skipTest("请设置 LEGION_TEST_CODEX 指向测试用命令")
            exe = self.folder / "codex"
            exe.write_text("#!/bin/sh\nexit 0\n")
            exe.chmod(0o700)
            l = self.req("add", kind="codex", model="gpt", endpoint=str(exe))
        self.req("edit", id=l["id"], enabled=True)
        # Do not open a desktop application during hermetic tests.
        import sqlite3

        with sqlite3.connect(self.folder / "legion.sqlite3") as db:
            row = json.loads(db.execute("select body from team").fetchone()[0])
            row["lead"] = l["id"]
            db.execute("update team set body=?", (json.dumps(row),))
        tickets = []
        for name in models:
            m = self.req("add", model=name, **spec)
            self.assertNotIn("lead", m["caps"])
            self.req("edit", id=m["id"], enabled=True)
        api = [m for m in self.req("state")["members"] if m["id"] != l["id"]]
        for m in api:
            tickets.append(
                self.req("preview", member=m["id"], prompt=m["name"])["ticket"]
            )
        self.assertEqual(self.server.seen, [])
        jobs = [self.start("run", ticket=t) for t in tickets]
        self.assertEqual(
            {self.finish(p)["answer"] for p in jobs}, {x + " 好" for x in models}
        )
        self.finish(self.start("run", ticket=tickets[0]), False)
        self.assertEqual(sorted(self.server.seen), sorted(models))
        x = self.req("add", model="qwen:mini", **loc)
        self.req("edit", id=x["id"], enabled=True)
        t = self.req("preview", member=x["id"], prompt="你好")
        self.assertEqual(self.req("run", ticket=t["ticket"])["answer"], "本地回执")
        self.assertNotIn("takenAt", self.req("state")["jobs"][0])
        self.server.release = threading.Event()
        ticket = self.req("preview", member=x["id"], prompt="核对接单")["ticket"]
        job = self.start("run", ticket=ticket)
        try:
            import time

            for _ in range(30):
                row = self.req("state")["jobs"][0]
                if row["id"] == ticket and row["phase"] == "已接单":
                    break
                time.sleep(0.04)
            self.assertEqual(row["phase"], "已接单")
            self.assertEqual(row["acceptanceRef"], "local-4298")
            self.assertEqual(row["served"], "qwen:mini")
            self.assertNotIn("receivedAt", row)
        finally:
            self.server.release.set()
            self.finish(job)
        row = self.req("state")["jobs"][0]
        self.assertEqual(row["phase"], "待验收")
        self.assertLessEqual(row["takenAt"], row["receivedAt"])
