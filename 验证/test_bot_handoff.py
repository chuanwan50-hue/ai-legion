"""Offline isolated synthetic verification for `源码/core/bot_handoff.py`.

- Uses ONLY workspace-local `验证/iso_bot_handoff/` (never system temp dirs or personal files).
- Never deletes any file or directory.
- Blocks all outbound network sockets and installs a local `bot_roster` test double
  modeled after `验证/test_bot_session.py`.
- Covers four windows (甲/乙/丙/丁), wrong target, expiry, close, concurrency,
  duplicate replay, anti-spoofing, permission boundaries, and ordinary job/history isolation.
- Run with: `python3.12 -B -m unittest -v 验证/test_bot_handoff.py`
"""

from __future__ import annotations

import ast
import copy
import json
import os
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import types
import unittest
import uuid
from pathlib import Path
from typing import Any
from unittest import mock

WORK_ROOT = Path(__file__).resolve().parent.parent
VERIFY_DIR = WORK_ROOT / "验证"
CORE_DIR = WORK_ROOT / "源码" / "core"

if str(CORE_DIR) not in sys.path:
    sys.path.insert(0, str(CORE_DIR))

ISO_ROOT = (VERIFY_DIR / "iso_bot_handoff").resolve()
ISO_ROOT.mkdir(parents=True, exist_ok=True)
RUN_ROOT = ISO_ROOT / f"run_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}_{uuid.uuid4().hex[:6]}"
RUN_ROOT.mkdir(parents=True, exist_ok=False)


def _blocked_socket(*_args: Any, **_kwargs: Any) -> Any:
    raise AssertionError("Network access is strictly forbidden in test_bot_handoff")



import beaver_live  # noqa: E402
from beaver_register import identity as _dir_identity  # noqa: E402
import bot_handoff  # noqa: E402
import bot_session  # noqa: E402
import clients as _clients  # noqa: E402
import legion as L  # noqa: E402
import native_hosts as NH  # noqa: E402

_CASE_SEQ = 0
SENTINEL_RAW_CHAT_SRC = "SENTINEL_RAW_USER_CHAT_SOURCE_NEVER_STORE_881122"
SENTINEL_RAW_CHAT_DST = "SENTINEL_RAW_USER_CHAT_DEST_NEVER_STORE_993344"
SENTINEL_UNAPPROVED = "SENTINEL_UNAPPROVED_DRAFT_NEVER_STORE_556677"
SENTINEL_ROUTE_SECRET = "INTERNAL_ROUTE_ONLY_NEVER_IN_CLAIM_OR_GUIDE_9922"


def _next_dir(label: str) -> Path:
    global _CASE_SEQ
    _CASE_SEQ += 1
    safe = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in label)[:40]
    p = RUN_ROOT / f"{_CASE_SEQ:03d}_{safe}"
    p.mkdir(parents=True, exist_ok=False)
    return p.resolve()


def _make_team(
    lead_kind: str = "codex",
    lead_model: str = "gpt-5.4",
    *,
    helper_kinds: tuple[str, ...] = ("claude", "agy"),
    flags: list[bool] | None = None,
) -> dict[str, Any]:
    kinds = ["codex", "agy", "claude", "codebuddy"]
    defaults = {
        "codex": "gpt-5.4",
        "agy": "gemini-2.5-pro",
        "claude": "claude-sonnet-4-5",
        "codebuddy": "deepseek-v4.1-flash",
    }
    defaults[lead_kind] = lead_model
    lead_idx = kinds.index(lead_kind)
    order = [kinds.index(k) for k in helper_kinds]
    enabled = [False] * 4
    roles = [[False, False, False] for _ in range(4)]
    enabled[lead_idx] = True
    roles[lead_idx][0] = True
    for k in helper_kinds:
        idx = kinds.index(k)
        enabled[idx] = True
        roles[idx][1] = True
    catalog = [[defaults[k]] for k in kinds]
    model = [[[0, 0]] * 4 for _ in range(4)]
    return {
        "kinds": kinds,
        "r": [lead_idx, order[0] if order else -1, -1],
        "enabled": enabled,
        "roles": roles,
        "catalog": catalog,
        "model": model,
        "audits": [0, 0, 0, 0],
        "flags": list(flags) if flags is not None else [True, True, True, True, True, True],
        "order": order,
        "review": -1,
        "old": 0,
        "term": 0,
        "previous": [],
        "until": 0,
    }


def _synth_conn(url: str, model: str, family: str) -> dict[str, Any]:
    return {
        "url": url,
        "source": f"src-{family}",
        "family": family,
        "models": {model: ["medium"]},
        "remaining": 50,
        "allow_unknown": True,
        "limit": 2,
    }


