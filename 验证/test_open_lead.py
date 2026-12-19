"""Offline native team integration. No real clients, credentials or sockets."""
import copy
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "core" if (ROOT / "core").is_dir() else ROOT / "源码" / "core"))

import beaver_live as live
import bot_roster
import bot_session
import channel_book
import extension_bridge
import host_context as hc
import host_stdio
import legion as L
import native_hosts as nh

MODELS = {"codex": "gpt-5.4", "agy": "gemini-2.5-pro",
          "claude": "claude-sonnet-4-5", "codebuddy": "deepseek-v4.1-flash"}
SID = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
GUIDE = {"action": "guide"}
BOT = {"action": "bot_discuss", "lines": [2]}
WORK = {"action": "work", "parts": [{"slot": 0, "lines": [2]}]}
TEXT = "不选的背景\n可发：核对第二行"


class OpenLead(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(dir=ROOT)))
        self.project = str(self.root / "project")
        Path(self.project).mkdir()
        self.home = self.root / "db"
        self.enterContext(mock.patch.dict(os.environ, {
            "HOME": str(self.root), "CODEX_HOME": str(self.root), "LEGION_HOME": str(self.home),
        }, clear=True))
        self.enterContext(mock.patch.object(nh, "_detect_client", return_value=""))
        self.enterContext(mock.patch.object(channel_book, "_detect_clients", return_value=[]))
        self.enterContext(mock.patch.object(socket, "socket", side_effect=AssertionError("offline")))
        self.sent = self.enterContext(mock.patch.object(live, "send", side_effect=self.answer))
        self.enterContext(L.use_home(self.home))
        self.team = dict(kinds=list(MODELS), r=[0, 2, -1], order=[2, 1], enabled=[True]*4,
                         roles=[[True, True, False], [False, True, False],
                                [True, True, False], [False, True, False]],
                         catalog=[[v] for v in MODELS.values()], model=[[[0, 2]]*4 for _ in MODELS],
                         audits=[0]*4, flags=[True]*6, review=-1, old=0, term=0, until=0, previous=[])
        with L.store() as d:
            d.update(panelActive=copy.deepcopy(self.team), panelBook=2, rev=1)
        self.channels = {}
        for kind in ("agy", "codex", "claude"):
            view = channel_book.panel(self.home, dict(cmd="save", kind=kind, name=kind,
                base=f"https://{kind}.invalid/v1", models=[MODELS[kind]], key_env=""))
            cid = next(c["id"] for c in view["channels"] if c["name"] == kind)
            self.channels[kind] = cid
            channel_book.panel(self.home, dict(cmd="enable", channel=cid, enabled=True))
        self.servers = {}
        self.seq = 0

    @staticmethod
    def answer(route, text, jid):
        return {"text": f"合成原答 {route['model']} {jid}"}

    def register(self, host, helpers=("agy",), calls=3):
        args = dict(section="hosts", cmd="preview", client=host, model=MODELS[host],
                    project=self.project, calls=calls, hours=1, channel_ids=[self.channels[k] for k in helpers])
        preview = extension_bridge.handle(self.home, args)
        result = extension_bridge.handle(self.home, dict(args, cmd="connect", token=preview["token"]))
        self.servers[host] = host_stdio.Server(self.home, host, result["token"], self.project)
        return result["token"]

    def call(self, host, turn, text, args, *, sid=SID, bad=False, model=None):
        """Use the public team adapter. Provide a fresh recorded call for each RPC."""
        server = self.servers[host]
        self.seq += 1
        cid = f"tool-{self.seq}"
        model = model or MODELS[host]
        params = dict(name="team", arguments=args)
        if host == "codex":
            meta = dict(thread_id=sid, session_id=sid, turn_id=turn, cwd=self.project, model=model)
            params["_meta"] = {"threadId": sid, "sessionId": sid, "callId": cid,
                               "x-codex-turn-metadata": meta}
            records = [
                dict(type="session_meta", payload=dict(id=sid, cwd=self.project, source="cli")),
                dict(type="turn_context", payload=meta),
                dict(type="event_msg", payload=dict(type="user_message", message=text)),
                dict(type="response_item", payload=dict(type="function_call", name="mcp__beaver__team",
                     arguments={} if bad else args, call_id=cid)),
            ]
            path = self.root / "sessions" / "2026" / "12" / "19" / f"{sid}.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
        else:
            path = self.root / f"{sid}.jsonl"
            event = dict(session_id=sid, cwd=self.project, transcript_path=str(path))
            hc.record_prompt(self.home, host, server.grant, self.project,
                             dict(event, hook_event_name="UserPromptSubmit", prompt=text))
            event.update(tool_use_id=cid, tool_name="mcp__beaver__team", tool_input=args)
            hc.record_pretool(self.home, host, server.grant, self.project,
                              dict(event, hook_event_name="PreToolUse"))
            records = [
                dict(type="user", uuid=turn, sessionId=sid, cwd=self.project,
                     message=dict(role="user", content=text)),
                dict(type="assistant", uuid=cid, sessionId=sid, parentUuid=turn, isSidechain=bad,
                     message=dict(role="assistant", model=model, content=[
                         dict(type="tool_use", id=cid, name=event["tool_name"], input=args)])),
            ]
        path.write_text("".join(json.dumps(v)+"\n" for v in records), encoding="utf-8")
        result = server.handle_call(self.seq, params)["content"][0]["text"]
        if host == "claude":
            self.assertTrue(result.startswith("gate-"))
            self.post = dict(event, hook_event_name="PostToolUse", tool_response=result)
            ctx, clean, instance = hc.resolve_post_tool(self.home, host, server.grant, self.project, self.post)
            result = hc.dispatch_verified(self.home, server.grant, instance, ctx, clean)
        return json.loads(result) if isinstance(result, str) else result

    def open_bot(self, host):
        view = self.call(host, "open", f"打开当前{host}聊天河狸工坊 Bot", GUIDE)
        self.assertTrue(view["bot"]["pending"])
        with L.store(with_db=True) as (d, db):
            ticket = bot_session.panel(d, db, {"cmd":"windows","focus":view["bot"]["label"]})
            self.assertEqual(view["bot"]["label"], ticket["label"])
            self.assertIn(MODELS[host], ticket["lead"]["name"])
            ids = [m["id"] for m in ticket["members"]]
            self.assertTrue(ids, ticket)
            saved = bot_session.panel(d, db, dict(cmd="save", key=ticket["key"], selected=ids,
                                                   mode=2, target=""))
            self.assertTrue(saved["on"])
            return ids

    def test_both_leads_same_db_and_same_session_ids(self):
        for host in ("codex", "claude"):
            self.register(host, calls=1)
            self.open_bot(host)
        jobs = {}
        for host in ("claude", "codex"):
            view = self.call(host, "question", TEXT, GUIDE)
            self.assertTrue(view["bot"]["on"])
            self.assertIn(MODELS[host], view["bot"]["lead"]["name"])
            jobs[host], = self.call(host, "question", TEXT, BOT)
            self.assertEqual(jobs[host]["status"], "received")
            with self.assertRaises(ValueError):
                self.call(host, "question", TEXT, WORK)
            with L.store() as d:
                self.assertEqual(d["panelActive"], self.team)
                self.assertEqual(d["lead"], "")
                for k, g in d["nativeGrants"].items():
                    self.assertEqual(g["used"], int(k in jobs))
                    self.assertEqual(g["channel_ids"], [self.channels["agy"]])
        for host, other in (("codex", "claude"), ("claude", "codex")):
            view = self.call(host, "read", TEXT, GUIDE)
            self.assertFalse(view["bot"]["on"])
            self.assertEqual([j["job"] for j in view["bot"]["recent"]], [jobs[host]["id"]])
            self.assertEqual(self.call(host, "read", TEXT, dict(action="bot_read")), jobs[host])
            for args in (BOT, dict(action="bot_read", job=jobs[other]["id"]),
                         dict(action="read", job=jobs[host]["id"])):
                with self.assertRaises(ValueError):
                    self.call(host, "read", TEXT, args)
        self.assertEqual(self.sent.call_count, 2)
        for invocation in self.sent.call_args_list:
            route, message, _ = invocation.args
            self.assertEqual(route["url"], "https://agy.invalid/v1/chat/completions")
            self.assertIn("可发：核对第二行", message)
            self.assertNotIn("不选的背景", message)

    def test_global_lead_can_only_help_if_selected_and_authorized(self):
        self.register("claude", ("codex",))
        self.open_bot("claude")
        for turn in ("one", "two"):
            self.call("claude", turn, TEXT, GUIDE)
            job, = self.call("claude", turn, TEXT, BOT)
            self.assertEqual(job["model"], MODELS["codex"])
            with self.assertRaisesRegex(ValueError, "已有 Bot"):
                self.call("claude", turn, TEXT, WORK)
        with self.assertRaisesRegex(ValueError, "多份"):
            self.call("claude", "two", TEXT, dict(action="bot_read"))
        self.assertEqual(self.call("claude", "two", TEXT, dict(action="bot_read", job=job["id"])), job)
        self.call("claude", "guard", TEXT, GUIDE)
        with self.assertRaisesRegex(ValueError, "已有 Bot"):
            self.call("claude", "guard", TEXT, WORK)
        self.call("claude", "off", "关闭 Bot 模式", GUIDE)
        self.call("claude", "three", TEXT, GUIDE)
        work, = self.call("claude", "three", TEXT, WORK)
        self.assertEqual(work["model"], MODELS["codex"])
        self.assertEqual(self.call("claude", "three", TEXT, {"action": "read"}), work)
        self.assertEqual(self.sent.call_count, 3)

    def test_claude_followup_only_quotes_authorized_answer_once(self):
        self.register("codex")
        self.register("claude", ("agy", "codex"), calls=4)
        members = self.open_bot("claude")
        self.call("claude", "first", TEXT, GUIDE)
        first, second = self.call("claude", "first", TEXT, BOT)
        follow = dict(BOT, members=[members[1]], job=first["id"], digest=first["digest"])
        self.call("claude", "deny", TEXT, GUIDE)
        with self.assertRaisesRegex(ValueError, "允许转交原答"):
            self.call("claude", "deny", TEXT, follow)
        text = "背景\n可发：允许转交原答，请复核"
        self.call("claude", "allow", text, GUIDE)
        with self.assertRaisesRegex(ValueError, "原答版本"):
            self.call("claude", "allow", text, dict(follow, digest="wrong"))
        final, = self.call("claude", "allow", text, follow)
        self.assertEqual(final["model"], second["model"])
        self.assertEqual(self.call("claude", "allow", text, follow), [final])
        self.assertIn(first["answer"], self.sent.call_args.args[1])
        self.assertEqual(self.sent.call_count, 3)
        with L.store() as d:
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 0)
            self.assertEqual(d["nativeGrants"]["claude"]["used"], 3)

    def test_evidence_and_replay(self):
        for host in ("codex", "claude"):
            gid = self.register(host)
            server = self.servers[host]
            tools = server.handle_request(dict(id=1, method="tools/list"))["result"]["tools"]
            self.assertEqual([t["name"] for t in tools], ["team"])
            with self.assertRaises(ValueError):
                server.handle_call(2, dict(name="team", arguments=dict(GUIDE, host=host)))
            with self.assertRaises(ValueError):
                self.call(host, "t", TEXT, GUIDE, bad=True)
            with self.assertRaises(ValueError):
                self.call(host, "t", TEXT, GUIDE, model="wrong-model")
            with self.assertRaisesRegex(ValueError, "guide"):
                self.call(host, "t", TEXT, BOT)
            self.call(host, "t", TEXT, GUIDE)
            with self.assertRaisesRegex(ValueError, "guide"):
                self.call(host, "t", "可发：篡改", BOT)
            if host == "claude":
                with self.assertRaises(ValueError):
                    hc.resolve_post_tool(self.home, host, gid, self.project, self.post)
            nh.panel(self.home, dict(cmd="revoke", client=host, token=gid))
            with self.assertRaises(ValueError):
                self.call(host, "t", TEXT, GUIDE)
        self.sent.assert_not_called()

    def test_stale_codex_hook_and_wrong_host_binding(self):
        gid = self.register("codex")
        with self.assertRaises(ValueError):
            host_stdio.Server(self.home, "claude", gid, self.project)
        for turn in ("old", "new"):
            hc.record_prompt(self.home, "codex", gid, self.project,
                             dict(session_id=SID, turn_id=turn, cwd=self.project, prompt=TEXT))
        with self.assertRaisesRegex(ValueError, "最新"):
            self.call("codex", "old", TEXT, GUIDE)
        self.assertIn("codex/gpt-5.4", self.call("codex", "new", TEXT, GUIDE)["guide"])
        self.sent.assert_not_called()

    def test_claude_old_pretool_cannot_follow_identical_new_prompt(self):
        host = "claude"
        gid = self.register(host)
        self.call(host, "before", TEXT, GUIDE)
        hc.record_prompt(self.home, host, gid, self.project,
                         dict(session_id=SID, cwd=self.project, prompt=TEXT))
        gate = self.servers[host].handle_call(9, dict(name="team", arguments=GUIDE))
        post = dict(self.post, tool_response=gate["content"][0]["text"])
        with self.assertRaisesRegex(ValueError, "最新用户回合"):
            hc.resolve_post_tool(self.home, host, gid, self.project, post)
        self.sent.assert_not_called()

    def test_route_change_rolls_back_and_closed_room_cannot_read(self):
        self.register("claude")
        self.open_bot("claude")
        self.call("claude", "t", TEXT, GUIDE)
        resolve = bot_roster.resolve
        def changed(*args, **kwargs):
            routes = resolve(*args, **kwargs)
            routes[0]["url"] = "https://other.invalid/v1/chat/completions"
            return routes
        with mock.patch.object(bot_roster, "resolve", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "已登记渠道"):
                self.call("claude", "t", TEXT, BOT)
        self.sent.assert_not_called()
        with L.store() as d:
            self.assertEqual(d["nativeGrants"]["claude"]["used"], 0)
        job, = self.call("claude", "t", TEXT, BOT)
        self.assertEqual(job["status"], "received")
        read = dict(action="bot_read", job=job["id"])
        self.call("claude", "t", TEXT, GUIDE, sid="other")
        with self.assertRaises(ValueError):
            self.call("claude", "t", TEXT, read, sid="other")
        closed = self.call("claude", "close", "关闭 Claude Code 聊天 Bot 模式", GUIDE)
        self.assertFalse(closed["bot"]["on"])
        with self.assertRaises(ValueError):
            self.call("claude", "close", "关闭 Claude Code 聊天 Bot 模式", read)
        self.assertEqual(self.sent.call_count, 1)

    def test_channel_role_project_and_scope(self):
        with self.assertRaises(ValueError):
            self.register("claude", ("claude",))
        with L.store() as d:
            d["panelActive"]["roles"][2][0] = False
        with self.assertRaises(ValueError):
            self.register("claude")
        with L.store() as d:
            d["panelActive"]["roles"][2][0] = True
        gid = self.register("claude")
        self.open_bot("claude")
        self.call("claude", "t", TEXT, GUIDE)
        for args in (dict(BOT, lines=[1]), dict(BOT, members=["forged"])):
            with self.assertRaises(ValueError):
                self.call("claude", "t", TEXT, args)
        with L.store() as d:
            x = dict(host="claude", grant=gid, project=self.project, guide=True, model="claude/"+MODELS["claude"])
            for field, val in (("project", str(self.root)), ("host", "codex"), ("model", "codex/gpt-5.4")):
                with self.assertRaises(ValueError):
                    nh.authorized(d, dict(x, **{field: val}))
            d["panelActive"]["flags"][1] = False
        with self.assertRaises(ValueError):
            self.call("claude", "t", TEXT, BOT)
        with L.store() as d:
            d["panelActive"]["flags"][1] = True
            d["panelActive"]["roles"][2][0] = False
        with self.assertRaises(ValueError):
            self.call("claude", "t", TEXT, BOT)
        with L.store() as d:
            d["panelActive"]["roles"][2][0] = True
        channel_book.panel(self.home, dict(cmd="enable", channel=self.channels["agy"], enabled=False))
        with self.assertRaises(ValueError):
            self.call("claude", "t", TEXT, BOT)
        with L.store() as d:
            self.assertEqual(d["nativeGrants"]["claude"]["used"], 0)
        self.sent.assert_not_called()

    def test_last_source_reply_is_readable_but_blocks_both_leads(self):
        for host in ("codex", "claude"):
            self.register(host)
            self.open_bot(host)
        self.sent.side_effect = lambda *a: dict(self.answer(*a), requests_left=0)
        self.call("claude", "t", TEXT, GUIDE)
        job, = self.call("claude", "t", TEXT, BOT)
        self.assertEqual(job["status"], "received")
        self.assertEqual(self.call("claude", "t", TEXT, {"action": "bot_read"}), job)
        for host in ("codex", "claude"):
            self.call(host, "next", TEXT, GUIDE)
            with self.assertRaises(ValueError):
                self.call(host, "next", TEXT, BOT)
        self.assertEqual(self.sent.call_count, 1)

    def test_revocation_during_delivery_holds_receipt(self):
        gid = self.register("claude")
        self.open_bot("claude")
        self.call("claude", "t", TEXT, GUIDE)
        def revoke(*args):
            nh.panel(self.home, dict(cmd="revoke", client="claude", token=gid))
            return self.answer(*args)
        self.sent.side_effect = revoke
        job, = self.call("claude", "t", TEXT, BOT)
        self.assertEqual(job["status"], "held")
        self.assertNotIn("answer", job)
        with self.assertRaises(ValueError):
            self.call("claude", "t", TEXT, dict(action="bot_read", job=job["id"]))
        self.assertEqual(self.sent.call_count, 1)


if __name__ == "__main__":
    unittest.main()