class FakeBotRoster:
    """Local configurable test double for `bot_roster`, matching `test_bot_session.py`."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.lead: dict[str, str] = {
            "id": "lead_codex",
            "name": "Codex 主导",
            "detail": "codex/gpt-5.4",
        }
        self.members: list[dict[str, str]] = [
            {"id": "m_claude", "name": "Claude Sonnet", "detail": "合成渠道 A · claude-sonnet-4-5"},
            {"id": "m_gemini", "name": "Gemini Pro", "detail": "合成渠道 B · gemini-2.5-pro"},
            {"id": "m_deepseek", "name": "DeepSeek Flash", "detail": "合成渠道 C · deepseek-v4.1-flash"},
        ]
        self.unavailable: list[dict[str, str]] = [
            {"name": "离线测试成员", "reason": "额度已用尽"},
        ]
        self.fail_resolve_ids: set[str] = set()
        self.fail_resolve_sids: set[str] = set()
        self.roster_calls: list[dict[str, Any]] = []
        self.resolve_calls: list[tuple[dict[str, Any], list[str]]] = []

    def as_module(self) -> types.ModuleType:
        mod = types.ModuleType("bot_roster")
        mod.roster = self.roster  # type: ignore[attr-defined]
        mod.resolve = self.resolve  # type: ignore[attr-defined]
        return mod

    def roster(self, d: dict[str, Any], x: dict[str, Any]) -> dict[str, Any]:
        assert isinstance(d, dict) and isinstance(x, dict)
        assert "text" not in x, "bot_roster.roster must never receive raw prompt text"
        with self._lock:
            self.roster_calls.append(copy.deepcopy(x))
            return {
                "lead": copy.deepcopy(self.lead),
                "members": copy.deepcopy(self.members),
                "unavailable": copy.deepcopy(self.unavailable),
            }

    def resolve(self, d: dict[str, Any], x: dict[str, Any], ids: list[str], *, check_batch: bool = True) -> list[dict[str, Any]]:
        assert isinstance(d, dict) and isinstance(x, dict) and isinstance(ids, list)
        assert "text" not in x, "bot_roster.resolve must never receive raw prompt text"
        with self._lock:
            self.resolve_calls.append((copy.deepcopy(x), list(ids)))
            if x.get("sid") in self.fail_resolve_sids:
                raise ValueError("该窗口成员路由校验未通过")
            valid_ids = {m["id"]: m for m in self.members}
            out: list[dict[str, Any]] = []
            for mid in ids:
                if mid in self.fail_resolve_ids or mid not in valid_ids:
                    raise ValueError(f"成员 {mid} 路由不可用")
                out.append(
                    {
                        "id": mid,
                        "url": f"https://synth.example.invalid/v1/{mid}",
                        "model": valid_ids[mid]["name"],
                        "internal_marker": SENTINEL_ROUTE_SECRET,
                    }
                )
            return out


class HandoffSandbox:
    """Isolated workshop ledger + synthetic Codex grant under `验证/iso_bot_handoff/`."""

    def __init__(self, label: str, *, flags: list[bool] | None = None) -> None:
        self.root = _next_dir(label)
        self.home = self.root / "自测数据"
        self.fake_home = self.root / "fake_home"
        self.project = self.root / "proj_alpha"
        self.other_project = self.root / "proj_beta"
        self.unregistered_project = self.root / "proj_unreg"
        for folder in (self.home, self.fake_home, self.project, self.other_project, self.unregistered_project):
            folder.mkdir(mode=0o700)

        with L.use_home(self.home), L.store() as d:
            d["panelActive"] = _make_team("codex", "gpt-5.4", helper_kinds=("claude", "agy"), flags=flags)
            d["panelBook"] = 2
            d["paused"] = False

        conns = {
            "claude": _synth_conn("http://127.0.0.1:29101/v1/chat/completions", "claude-sonnet-4-5", "claude"),
            "agy": _synth_conn("http://127.0.0.1:29102/v1/chat/completions", "gemini-2.5-pro", "gemini"),
        }
        clean_env = {
            "PATH": "",
            "HOME": str(self.fake_home),
            "TMPDIR": str(self.fake_home),
            "LEGION_HOME": str(self.home),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        req: dict[str, Any] = {
            "cmd": "preview",
            "client": "codex",
            "project": str(self.project),
            "model": "gpt-5.4",
            "scope": "marked",
            "hours": 4,
            "calls": 20,
            "permission": "ask",
            "manual": True,
            "connections": conns,
        }
        with (
            mock.patch.dict(os.environ, clean_env, clear=True),
            mock.patch.object(_clients, "paths", return_value=[]),
            mock.patch.object(NH, "_extra_bin_candidates", return_value={}),
        ):
            prev = NH.panel(self.home, req)
            req["cmd"] = "connect"
            req["token"] = prev["token"]
            conn_res = NH.panel(self.home, req)
        self.grant_id: str = conn_res["token"]

    def make_x(
        self,
        *,
        sid: str = "win-jia",
        turn: str = "turn-001",
        cid: str = "call-001",
        instance: str = "inst-001",
        text: str | None = None,
        host: str | None = "codex",
        grant: str | None = None,
        project: str | None = None,
        model: str = "codex/gpt-5.4",
        is_guide: bool | None = None,
        rev: int | None = None,
        args: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        out: dict[str, Any] = {
            "grant": self.grant_id if grant is None else grant,
            "project": str(self.project) if project is None else project,
            "model": model,
        }
        if host is not None:
            out["host"] = host
            out["sid"] = sid
            out["turn"] = turn
            out["cid"] = cid
            out["instance"] = instance
        if text is not None:
            out["text"] = text
        if is_guide is not None:
            out["guide"] = is_guide
        if rev is not None:
            out["rev"] = rev
        if args is not None:
            out["args"] = args
        return out

    def open_and_save_room(
        self,
        d: dict[str, Any],
        db: Any,
        *,
        sid: str,
        selected: list[str],
        mode: int = 0,
        target: str = "",
        turn: str = "t-open-1",
        cid: str = "c-open-1",
    ) -> tuple[dict[str, Any], str]:
        g = bot_session.guide(
            d,
            db,
            self.make_x(sid=sid, turn=turn, cid=cid, text="打开 Bot 模式", is_guide=True),
        )
        assert g is not None and g["pending"] and not g.get("busy")
        v0 = bot_session.panel(d, db, {"cmd":"windows","focus":g["label"]})
        v_saved = bot_session.panel(
            d,
            db,
            {
                "cmd": "save",
                "key": v0["key"],
                "selected": list(selected),
                "mode": mode,
                "target": target,
            },
        )
        cur = bot_session.current(d, db, self.make_x(sid=sid, turn=turn + "-cur", cid=cid + "-cur"))
        assert cur is not None
        return cur, v_saved["key"]


class BotHandoffTests(unittest.TestCase):
    def setUp(self) -> None:
        network = mock.patch.object(socket, "create_connection", _blocked_socket)
        network.start()
        self.addCleanup(network.stop)
        self.fake_roster = FakeBotRoster()
        self._mod_patch = mock.patch.dict(sys.modules, {"bot_roster": self.fake_roster.as_module()})
        self._mod_patch.start()

    def tearDown(self) -> None:
        self._mod_patch.stop()

    def test_00_stdlib_delayed_import_and_no_delete_or_network_apis(self) -> None:
        src_path = CORE_DIR / "bot_handoff.py"
        test_path = Path(__file__).resolve()
        banned_top_imports = {"bot_roster", "urllib", "http", "socket", "subprocess", "shutil"}
        banned_attrs = {"unlink", "remove", "rmdir", "rmtree", "removedirs"}

        src_tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        top_imports: set[str] = set()
        for node in src_tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                top_imports.add(node.module.split(".")[0])
        self.assertTrue(top_imports.isdisjoint(banned_top_imports), f"Forbidden top-level imports: {top_imports}")

        for path in (src_path, test_path):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute):
                    self.assertNotIn(node.attr, banned_attrs, f"Forbidden file-deletion call in {path.name}: {node.attr}")

        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    "import sys; "
                    f"sys.path.insert(0, {str(CORE_DIR)!r}); "
                    "import bot_handoff; "
                    "assert 'bot_roster' not in sys.modules; "
                    "assert callable(bot_handoff.offer) and callable(bot_handoff.claim)"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_01_jia_yi_bing_ding_handoff_chain_independence_panel_key_and_history(self) -> None:
        """甲乙丙丁四窗合成验收：甲->乙->丁连续交接、丙房间与面板独立、旧面板 key 撤销、仅存摘要、不动普通单与历史。"""
        sb = HandoffSandbox("jia_yi_bing_ding")

        # Seed ordinary division-of-labor jobs and SQLite beaver history to verify untouched.
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            d["jobs"].append({"id": "ord-job-1", "status": "completed", "prompt": "普通分工历史工单"})
            db.execute("CREATE TABLE IF NOT EXISTS beaver (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS beaver_turn (k TEXT PRIMARY KEY, jobs TEXT NOT NULL)")
            cur_jia, _k_jia_initial = sb.open_and_save_room(
                d,
                db,
                sid="win-jia",
                selected=["m_claude", "m_gemini"],
                mode=1,
                target="m_gemini",
                turn="jia-t1",
                cid="jia-c1",
            )
            # 丙 opens its own independent active Bot room.
            cur_bing, k_bing_saved = sb.open_and_save_room(
                d,
                db,
                sid="win-bing",
                selected=["m_deepseek"],
                mode=2,
                target="",
                turn="bing-t1",
                cid="bing-c1",
            )
            # Re-open and re-save 甲 so bot_panel currently holds 甲's active panel key (`epoch == 2`).
            g_re = bot_session.guide(
                d,
                db,
                sb.make_x(sid="win-jia", turn="jia-t2", cid="jia-c2", text="打开 Bot 模式", is_guide=True),
            )
            assert g_re is not None and g_re["on"] and not g_re["pending"]
            k_jia_re = bot_session.panel(d, db, {"cmd":"windows","focus":g_re["label"]})["key"]
            v_jia_saved = bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": k_jia_re,
                    "selected": ["m_claude", "m_gemini"],
                    "mode": 1,
                    "target": "m_gemini",
                },
            )
            k_jia_panel = v_jia_saved["key"]
            cur_jia2 = bot_session.current(d, db, sb.make_x(sid="win-jia", turn="jia-t2b", cid="jia-c2b"))
            assert cur_jia2 is not None and cur_jia2["epoch"] == 2

            jia_owner = cur_jia2["owner"]
            beaver_live.put(
                db,
                {
                    "id": "beaver-job-jia-01",
                    "owner": jia_owner,
                    "status": "accepted",
                    "model": "claude-sonnet-4-5",
                    "slot": 0,
                    "effort": "medium",
                    "reply": {"text": "已验收普通协作单回件"},
                },
            )
            db.execute("INSERT INTO beaver_turn VALUES (?, ?)", ("turn-key-jia-01", '["beaver-job-jia-01"]'))

            d_before = copy.deepcopy(d)
            beaver_before = db.execute("SELECT id, body FROM beaver ORDER BY id").fetchall()
            bturn_before = db.execute("SELECT k, jobs FROM beaver_turn ORDER BY k").fetchall()
            tseen_before = db.execute("SELECT owner, turn, intent, opened, label FROM bot_turn_seen ORDER BY owner, turn").fetchall()

            # 甲 cannot hand off to itself or to 丙 (丙 already holds an active room).
            with self.assertRaises(ValueError):
                bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-jia", turn="jia-t3", cid="jia-c3"),
                    sb.make_x(sid="win-jia", turn="jia-t3", cid="jia-c3b"),
                )
            with self.assertRaises(ValueError):
                bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-jia", turn="jia-t3", cid="jia-c4"),
                    sb.make_x(sid="win-bing", turn="bing-t2", cid="bing-c2"),
                )

            # 甲 offers handoff to 乙 with approved + unapproved items and raw user chat text present in x.
            ticket_jia_to_yi = bot_handoff.offer(
                d,
                db,
                sb.make_x(sid="win-jia", turn="jia-t4", cid="jia-c5", text=SENTINEL_RAW_CHAT_SRC),
                sb.make_x(sid="win-yi", turn="yi-t1", cid="yi-c1", text=SENTINEL_RAW_CHAT_DST),
                decisions=(
                    "定用 BEGIN IMMEDIATE 原子转移房间",
                    {"text": "只存票据摘要不存明文", "approved": True},
                    {"text": SENTINEL_UNAPPROVED, "approved": False},
                ),
                todos=[
                    {"text": "在乙窗继续验证多轮对话", "share": True},
                    {"text": SENTINEL_UNAPPROVED + "_TODO", "share": False},
                ],
            )
            self.assertIsInstance(ticket_jia_to_yi, str)
            self.assertTrue(ticket_jia_to_yi.startswith("bho-") and len(ticket_jia_to_yi) == 68)

            # Ticket table must store ONLY SHA-256 digest, never raw ticket or unapproved items or raw chat.
            stored_tickets = db.execute("SELECT ticket_sha, room, src_owner, epoch, dst_sid FROM bot_handoff_tickets").fetchall()
            self.assertEqual(len(stored_tickets), 1)
            self.assertNotEqual(stored_tickets[0][0], ticket_jia_to_yi)
            self.assertEqual(stored_tickets[0][0], bot_session._sha(ticket_jia_to_yi))
            self.assertEqual(stored_tickets[0][1], cur_jia["room"])
            self.assertEqual(stored_tickets[0][2], jia_owner)
            self.assertEqual(stored_tickets[0][3], 2)
            self.assertEqual(stored_tickets[0][4], "win-yi")

        # Verify on-disk SQLite bytes contain NO raw ticket, NO raw user chat, and NO unapproved draft.
        for suffix in ("", "-wal", "-journal"):
            db_file = sb.home / f"legion.sqlite3{suffix}"
            if db_file.exists():
                blob = db_file.read_bytes()
                self.assertNotIn(ticket_jia_to_yi.encode("utf-8"), blob)
                self.assertNotIn(SENTINEL_RAW_CHAT_SRC.encode("utf-8"), blob)
                self.assertNotIn(SENTINEL_RAW_CHAT_DST.encode("utf-8"), blob)
                self.assertNotIn(SENTINEL_UNAPPROVED.encode("utf-8"), blob)

        # 乙 claims the ticket in a new turn.
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            claimed_yi = bot_handoff.claim(
                d,
                db,
                sb.make_x(sid="win-yi", turn="yi-t2", cid="yi-c2", text=SENTINEL_RAW_CHAT_DST),
                ticket_jia_to_yi,
            )
            self.assertEqual(claimed_yi["room"], cur_jia["room"])
            self.assertEqual(claimed_yi["label"], cur_jia["label"])
            self.assertEqual(claimed_yi["selected"], ["m_claude", "m_gemini"])
            self.assertEqual(claimed_yi["mode"], 1)
            self.assertEqual(claimed_yi["target"], "m_gemini")
            self.assertEqual(claimed_yi["epoch"], 3)
            self.assertEqual(claimed_yi["owner"], beaver_live.owner(sb.make_x(sid="win-yi")))
            self.assertEqual(
                claimed_yi["decisions"],
                ["定用 BEGIN IMMEDIATE 原子转移房间", "只存票据摘要不存明文"],
            )
            self.assertEqual(claimed_yi["todos"], ["在乙窗继续验证多轮对话"])
            self.assertNotIn(SENTINEL_ROUTE_SECRET, repr(claimed_yi))
            self.assertNotIn(SENTINEL_RAW_CHAT_SRC, repr(claimed_yi))

            # Old window 甲 lost room, lost panel key, and has NO initiation right ("旧窗无发起权").
            self.assertIsNone(bot_session.current(d, db, sb.make_x(sid="win-jia", turn="jia-t5", cid="jia-c6")))
            self.assertIsNone(
                bot_session.guide(d, db, sb.make_x(sid="win-jia", turn="jia-t5g", cid="jia-c6g", text="普通消息"))
            )
            self.assertEqual(
                bot_session.panel(d, db, {"cmd":"windows","focus":g_re["label"]})["key"], "",
            )
            with self.assertRaises(ValueError):
                bot_session.panel(
                    d,
                    db,
                    {"cmd": "save", "key": k_jia_panel, "selected": ["m_claude"], "mode": 0, "target": ""},
                )
            with self.assertRaises(ValueError):
                bot_session.panel(d, db, {"cmd": "close", "key": k_jia_panel})
            with self.assertRaises(ValueError):
                bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-jia", turn="jia-t6", cid="jia-c7"),
                    sb.make_x(sid="win-ding", turn="ding-t1", cid="ding-c1"),
                )

            # New window 乙 can immediately continue using the Bot room ("当前窗口换下一窗须能接着用").
            cur_yi = bot_session.current(d, db, sb.make_x(sid="win-yi", turn="yi-t3", cid="yi-c3"))
            assert cur_yi is not None
            self.assertEqual(cur_yi["room"], cur_jia["room"])
            self.assertEqual(cur_yi["epoch"], 3)
            self.assertEqual(cur_yi["selected"], ["m_claude", "m_gemini"])
            self.assertEqual(cur_yi["mode"], 1)
            self.assertEqual(cur_yi["target"], "m_gemini")
            self.assertEqual(len(cur_yi["routes"]), 2)

            g_yi_msg = bot_session.guide(
                d,
                db,
                sb.make_x(sid="win-yi", turn="yi-t3g", cid="yi-c3g", text="请点名搭档继续刚才的任务"),
            )
            assert g_yi_msg is not None and g_yi_msg["on"]
            self.assertEqual(g_yi_msg["room"], cur_jia["room"])
            self.assertEqual(g_yi_msg["epoch"], 3)

            # 乙 can adjust members/mode via panel on the same room (`epoch` -> 4), then 丙 opens panel (`pending`).
            bot_session.guide(
                d,
                db,
                sb.make_x(sid="win-yi", turn="yi-t4", cid="yi-c4", text="打开 Bot 模式", is_guide=True),
            )
            k_yi_open = bot_session.panel(d, db, {"cmd":"windows","focus":g_yi_msg["label"]})["key"]
            bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": k_yi_open,
                    "selected": ["m_claude"],
                    "mode": 0,
                    "target": "",
                },
            )
            # Now 丙 keeps its own saved selection; 乙->丁 handoff MUST NOT overwrite 丙's panel!
            g_bing_open = bot_session.guide(
                d,
                db,
                sb.make_x(sid="win-bing", turn="bing-t3", cid="bing-c3", text="打开 Bot 模式", is_guide=True),
            )
            assert g_bing_open is not None and g_bing_open["on"] and not g_bing_open["pending"]
            v_bing_panel_before = bot_session.panel(d, db, {"cmd":"windows","focus":g_bing_open["label"]})
            self.assertEqual(v_bing_panel_before["label"], cur_bing["label"])

            # 乙 hands off onward to 丁 (`epoch` 4 -> 5).
            ticket_yi_to_ding = bot_handoff.offer(
                d,
                db,
                sb.make_x(sid="win-yi", turn="yi-t5", cid="yi-c5"),
                sb.make_x(sid="win-ding", turn="ding-t2", cid="ding-c2"),
            )
            claimed_ding = bot_handoff.claim(
                d,
                db,
                sb.make_x(sid="win-ding", turn="ding-t3", cid="ding-c3"),
                ticket_yi_to_ding,
            )
            self.assertEqual(claimed_ding["room"], cur_jia["room"])
            self.assertEqual(claimed_ding["selected"], ["m_claude"])
            self.assertEqual(claimed_ding["mode"], 0)
            self.assertEqual(claimed_ding["target"], "")
            self.assertEqual(claimed_ding["epoch"], 5)
            self.assertEqual(claimed_ding["decisions"], [])
            self.assertEqual(claimed_ding["todos"], [])

            # 乙 lost room and initiation right; 丁 owns `room_jia`; 丙's room AND 丙's saved panel are untouched!
            self.assertIsNone(bot_session.current(d, db, sb.make_x(sid="win-yi", turn="yi-t6", cid="yi-c6")))
            with self.assertRaises(ValueError):
                bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-yi", turn="yi-t6", cid="yi-c7"),
                    sb.make_x(sid="win-jia", turn="jia-t7", cid="jia-c8"),
                )
            cur_ding = bot_session.current(d, db, sb.make_x(sid="win-ding", turn="ding-t4", cid="ding-c4"))
            assert cur_ding is not None and cur_ding["room"] == cur_jia["room"] and cur_ding["epoch"] == 5

            cur_bing_after = bot_session.current(d, db, sb.make_x(sid="win-bing", turn="bing-t4", cid="bing-c4"))
            assert cur_bing_after is not None
            self.assertEqual(cur_bing_after["room"], cur_bing["room"])
            self.assertEqual(cur_bing_after["selected"], ["m_deepseek"])
            self.assertEqual(cur_bing_after["mode"], 2)
            self.assertEqual(cur_bing_after["epoch"], 1)
            v_bing_panel_after = bot_session.panel(d, db, {"cmd":"windows","focus":g_bing_open["label"]})
            self.assertEqual(v_bing_panel_after["key"], v_bing_panel_before["key"])
            self.assertEqual(v_bing_panel_after["label"], cur_bing["label"])
            _ = k_bing_saved

            # Ordinary division-of-labor `d`, `beaver` jobs, `beaver_turn`, and prior `bot_turn_seen` entries untouched!
            self.assertEqual(d, d_before)
            self.assertEqual(db.execute("SELECT id, body FROM beaver ORDER BY id").fetchall(), beaver_before)
            self.assertEqual(db.execute("SELECT k, jobs FROM beaver_turn ORDER BY k").fetchall(), bturn_before)
            tseen_after = db.execute("SELECT owner, turn, intent, opened, label FROM bot_turn_seen ORDER BY owner, turn").fetchall()
            for row in tseen_before:
                self.assertIn(row, tseen_after)

    def test_02_wrong_target_anti_spoofing_and_permission_boundaries(self) -> None:
        """错误目标、模型自报身份拦截、非 Codex 拦截、跨项目/跨授权/跨主导拦截、handoff 许可与受限内容边界。"""
        sb = HandoffSandbox("wrong_target_and_auth")

        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            # Register `other_project` into the SAME grant to test cross-project rejection under identical grant!
            d["nativeGrants"]["codex"]["projects"][str(sb.other_project)] = {
                "scope": "marked",
                "handoff": True,
                "identity": _dir_identity(sb.other_project),
            }

            cur_jia, k_jia = sb.open_and_save_room(
                d,
                db,
                sid="win-jia",
                selected=["m_claude"],
                mode=0,
                target="",
            )

            # 1. Non-Codex hosts rejected on source or destination.
            for bad_host in ("claude", "codebuddy", "qwen", "agy", "opencode", None, "CODEX"):
                bad_x = sb.make_x(
                    sid="win-other",
                    host=bad_host,
                    grant="nh-claude-" + "a" * 32 if bad_host == "claude" else sb.grant_id,
                    model="claude/claude-sonnet-4-5" if bad_host == "claude" else "codex/gpt-5.4",
                )
                with self.assertRaises(ValueError):
                    bot_handoff.offer(d, db, bad_x, sb.make_x(sid="win-yi"))
                with self.assertRaises(ValueError):
                    bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), bad_x)

            # 2. Model self-reporting identity / sid / ticket in x or x['args'] rejected.
            spoofed_x_cases: list[Any] = [
                None,
                "win-yi",
                {},
                {**sb.make_x(sid="win-yi"), "owner": "forged"},
                {**sb.make_x(sid="win-yi"), "room": cur_jia["room"]},
                {**sb.make_x(sid="win-yi"), "ticket": "bho-" + "a" * 64},
                {**sb.make_x(sid="win-yi"), "source": "win-jia"},
                {**sb.make_x(sid="win-yi"), "destination": "win-yi"},
                {**sb.make_x(sid="win-yi"), "args": {"sid": "win-jia"}},
                {**sb.make_x(sid="win-yi"), "args": {"target_sid": "win-ding"}},
                {**sb.make_x(sid="win-yi"), "args": {"source_sid": "win-jia"}},
                {**sb.make_x(sid="win-yi"), "args": {"destination": "win-ding"}},
                {**sb.make_x(sid="win-yi"), "args": {"ticket": "bho-" + "0" * 64}},
                {**sb.make_x(sid="win-yi"), "args": {"owner": "forged"}},
                {**sb.make_x(sid="win-yi"), "args": {"epoch": 99}},
                sb.make_x(sid="../traversal"),
                sb.make_x(sid="win-yi", rev=999),
            ]
            for bad in spoofed_x_cases:
                with self.assertRaises(ValueError, msg=f"offer dst failed to reject {bad!r}"):
                    bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), bad)
                with self.assertRaises(ValueError, msg=f"offer src failed to reject {bad!r}"):
                    bot_handoff.offer(d, db, bad, sb.make_x(sid="win-yi"))

            # 3. Cross-project (even when both projects are registered in the same grant!), unregistered project,
            #    wrong grant, and wrong lead model must all be rejected.
            with self.assertRaises(ValueError):
                bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-jia"),
                    sb.make_x(sid="win-yi", project=str(sb.other_project)),
                )
            with self.assertRaises(ValueError):
                bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-jia"),
                    sb.make_x(sid="win-yi", project=str(sb.unregistered_project)),
                )
            with self.assertRaises(ValueError):
                bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-jia"),
                    sb.make_x(sid="win-yi", grant="nh-codex-" + "f" * 32),
                )
            with self.assertRaises(ValueError):
                bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-jia"),
                    sb.make_x(sid="win-yi", model="codex/gpt-5.5"),
                )

            # 4. Restricted DENY content or raw multiline/invalid decisions & todos rejected.
            for bad_items in (
                "not-a-sequence",
                [""],
                ["第一行\n第二行原始聊天"],
                ["保密：内部账号口令"],
                ["请不要转发给外部"],
                [{"text": "私密材料", "approved": True}],
                [{"text": "缺字段"}],
                [{"text": "非布尔标记", "approved": 1}],
            ):
                with self.assertRaises(ValueError, msg=f"Failed to reject items {bad_items!r}"):
                    bot_handoff.offer(
                        d,
                        db,
                        sb.make_x(sid="win-jia"),
                        sb.make_x(sid="win-yi"),
                        decisions=bad_items,
                    )

            # 5. Both sides must hold effective handoff permission (`flags[4]` and `project.handoff`).
            d["panelActive"]["flags"][4] = False
            with self.assertRaises(ValueError):
                bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))
            d["panelActive"]["flags"][4] = True

            d["nativeGrants"]["codex"]["flags"][4] = False
            with self.assertRaises(ValueError):
                bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))
            d["nativeGrants"]["codex"]["flags"][4] = True

            d["nativeGrants"]["codex"]["projects"][str(sb.project)]["handoff"] = False
            with self.assertRaises(ValueError):
                bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))
            d["nativeGrants"]["codex"]["projects"][str(sb.project)]["handoff"] = True

            # Wait: restore exact perm_sig of room after toggling back so 甲's room is valid.
            cur_still = bot_session.current(d, db, sb.make_x(sid="win-jia"))
            assert cur_still is not None and cur_still["epoch"] == 1

            # 6. Issue valid ticket for 乙, then test WRONG TARGET claims (丙, 丁, 甲, forged args, wrong ticket).
            ticket_for_yi = bot_handoff.offer(
                d,
                db,
                sb.make_x(sid="win-jia", turn="t-off", cid="c-off"),
                sb.make_x(sid="win-yi", turn="t-dst", cid="c-dst"),
                decisions=("已核准决定",),
                todos=("已核准待办",),
            )
            for wrong_dst in (
                sb.make_x(sid="win-bing"),
                sb.make_x(sid="win-ding"),
                sb.make_x(sid="win-jia"),
                sb.make_x(sid="win-yi", project=str(sb.other_project)),
                {**sb.make_x(sid="win-yi"), "args": {"sid": "win-yi"}},
                {**sb.make_x(sid="win-yi"), "owner": "forged"},
            ):
                with self.assertRaises(ValueError):
                    bot_handoff.claim(d, db, wrong_dst, ticket_for_yi)

            for wrong_ticket in ("", "not-a-ticket", "bho-" + "0" * 64, k_jia):
                with self.assertRaises(ValueError):
                    bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), wrong_ticket)  # type: ignore[arg-type]

            # Failed claims MUST preserve old state: 甲 still holds `room` at `epoch=1` and panel key `k_jia` still works!
            cur_after_fail = bot_session.current(d, db, sb.make_x(sid="win-jia"))
            assert cur_after_fail is not None
            self.assertEqual(cur_after_fail["room"], cur_jia["room"])
            self.assertEqual(cur_after_fail["epoch"], 1)
            self.assertIsNone(bot_session.current(d, db, sb.make_x(sid="win-yi")))
            self.assertEqual(bot_session.panel(d, db, {"cmd": "view"})["key"], k_jia)

            # And the true target 乙 can still validly claim `ticket_for_yi`!
            res = bot_handoff.claim(d, db, sb.make_x(sid="win-yi", turn="yi-ok", cid="yi-cok"), ticket_for_yi)
            self.assertEqual(res["room"], cur_jia["room"])
            self.assertEqual(res["epoch"], 2)

    def test_03_expiry_close_source_mutation_and_standing_revocation(self) -> None:
        """过期、关闭后凭据不可用（源窗关/面板关/接手后关）、旧窗状态变化、重发覆盖与授权成员失效复核。"""
        sb = HandoffSandbox("expiry_and_close")
        t0 = time.time()

        # 1. Exact TTL expiry boundary (`t0 + HANDOFF_TTL_SEC`), while preserving source room.
        with mock.patch("time.time", return_value=t0):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                cur_jia, _ = sb.open_and_save_room(
                    d,
                    db,
                    sid="win-jia",
                    selected=["m_claude", "m_gemini"],
                    mode=0,
                    target="",
                )
                expired_ticket = bot_handoff.offer(
                    d,
                    db,
                    sb.make_x(sid="win-jia"),
                    sb.make_x(sid="win-yi"),
                )

        with mock.patch("time.time", return_value=t0 + bot_handoff.HANDOFF_TTL_SEC):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                with self.assertRaises(ValueError):
                    bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), expired_ticket)
                # Source room on 甲 must still be intact at epoch=1!
                still_jia = bot_session.current(d, db, sb.make_x(sid="win-jia"))
                assert still_jia is not None and still_jia["room"] == cur_jia["room"] and still_jia["epoch"] == 1
                self.assertIsNone(bot_session.current(d, db, sb.make_x(sid="win-yi")))

        # 2. Source window modifies its room (`panel save` bumps epoch) after `offer` -> stale ticket rejected!
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            t_stale_epoch = bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))
            k_panel = bot_session.panel(d, db, {"cmd": "view"})["key"]
            bot_session.panel(
                d,
                db,
                {"cmd": "save", "key": k_panel, "selected": ["m_claude"], "mode": 0, "target": ""},
            )
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_stale_epoch)
            cur_ep2 = bot_session.current(d, db, sb.make_x(sid="win-jia"))
            assert cur_ep2 is not None and cur_ep2["epoch"] == 2

            # 3. Re-offering from 甲 to 丁 supersedes prior unredeemed ticket to 乙.
            t_first_yi = bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))
            t_second_ding = bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-ding"))
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_first_yi)

            # 4. Target 丁 opens & saves its own active room before claiming `t_second_ding` -> rejected, neither overwritten!
            cur_ding_own, k_ding = sb.open_and_save_room(
                d,
                db,
                sid="win-ding",
                selected=["m_deepseek"],
                mode=2,
                target="",
                turn="ding-own-1",
                cid="ding-own-c1",
            )
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-ding"), t_second_ding)
            assert bot_session.current(d, db, sb.make_x(sid="win-jia"))["room"] == cur_jia["room"]  # type: ignore[index]
            assert bot_session.current(d, db, sb.make_x(sid="win-ding"))["room"] == cur_ding_own["room"]  # type: ignore[index]
            bot_session.panel(d, db, {"cmd": "close", "key": k_ding})

            # 5. Standing / member / permission changes between `offer` and `claim` block `claim` cleanly.
            t_check = bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))

            # 5a. Selected member unavailable
            saved_members = copy.deepcopy(self.fake_roster.members)
            self.fake_roster.members = [m for m in self.fake_roster.members if m["id"] != "m_claude"]
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_check)
            self.fake_roster.members = saved_members

            # 5b. Destination route resolution fails
            self.fake_roster.fail_resolve_sids.add("win-yi")
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_check)
            self.fake_roster.fail_resolve_sids.clear()

            # 5c. Handoff permission revoked after offer
            d["panelActive"]["flags"][4] = False
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_check)
            d["panelActive"]["flags"][4] = True

            # 5d. Workshop paused or rev bumped after offer
            d["paused"] = True
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_check)
            d["paused"] = False

            d["rev"] += 1
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_check)
            d["rev"] -= 1

            # 6. Close invalidates credentials ("关闭后凭据不可用"):
            # 6a. Source closes in chat BEFORE claim -> ticket unusable!
            bot_session.guide(
                d,
                db,
                sb.make_x(sid="win-jia", turn="jia-close-1", cid="jia-cc1", text="关闭 Bot 模式", is_guide=True),
            )
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_check)
            with self.assertRaises(ValueError):
                bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))

            # 6b. Re-open on 甲, offer to 乙, then close via `panel(close)` BEFORE claim -> ticket unusable!
            _, k_reopen = sb.open_and_save_room(
                d,
                db,
                sid="win-jia",
                selected=["m_gemini"],
                mode=0,
                target="",
                turn="jia-reopen-2",
                cid="jia-rc2",
            )
            t_panel_closed = bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))
            bot_session.panel(d, db, {"cmd": "close", "key": k_reopen})
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_panel_closed)

            # 6c. Re-open on 甲, offer & 乙 claims, then 乙 closes Bot mode -> 乙 credentials & offer unusable!
            sb.open_and_save_room(
                d,
                db,
                sid="win-jia",
                selected=["m_gemini"],
                mode=0,
                target="",
                turn="jia-reopen-3",
                cid="jia-rc3",
            )
            t_ok = bot_handoff.offer(d, db, sb.make_x(sid="win-jia"), sb.make_x(sid="win-yi"))
            bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_ok)
            bot_session.guide(
                d,
                db,
                sb.make_x(sid="win-yi", turn="yi-close-1", cid="yi-cc1", text="关闭 Bot 模式", is_guide=True),
            )
            self.assertIsNone(bot_session.current(d, db, sb.make_x(sid="win-yi")))
            with self.assertRaises(ValueError):
                bot_handoff.offer(d, db, sb.make_x(sid="win-yi"), sb.make_x(sid="win-bing"))
            with self.assertRaises(ValueError):
                bot_handoff.claim(d, db, sb.make_x(sid="win-yi"), t_ok)

    def test_04_duplicate_replay_and_concurrent_begin_immediate_races(self) -> None:
        """重复接手拦截与多线程真实 SQLite BEGIN IMMEDIATE 并发竞争验证（双连接抢领 + 关闭与接手并发）。"""
        # Part A: Sequential duplicate replay & standalone connection `BEGIN IMMEDIATE` / rollback.
        sb_dup = HandoffSandbox("duplicate_and_standalone")
        with L.use_home(sb_dup.home), L.store(with_db=True) as (d, db):
            cur_jia, _ = sb_dup.open_and_save_room(
                d,
                db,
                sid="win-jia",
                selected=["m_claude", "m_gemini"],
                mode=1,
                target="m_claude",
            )
            d_snap = copy.deepcopy(d)

        # Offer and claim using standalone SQLite connection (where `db.in_transaction` starts False,
        # directly exercising `bot_handoff._atomic_immediate`'s `BEGIN IMMEDIATE` + `COMMIT` / `ROLLBACK`).
        db_path = sb_dup.home / "legion.sqlite3"
        with L.use_home(sb_dup.home):
            conn = sqlite3.connect(db_path, timeout=6.0, isolation_level=None)
            try:
                self.assertFalse(conn.in_transaction)
                ticket = bot_handoff.offer(
                    d_snap,
                    conn,
                    sb_dup.make_x(sid="win-jia"),
                    sb_dup.make_x(sid="win-yi"),
                    decisions=("独立连接事务校验",),
                )
                self.assertFalse(conn.in_transaction)

                # Failed claim rolls back cleanly leaving `in_transaction == False`.
                with self.assertRaises(ValueError):
                    bot_handoff.claim(d_snap, conn, sb_dup.make_x(sid="win-bing"), ticket)
                self.assertFalse(conn.in_transaction)

                first = bot_handoff.claim(d_snap, conn, sb_dup.make_x(sid="win-yi"), ticket)
                self.assertFalse(conn.in_transaction)
                self.assertEqual(first["room"], cur_jia["room"])
                self.assertEqual(first["epoch"], 2)

                # Immediate duplicate claim MUST fail without bumping epoch!
                with self.assertRaises(ValueError):
                    bot_handoff.claim(d_snap, conn, sb_dup.make_x(sid="win-yi"), ticket)
                cur_yi = bot_session.current(d_snap, conn, sb_dup.make_x(sid="win-yi"))
                assert cur_yi is not None and cur_yi["epoch"] == 2
            finally:
                conn.close()

            # Also verify default `sqlite3.connect(db_path)` (`isolation_level=""`) and handoff into a window
            # that previously had a CLOSED (`active=0`) room (`win-ding`).
            with L.store(with_db=True) as (d_tmp, db_tmp):
                _, k_d_tmp = sb_dup.open_and_save_room(
                    d_tmp,
                    db_tmp,
                    sid="win-ding",
                    selected=["m_deepseek"],
                    mode=0,
                    target="",
                )
                bot_session.panel(d_tmp, db_tmp, {"cmd": "close", "key": k_d_tmp})

            conn_default = sqlite3.connect(db_path, timeout=6.0)
            try:
                t_to_closed_ding = bot_handoff.offer(
                    d_snap,
                    conn_default,
                    sb_dup.make_x(sid="win-yi"),
                    sb_dup.make_x(sid="win-ding"),
                    decisions=({"id": "01", "text": "编号获准决定", "share": True}, {"id": "02", "text": "未共享", "share": False}),
                )
                with self.assertRaises(ValueError):
                    bot_handoff.claim(d_snap, conn_default, sb_dup.make_x(sid="win-bing"), t_to_closed_ding)
                res_ding = bot_handoff.claim(d_snap, conn_default, sb_dup.make_x(sid="win-ding"), t_to_closed_ding)
                self.assertEqual(res_ding["room"], cur_jia["room"])
                self.assertEqual(res_ding["epoch"], 3)
                self.assertEqual(res_ding["decisions"], ["编号获准决定"])
            finally:
                conn_default.close()

        # Part B: 4-way concurrent `claim` race across 4 separate SQLite connections (`BEGIN IMMEDIATE`).
        sb_race = HandoffSandbox("concurrent_claim_race")
        with L.use_home(sb_race.home), L.store(with_db=True) as (d, db):
            cur_race, _ = sb_race.open_and_save_room(
                d,
                db,
                sid="win-jia",
                selected=["m_claude"],
                mode=0,
                target="",
            )
            race_ticket = bot_handoff.offer(
                d,
                db,
                sb_race.make_x(sid="win-jia"),
                sb_race.make_x(sid="win-yi"),
                decisions=("并发唯一胜出",),
                todos=("禁止双倍纪元",),
            )
            d_race_snap = copy.deepcopy(d)

        race_db_path = sb_race.home / "legion.sqlite3"
        num_workers = 4
        barrier = threading.Barrier(num_workers)
        successes: list[dict[str, Any]] = []
        errors: list[Exception] = []
        res_lock = threading.Lock()

        def claim_worker(idx: int) -> None:
            with L.use_home(sb_race.home):
                c = sqlite3.connect(race_db_path, timeout=6.0, isolation_level=None)
                try:
                    barrier.wait(timeout=5.0)
                    out = bot_handoff.claim(
                        copy.deepcopy(d_race_snap),
                        c,
                        sb_race.make_x(sid="win-yi", turn=f"yi-race-{idx}", cid=f"yi-cr-{idx}"),
                        race_ticket,
                    )
                    with res_lock:
                        successes.append(out)
                except Exception as exc:  # noqa: BLE001
                    with res_lock:
                        errors.append(exc)
                finally:
                    c.close()

        threads = [threading.Thread(target=claim_worker, args=(i,)) for i in range(num_workers)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10.0)
            self.assertFalse(t.is_alive())

        self.assertEqual(len(successes), 1, f"Expected exactly 1 winner, got {len(successes)} (errors={errors!r})")
        self.assertEqual(len(errors), num_workers - 1)
        for err in errors:
            self.assertIsInstance(err, ValueError)
        self.assertEqual(successes[0]["room"], cur_race["room"])
        self.assertEqual(successes[0]["epoch"], 2)

        with L.use_home(sb_race.home), L.store(with_db=True) as (d, db):
            self.assertIsNone(bot_session.current(d, db, sb_race.make_x(sid="win-jia")))
            winner_cur = bot_session.current(d, db, sb_race.make_x(sid="win-yi"))
            assert winner_cur is not None
            self.assertEqual(winner_cur["room"], cur_race["room"])
            self.assertEqual(winner_cur["epoch"], 2)

        # Part C: Concurrent `claim(乙)` vs `guide("关闭 Bot 模式")` on `甲` via `L.store(with_db=True)`.
        sb_close_race = HandoffSandbox("concurrent_close_vs_claim")
        with L.use_home(sb_close_race.home), L.store(with_db=True) as (d, db):
            cur_cr, _ = sb_close_race.open_and_save_room(
                d,
                db,
                sid="win-jia",
                selected=["m_gemini"],
                mode=0,
                target="",
            )
            cr_ticket = bot_handoff.offer(
                d,
                db,
                sb_close_race.make_x(sid="win-jia"),
                sb_close_race.make_x(sid="win-yi"),
            )

        pair_barrier = threading.Barrier(2)
        claim_outcome: dict[str, Any] = {}
        close_outcome: dict[str, Any] = {}

        def run_claim() -> None:
            pair_barrier.wait(timeout=5.0)
            try:
                with L.use_home(sb_close_race.home), L.store(with_db=True) as (d_local, db_local):
                    claim_outcome["res"] = bot_handoff.claim(
                        d_local,
                        db_local,
                        sb_close_race.make_x(sid="win-yi", turn="yi-cr", cid="yi-ccr"),
                        cr_ticket,
                    )
            except Exception as exc:  # noqa: BLE001
                claim_outcome["err"] = exc

        def run_close() -> None:
            pair_barrier.wait(timeout=5.0)
            try:
                with L.use_home(sb_close_race.home), L.store(with_db=True) as (d_local, db_local):
                    close_outcome["res"] = bot_session.guide(
                        d_local,
                        db_local,
                        sb_close_race.make_x(
                            sid="win-jia",
                            turn="jia-cr-close",
                            cid="jia-ccr",
                            text="关闭 Bot 模式",
                            is_guide=True,
                        ),
                    )
            except Exception as exc:  # noqa: BLE001
                close_outcome["err"] = exc

        t_claim = threading.Thread(target=run_claim)
        t_close = threading.Thread(target=run_close)
        t_claim.start()
        t_close.start()
        t_claim.join(timeout=10.0)
        t_close.join(timeout=10.0)
        self.assertNotIn("err", close_outcome)

        with L.use_home(sb_close_race.home), L.store(with_db=True) as (d, db):
            jia_final = bot_session.current(d, db, sb_close_race.make_x(sid="win-jia"))
            yi_final = bot_session.current(d, db, sb_close_race.make_x(sid="win-yi"))
            self.assertIsNone(jia_final)
            if "res" in claim_outcome:
                # `claim` committed before `close`: 乙 owns active room at epoch=2, 甲's subsequent close didn't touch 乙.
                assert yi_final is not None
                self.assertEqual(yi_final["room"], cur_cr["room"])
                self.assertEqual(yi_final["epoch"], 2)
            else:
                # `close` committed before `claim`: `claim` failed with ValueError and room remained closed everywhere.
                self.assertIsInstance(claim_outcome.get("err"), ValueError)
                self.assertIsNone(yi_final)


if __name__ == "__main__":
    unittest.main(verbosity=2)
