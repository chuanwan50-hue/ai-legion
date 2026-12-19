"""Offline isolated verification for `源码/core/bot_session.py`.

- Uses ONLY workspace-local `验证/iso_bot_session/` (never system temp dirs or personal files).
- Never deletes any file or directory.
- Blocks all outbound network sockets and installs a synthetic `bot_roster` test double.
- Run with: `python3.12 -B -m unittest -v 验证/test_bot_session.py`
"""

from __future__ import annotations

import ast
import copy
import os
import socket
import subprocess
import sys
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

ISO_ROOT = (VERIFY_DIR / "iso_bot_session").resolve()
ISO_ROOT.mkdir(parents=True, exist_ok=True)
RUN_ROOT = ISO_ROOT / f"run_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}_{uuid.uuid4().hex[:6]}"
RUN_ROOT.mkdir(parents=True, exist_ok=False)


def _blocked_socket(*_args: Any, **_kwargs: Any) -> Any:
    raise AssertionError("Network access is strictly forbidden in test_bot_session")



import beaver_live  # noqa: E402
import bot_session  # noqa: E402
import clients as _clients  # noqa: E402
import legion as L  # noqa: E402
import native_hosts as NH  # noqa: E402

_CASE_SEQ = 0
SENTINEL_PROMPT = "SENTINEL_USER_RAW_PROMPT_NEVER_STORE_774411"
SENTINEL_ROUTE_SECRET = "INTERNAL_ROUTE_ONLY_NEVER_IN_PANEL_OR_GUIDE_9922"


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
    """Configurable test double for the sibling `bot_roster` module."""

    def __init__(self) -> None:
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
        self.roster_calls: list[dict[str, Any]] = []
        self.resolve_calls: list[tuple[dict[str, Any], list[str]]] = []

    def as_module(self) -> types.ModuleType:
        mod = types.ModuleType("bot_roster")
        mod.roster = self.roster  # type: ignore[attr-defined]
        mod.resolve = self.resolve  # type: ignore[attr-defined]
        return mod

    def roster(self, d: dict[str, Any], x: dict[str, Any]) -> dict[str, Any]:
        assert isinstance(d, dict) and isinstance(x, dict)
        assert "text" not in x, "bot_roster must never receive raw prompt text from saved context"
        self.roster_calls.append(copy.deepcopy(x))
        return {
            "lead": copy.deepcopy(self.lead),
            "members": copy.deepcopy(self.members),
            "unavailable": copy.deepcopy(self.unavailable),
        }

    def resolve(self, d: dict[str, Any], x: dict[str, Any], ids: list[str], *, check_batch: bool = True) -> list[dict[str, Any]]:
        assert isinstance(d, dict) and isinstance(x, dict) and isinstance(ids, list)
        assert "text" not in x, "bot_roster.resolve must never receive raw prompt text from saved context"
        self.resolve_calls.append((copy.deepcopy(x), list(ids)))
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


class BotSandbox:
    """Isolated workshop ledger + synthetic Codex/Claude grants under `验证/iso_bot_session/`."""

    def __init__(self, label: str) -> None:
        self.root = _next_dir(label)
        self.home = self.root / "自测数据"
        self.fake_home = self.root / "fake_home"
        self.project = self.root / "proj_alpha"
        self.other_project = self.root / "proj_beta"
        self.home.mkdir(mode=0o700)
        self.fake_home.mkdir(mode=0o700)
        self.project.mkdir(mode=0o700)
        self.other_project.mkdir(mode=0o700)

        with L.use_home(self.home), L.store() as d:
            d["panelActive"] = _make_team("codex", "gpt-5.4", helper_kinds=("claude", "agy"))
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
        sid: str = "sess-win-a",
        turn: str = "turn-001",
        cid: str = "call-001",
        instance: str = "inst-001",
        text: str | None = "打开 Bot 模式",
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


class BotSessionTests(unittest.TestCase):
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
        src_path = CORE_DIR / "bot_session.py"
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        banned_Top_imports = {"bot_roster", "urllib", "http", "socket", "subprocess", "shutil"}
        banned_attrs = {"unlink", "remove", "rmdir", "rmtree", "removedirs"}

        top_imports: set[str] = set()
        for node in tree.body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top_imports.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                top_imports.add(node.module.split(".")[0])
        self.assertTrue(top_imports.isdisjoint(banned_Top_imports), f"Forbidden top-level imports: {top_imports}")

        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, banned_attrs, f"Forbidden file-deletion call: {node.attr}")

        # Importing bot_session in a clean Python 3.12 process without bot_roster present must succeed.
        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    "import sys; "
                    f"sys.path.insert(0, {str(CORE_DIR)!r}); "
                    "import bot_session; "
                    "assert 'bot_roster' not in sys.modules; "
                    "assert callable(bot_session.guide) and callable(bot_session.panel) and callable(bot_session.current)"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_01_utterance_matching_and_codex_only_gate(self) -> None:
        sb = BotSandbox("utterance_and_hosts")

        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            # Non-Codex hosts never take effect even when saying "打开 Bot 模式".
            for non_codex in ("claude", "codebuddy", "qwen", "agy", "opencode", None):
                x_other = sb.make_x(
                    host=non_codex,
                    grant="nh-claude-" + "a" * 32 if non_codex == "claude" else sb.grant_id,
                    model="claude/claude-sonnet-4-5" if non_codex == "claude" else "codex/gpt-5.4",
                    text="打开 Bot 模式",
                )
                self.assertIsNone(bot_session.guide(d, db, x_other))
                self.assertIsNone(bot_session.current(d, db, x_other))

            self.assertEqual(
                bot_session.panel(d, db, {"cmd": "view"}),
                {"key": "", "note": "请在目标聊天说“打开 Bot 模式”"},
            )

            # Invalid/spoofed host string must raise ValueError.
            with self.assertRaises(ValueError):
                bot_session.guide(d, db, sb.make_x(host="CODEX", text="打开 Bot 模式"))

            # Non-exact sentences must NOT open Bot mode.
            self.assertEqual(bot_session._classify_utterance("打开机器人模式"), "ambiguous")
            choice = bot_session.guide(
                d,
                db,
                sb.make_x(turn="ambiguous", cid="c-ambiguous", text="打开机器人模式"),
            )
            self.assertEqual(choice["choice_required"], True)
            self.assertEqual(choice["choices"], [{"id": "beaver", "name": "河狸工坊 Bot"}])
            non_open_phrases = (
                "",
                "   ",
                "请打开 Bot 模式",
                "帮我打开 Bot 模式",
                "不要打开 Bot 模式",
                "打开 Bot 模式？",
                "打开 Bot 模式?",
                "打开 Bot 模式 顺便写代码",
                "打开 Bot 模式\n第二行",
                SENTINEL_PROMPT,
            )
            for idx, phrase in enumerate(non_open_phrases):
                res = bot_session.guide(d, db, sb.make_x(turn=f"neg-{idx}", cid=f"cneg-{idx}", text=phrase))
                self.assertIsNone(res, f"Unexpected match for {phrase!r}")
            self.assertEqual(
                bot_session.panel(d, db, {"cmd": "view"}),
                {"key": "", "note": "请在目标聊天说“打开 Bot 模式”"},
            )

        # Accepted open/close utterances (spaces, case, trailing punctuation).
        open_variants = (
            "打开 Bot 模式",
            "打开Bot模式",
            "  打开  bot   模式。 ",
            "打开 BOT 模式!",
            "打开　bOt　模式！\n",
            "打开 bot 模式~",
            "打开 Bot 模式…",
            "打开BOT模式。",
            "BOT模式启动",
            "让当前 Codex 对话进入 BOT 模式",
            "打开河狸工坊",
        )
        close_variants = (
            "关闭 Bot 模式",
            "关闭bot模式",
            "  关闭 BOT 模式。 ",
            "关闭 Bot 模式！",
            "关闭 bot 模式!",
            "关闭 Bot 模式~",
            "关闭　Bot　模式；",
            "关闭BOT模式。",
            "关闭河狸工坊",
            "让当前 Codex 对话退出 BOT 模式",
            "关闭河狸工坊 Bot",
        )
        for idx, (open_txt, close_txt) in enumerate(zip(open_variants, close_variants, strict=True)):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                opened = bot_session.guide(
                    d,
                    db,
                    sb.make_x(sid=f"s-var-{idx}", turn="t-open", cid="c-open", text=open_txt, is_guide=True),
                )
                assert opened is not None
                self.assertTrue(opened["pending"])
                self.assertTrue(opened["label"])
                v = bot_session.panel(d, db, {"cmd": "view"})
                self.assertEqual(v["label"], opened["label"])

                # Non-exact close phrases must NOT close or clear the pending ticket.
                still = bot_session.guide(
                    d,
                    db,
                    sb.make_x(sid=f"s-var-{idx}", turn="t-not-close", cid="c-nc", text="不要关闭 Bot 模式"),
                )
                self.assertIsNone(still)
                still_q = bot_session.guide(
                    d,
                    db,
                    sb.make_x(sid=f"s-var-{idx}", turn="t-q-close", cid="c-qc", text="关闭 Bot 模式？"),
                )
                self.assertIsNone(still_q)
                self.assertEqual(bot_session.panel(d, db, {"cmd": "view"})["key"], v["key"])

                closed = bot_session.guide(
                    d,
                    db,
                    sb.make_x(sid=f"s-var-{idx}", turn="t-close", cid="c-close", text=close_txt, is_guide=True),
                )
                assert closed is not None
                self.assertFalse(closed["on"])
                self.assertEqual(
                    bot_session.panel(d, db, {"cmd": "view"}),
                    {"key": "", "note": "请在目标聊天说“打开 Bot 模式”"},
                )

    def test_02_same_turn_no_reopen_no_raw_text_stored_and_d_untouched(self) -> None:
        sb = BotSandbox("same_turn_and_privacy")
        t0 = 1_760_000_000.0

        with mock.patch("bot_session.time.time", return_value=t0):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                d_before = copy.deepcopy(d)
                g1 = bot_session.guide(
                    d,
                    db,
                    sb.make_x(sid="priv-sess-99", turn="turn-A", cid="cid-1", text="打开 Bot 模式", is_guide=True),
                )
                assert g1 is not None
                v1 = bot_session.panel(d, db, {"cmd": "view"})
                self.assertEqual(d, d_before)

        # Advance 45s inside the SAME turn: repeat guide must NOT rotate key, label, or extend TTL.
        with mock.patch("bot_session.time.time", return_value=t0 + 45.0):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                g2 = bot_session.guide(
                    d,
                    db,
                    sb.make_x(sid="priv-sess-99", turn="turn-A", cid="cid-2", text="  打开 bot 模式。 ", is_guide=True),
                )
                assert g2 is not None
                self.assertEqual(g2["label"], g1["label"])
                self.assertEqual(g2["expires"], g1["expires"])
                v2 = bot_session.panel(d, db, {"cmd": "view"})
                self.assertEqual(v2["key"], v1["key"])
                self.assertEqual(v2["label"], v1["label"])

                # Tampering utterance category within the exact same turn must be rejected.
                with self.assertRaises(ValueError):
                    bot_session.guide(
                        d,
                        db,
                        sb.make_x(sid="priv-sess-99", turn="turn-A", cid="cid-3", text="关闭 Bot 模式"),
                    )

                # If closed during turn-A, another repeat guide in turn-A must NOT re-open a ticket.
                closed_view = bot_session.panel(d, db, {"cmd": "close", "key": v2["key"]})
                self.assertEqual(closed_view, {"key": "", "note": "请在目标聊天说“打开 Bot 模式”"})

                g3 = bot_session.guide(
                    d,
                    db,
                    sb.make_x(sid="priv-sess-99", turn="turn-A", cid="cid-4", text="打开 Bot 模式"),
                )
                assert g3 is not None
                self.assertFalse(g3["pending"])
                self.assertFalse(g3["on"])
                self.assertEqual(
                    bot_session.panel(d, db, {"cmd": "view"}),
                    {"key": "", "note": "请在目标聊天说“打开 Bot 模式”"},
                )

                # Send a sensitive user text in turn-B and verify it is never persisted anywhere.
                self.assertIsNone(
                    bot_session.guide(
                        d,
                        db,
                        sb.make_x(sid="priv-sess-99", turn="turn-B", cid="cid-5", text=SENTINEL_PROMPT),
                    )
                )
                self.assertEqual(d, d_before)

        # Label must be short privacy-free code without sid/project/grant leakage.
        self.assertEqual(len(g1["label"]), 6)
        self.assertNotIn("priv", g1["label"].lower())
        self.assertNotIn("proj", g1["label"].lower())

        # Raw bytes on disk must NOT contain user prompt texts ("打开 Bot 模式" or SENTINEL_PROMPT).
        for suffix in ("", "-wal", "-journal"):
            db_file = sb.home / f"legion.sqlite3{suffix}"
            if db_file.exists():
                blob = db_file.read_bytes()
                self.assertNotIn(SENTINEL_PROMPT.encode("utf-8"), blob)
                self.assertNotIn("打开 Bot 模式".encode("utf-8"), blob)

    def test_03_panel_lifecycle_key_rotation_room_stability_and_epoch(self) -> None:
        sb = BotSandbox("panel_lifecycle")

        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            d_snap = copy.deepcopy(d)
            # Ordinary chat must never auto-claim the panel.
            x_a = sb.make_x(sid="win-main", turn="t0", cid="c0", text="帮我检查一下架构")
            self.assertIsNone(bot_session.guide(d, db, x_a))
            self.assertEqual(
                bot_session.panel(d, db, {"cmd": "view", "id": 1, "op": "bot"}),
                {"key": "", "note": "请在目标聊天说“打开 Bot 模式”"},
            )

            # Explicit open request claims the panel with a 5-min pending ticket.
            opened = bot_session.guide(d, db, sb.make_x(sid="win-main", turn="t1", cid="c1", text="打开 Bot 模式"))
            assert opened is not None
            v0 = bot_session.panel(d, db, {"cmd": "view"})
            self.assertEqual(
                set(v0.keys()),
                {"key", "selecting", "label", "lead", "members", "unavailable", "selected", "mode", "target", "on"},
            )
            self.assertIs(v0["selecting"], True)
            self.assertEqual(len(v0["key"]), 64)
            self.assertEqual(v0["label"], opened["label"])
            self.assertFalse(v0["on"])
            self.assertEqual(v0["selected"], [])
            self.assertEqual(v0["mode"], 0)
            self.assertEqual(v0["target"], "")
            self.assertEqual(v0["lead"]["id"], "lead_codex")
            self.assertEqual([m["id"] for m in v0["members"]], ["m_claude", "m_gemini", "m_deepseek"])
            self.assertEqual(v0["unavailable"], [{"name": "离线测试成员", "reason": "额度已用尽"}])

            # Pending but unsaved is NOT an active saved room yet.
            self.assertIsNone(bot_session.current(d, db, sb.make_x(sid="win-main", turn="t1b", cid="c1b", text=None)))
            self.assertIsNone(
                bot_session.guide(d, db, sb.make_x(sid="win-main", turn="t1c", cid="c1c", text="还没保存时的普通消息"))
            )

            # Save #1 (mode 0 = 按需).
            v1 = bot_session.panel(
                d,
                db,
                {
                    "id": 2,
                    "op": "bot",
                    "cmd": "save",
                    "key": v0["key"],
                    "selected": ["m_claude", "m_gemini"],
                    "mode": 0,
                    "target": "",
                },
            )
            self.assertTrue(v1["on"])
            self.assertNotEqual(v1["key"], v0["key"])
            self.assertEqual(len(v1["key"]), 64)
            self.assertEqual(v1["selected"], ["m_claude", "m_gemini"])
            self.assertEqual(v1["mode"], 0)
            self.assertEqual(v1["target"], "")
            self.assertNotIn(SENTINEL_ROUTE_SECRET, repr(v1))

            cur1 = bot_session.current(d, db, sb.make_x(sid="win-main", turn="t2", cid="c2", text=None))
            assert cur1 is not None
            self.assertEqual(cur1["owner"], beaver_live.owner(sb.make_x(sid="win-main", text=None)))
            self.assertEqual(cur1["selected"], ["m_claude", "m_gemini"])
            self.assertEqual(cur1["mode"], 0)
            self.assertEqual(cur1["target"], "")
            self.assertEqual(cur1["epoch"], 1)
            self.assertEqual(len(cur1["routes"]), 2)
            room_first = cur1["room"]

            # Normal chat utterance now returns active room info (without leaking internal routes).
            g_active = bot_session.guide(
                d, db, sb.make_x(sid="win-main", turn="t2-msg", cid="c2-msg", text="请大家一起讨论这个方案")
            )
            assert g_active is not None
            self.assertTrue(g_active["on"])
            self.assertEqual(g_active["room"], room_first)
            self.assertEqual(g_active["epoch"], 1)
            self.assertEqual(g_active["label"], v1["label"])
            self.assertNotIn(SENTINEL_ROUTE_SECRET, repr(g_active))

            # Save #2 (mode 1 = 点名): room stays stable, epoch -> 2, key rotates again.
            v2 = bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": v1["key"],
                    "selected": ["m_claude", "m_gemini"],
                    "mode": 1,
                    "target": "m_gemini",
                },
            )
            self.assertNotEqual(v2["key"], v1["key"])
            self.assertEqual(v2["mode"], 1)
            self.assertEqual(v2["target"], "m_gemini")
            cur2 = bot_session.current(d, db, sb.make_x(sid="win-main", turn="t3", cid="c3", text=None))
            assert cur2 is not None
            self.assertEqual(cur2["room"], room_first)
            self.assertEqual(cur2["epoch"], 2)
            self.assertEqual(cur2["mode"], 1)
            self.assertEqual(cur2["target"], "m_gemini")

            # Save #3 (mode 2 = 全员): room stays stable, epoch -> 3, key rotates again.
            v3 = bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": v2["key"],
                    "selected": ["m_deepseek"],
                    "mode": 2,
                    "target": "",
                },
            )
            self.assertNotEqual(v3["key"], v2["key"])
            cur3 = bot_session.current(d, db, sb.make_x(sid="win-main", turn="t4", cid="c4", text=None))
            assert cur3 is not None
            self.assertEqual(cur3["room"], room_first)
            self.assertEqual(cur3["epoch"], 3)
            self.assertEqual(cur3["selected"], ["m_deepseek"])
            self.assertEqual(cur3["mode"], 2)

            # Close via panel: disables room and clears panel view.
            closed = bot_session.panel(d, db, {"id": 9, "op": "bot", "cmd": "close", "key": v3["key"]})
            self.assertEqual(closed, {"key": "", "note": "请在目标聊天说“打开 Bot 模式”"})
            self.assertIsNone(bot_session.current(d, db, sb.make_x(sid="win-main", turn="t5", cid="c5", text=None)))
            self.assertIsNone(
                bot_session.guide(d, db, sb.make_x(sid="win-main", turn="t5b", cid="c5b", text="关闭后的普通消息"))
            )

            # Re-opening and saving after close starts a new collaboration with a fresh room id and epoch=1.
            bot_session.guide(d, db, sb.make_x(sid="win-main", turn="t6", cid="c6", text="打开 Bot 模式"))
            v_new = bot_session.panel(d, db, {"cmd": "view"})
            bot_session.panel(
                d,
                db,
                {"cmd": "save", "key": v_new["key"], "selected": ["m_claude"], "mode": 0, "target": ""},
            )
            cur_new = bot_session.current(d, db, sb.make_x(sid="win-main", turn="t7", cid="c7", text=None))
            assert cur_new is not None
            self.assertNotEqual(cur_new["room"], room_first)
            self.assertEqual(cur_new["epoch"], 1)
            self.assertEqual(d, d_snap)

    def test_04_multi_window_independent_pending_and_saved_rooms(self) -> None:
        sb = BotSandbox("multi_window")

        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            # Window A opens a pending selection ticket.
            ga = bot_session.guide(d, db, sb.make_x(sid="win-A", turn="a1", cid="ca1", text="打开 Bot 模式"))
            assert ga is not None and ga["pending"]
            va = bot_session.panel(d, db, {"cmd": "view"})

            gb = bot_session.guide(d, db, sb.make_x(sid="win-B", turn="b1", cid="cb1", text="打开 Bot 模式"))
            self.assertTrue(gb["pending"])
            self.assertFalse(gb["busy"])
            choose = lambda code: bot_session.panel(d, db, {"cmd":"windows","focus":code})
            multi = choose("")
            self.assertFalse(multi["key"])
            self.assertEqual(len(multi["windows"]), 2)
            self.assertEqual(choose(ga["label"])["key"], va["key"])
            vb = choose(gb["label"])
            self.assertNotEqual(vb["key"], va["key"])
            self.assertEqual(set(multi["windows"][0]), {"label","host","selecting"})
            with self.assertRaises(ValueError):
                bot_session.panel(d, db, {"cmd":"close","key":gb["label"]})
            self.assertFalse(choose("AAAAAA" if "AAAAAA" not in (ga["label"],gb["label"]) else "BBBBBB")["key"])

            va_saved = bot_session.panel(
                d,
                db,
                {"cmd": "save", "key": va["key"], "selected": ["m_claude"], "mode": 0, "target": ""},
            )
            self.assertTrue(va_saved["on"])

            self.assertEqual(choose(gb["label"])["key"], vb["key"])
            self.assertFalse(choose(ga["label"])["selecting"])
            self.assertEqual(vb["label"], gb["label"])
            self.assertFalse(vb["on"])
            self.assertEqual(vb["selected"], [])

            # Window A's saved state remains completely independent and active!
            cur_a = bot_session.current(d, db, sb.make_x(sid="win-A", turn="a2", cid="ca2", text=None))
            assert cur_a is not None
            self.assertEqual(cur_a["selected"], ["m_claude"])
            self.assertEqual(cur_a["epoch"], 1)

            # Save Window B with different members/mode.
            vb_saved = bot_session.panel(
                d,
                db,
                {"cmd": "save", "key": vb["key"], "selected": ["m_gemini"], "mode": 1, "target": "m_gemini"},
            )
            self.assertTrue(vb_saved["on"])

            cur_a2 = bot_session.current(d, db, sb.make_x(sid="win-A", turn="a3", cid="ca3", text=None))
            cur_b2 = bot_session.current(d, db, sb.make_x(sid="win-B", turn="b3", cid="cb3", text=None))
            assert cur_a2 is not None and cur_b2 is not None
            self.assertNotEqual(cur_a2["room"], cur_b2["room"])
            self.assertNotEqual(cur_a2["owner"], cur_b2["owner"])
            self.assertEqual(cur_a2["selected"], ["m_claude"])
            self.assertEqual(cur_b2["selected"], ["m_gemini"])

            # Window A explicitly re-opens panel to adjust its own room -> preloads A's active room, keeps room_A stable.
            ga_reopen = bot_session.guide(d, db, sb.make_x(sid="win-A", turn="a4", cid="ca4", text="打开 Bot 模式"))
            assert ga_reopen is not None and ga_reopen["on"] and not ga_reopen["pending"]
            self.assertEqual(ga_reopen["label"], ga["label"])
            va_edit = choose(ga["label"])
            self.assertTrue(va_edit["on"])
            self.assertEqual(va_edit["selected"], ["m_claude"])
            bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": va_edit["key"],
                    "selected": ["m_claude", "m_deepseek"],
                    "mode": 2,
                    "target": "",
                },
            )
            cur_a3 = bot_session.current(d, db, sb.make_x(sid="win-A", turn="a5", cid="ca5", text=None))
            assert cur_a3 is not None
            self.assertEqual(cur_a3["room"], cur_a["room"])
            self.assertEqual(cur_a3["epoch"], 2)

            # Closing Window B in chat stops ONLY Window B; Window A and panel (currently on A) stay alive!
            close_b = bot_session.guide(d, db, sb.make_x(sid="win-B", turn="b4", cid="cb4", text="关闭 Bot 模式"))
            assert close_b is not None and not close_b["on"]
            self.assertIsNone(bot_session.current(d, db, sb.make_x(sid="win-B", turn="b5", cid="cb5", text=None)))
            self.assertIsNotNone(bot_session.current(d, db, sb.make_x(sid="win-A", turn="a6", cid="ca6", text=None)))
            self.assertTrue(bot_session.panel(d, db, {"cmd": "view"})["on"])

    def test_05_reject_self_reported_identity_and_envelope_violations(self) -> None:
        sb = BotSandbox("anti_spoofing")

        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            # Model self-reporting identity in x or x['args'] must be rejected.
            bad_x_cases: list[Any] = [
                None,
                "not-a-dict",
                {},
                {"text": "打开 Bot 模式"},
                {**sb.make_x(), "owner": "forged-owner"},
                {**sb.make_x(), "key": "a" * 64},
                {**sb.make_x(), "room": "room-forged"},
                {**sb.make_x(), "client": "codex"},
                {**sb.make_x(), "args": {"sid": "other-session"}},
                {**sb.make_x(), "args": {"host": "codex"}},
                {**sb.make_x(), "args": {"owner": "forged"}},
                {**sb.make_x(), "args": {"project": str(sb.project)}},
                {**sb.make_x(host=None), "args": {"host": "codex", "sid": "s1"}},
                sb.make_x(sid="../traversal"),
                sb.make_x(sid="bad\x00sid"),
                sb.make_x(turn=""),
                sb.make_x(cid=""),
                sb.make_x(instance=""),
                sb.make_x(grant="forged-grant"),
                sb.make_x(is_guide=False),
            ]
            for bad_x in bad_x_cases:
                with self.assertRaises(ValueError, msg=f"guide failed to reject {bad_x!r}"):
                    bot_session.guide(d, db, bad_x)

            for bad_cur_x in (
                {},
                {**sb.make_x(text=None), "owner": "forged"},
                {**sb.make_x(text=None), "args": {"sid": "hijack"}},
                {**sb.make_x(text=None), "args": {"room": "hijack"}},
                sb.make_x(sid="../escape", text=None),
            ):
                with self.assertRaises(ValueError, msg=f"current failed to reject {bad_cur_x!r}"):
                    bot_session.current(d, db, bad_cur_x)

            # Open a valid ticket to test panel parameter whitelist & UI anti-spoofing.
            bot_session.guide(d, db, sb.make_x(turn="t1", cid="c1", text="打开 Bot 模式"))
            v = bot_session.panel(d, db, {"cmd": "view"})
            k = v["key"]

            bad_panel_cases: list[Any] = [
                None,
                [],
                {},
                {"cmd": "unknown"},
                {"cmd": "view", "sid": "win-A"},
                {"cmd": "view", "owner": "forged"},
                {"cmd": "view", "host": "codex"},
                {"cmd": "view", "key": k},
                {"cmd": "view", "id": True},
                {"cmd": "view", "op": ""},
                {"cmd": "save", "key": k, "selected": ["m_claude"], "mode": 0},  # missing target
                {
                    "cmd": "save",
                    "key": k,
                    "selected": ["m_claude"],
                    "mode": 0,
                    "target": "",
                    "sid": "win-A",
                },
                {
                    "cmd": "save",
                    "key": k,
                    "selected": ["m_claude"],
                    "mode": 0,
                    "target": "",
                    "owner": "forged",
                },
                {
                    "cmd": "save",
                    "key": k,
                    "selected": ["m_claude"],
                    "mode": True,  # bool must not pass as int 1
                    "target": "m_claude",
                },
                {
                    "cmd": "save",
                    "key": k,
                    "selected": ("m_claude",),  # tuple instead of list
                    "mode": 0,
                    "target": "",
                },
                {"cmd": "close"},
                {"cmd": "close", "key": k, "selected": []},
                {"cmd": "close", "key": k, "sid": "win-A"},
            ]
            for bad_a in bad_panel_cases:
                with self.assertRaises(ValueError, msg=f"panel failed to reject {bad_a!r}"):
                    bot_session.panel(d, db, bad_a)

    def test_06_expiry_replay_wrong_key_and_no_auto_target_switch(self) -> None:
        sb = BotSandbox("expiry_replay_target")
        t0 = 1_770_000_000.0

        with mock.patch("bot_session.time.time", return_value=t0):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                bot_session.guide(d, db, sb.make_x(sid="win-1", turn="t1", cid="c1", text="打开 Bot 模式"))
                v = bot_session.panel(d, db, {"cmd": "view"})
                k_pending = v["key"]

                # Wrong key rejected without consuming the valid pending ticket.
                with self.assertRaises(ValueError):
                    bot_session.panel(
                        d,
                        db,
                        {"cmd": "save", "key": "f" * 64, "selected": ["m_claude"], "mode": 0, "target": ""},
                    )
                with self.assertRaises(ValueError):
                    bot_session.panel(d, db, {"cmd": "close", "key": "not-a-hex-key"})

        # At exact 5-minute boundary (t0 + 300s), ticket is expired!
        with mock.patch("bot_session.time.time", return_value=t0 + 300.0):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                self.assertEqual(
                    bot_session.panel(d, db, {"cmd": "view"}),
                    {"key": "", "note": "请在目标聊天说“打开 Bot 模式”"},
                )
                with self.assertRaises(ValueError):
                    bot_session.panel(
                        d,
                        db,
                        {"cmd": "save", "key": k_pending, "selected": ["m_claude"], "mode": 0, "target": ""},
                    )
                with self.assertRaises(ValueError):
                    bot_session.panel(d, db, {"cmd": "close", "key": k_pending})

                # Expired pending ticket no longer blocks another chat window!
                g_win2 = bot_session.guide(d, db, sb.make_x(sid="win-2", turn="w1", cid="cw1", text="打开 Bot 模式"))
                assert g_win2 is not None and g_win2["pending"]
                k1 = bot_session.panel(d, db, {"cmd": "view"})["key"]

                # Selection & "不得自动换点名" checks on save:
                invalid_saves = (
                    ([], 0, ""),  # empty selected
                    (["m_claude", "m_claude"], 0, ""),  # duplicate
                    (["lead_codex"], 0, ""),  # lead in selected
                    (["离线测试成员"], 0, ""),  # unavailable name/id
                    (["unknown_id"], 0, ""),  # unknown member
                    (["m_claude", "m_gemini"], 1, ""),  # mode=1 missing target (must NOT auto-pick!)
                    (["m_claude"], 1, "m_gemini"),  # mode=1 target not in selected (must NOT auto-switch!)
                    (["m_claude"], 0, "m_claude"),  # mode=0 non-empty target
                    (["m_claude"], 2, "m_claude"),  # mode=2 non-empty target
                    (["m_claude"], 3, ""),  # invalid mode
                )
                for sel, md, tgt in invalid_saves:
                    with self.assertRaises(ValueError, msg=f"Failed to reject {(sel, md, tgt)!r}"):
                        bot_session.panel(
                            d,
                            db,
                            {"cmd": "save", "key": k1, "selected": sel, "mode": md, "target": tgt},
                        )

                # Valid save rotates k1 -> k2.
                v_saved = bot_session.panel(
                    d,
                    db,
                    {
                        "cmd": "save",
                        "key": k1,
                        "selected": ["m_claude", "m_gemini"],
                        "mode": 1,
                        "target": "m_gemini",
                    },
                )
                k2 = v_saved["key"]

                # Replay of k1 on save or close MUST be rejected!
                with self.assertRaises(ValueError):
                    bot_session.panel(
                        d,
                        db,
                        {"cmd": "save", "key": k1, "selected": ["m_claude"], "mode": 0, "target": ""},
                    )
                with self.assertRaises(ValueError):
                    bot_session.panel(d, db, {"cmd": "close", "key": k1})

                # Saved panel survives past the initial 5-minute open-ticket window!
        with mock.patch("bot_session.time.time", return_value=t0 + 900.0):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                v_later = bot_session.panel(d, db, {"cmd": "view"})
                self.assertEqual(v_later["key"], k2)
                self.assertTrue(v_later["on"])

                # Now suppose named target m_gemini goes offline -> moved to unavailable!
                self.fake_roster.members = [m for m in self.fake_roster.members if m["id"] != "m_gemini"]
                self.fake_roster.unavailable.append({"name": "Gemini Pro", "reason": "渠道维护"})

                # Must NOT auto-switch target to m_claude in current() or panel(view) or panel(save)!
                self.assertIsNone(
                    bot_session.current(d, db, sb.make_x(sid="win-2", turn="w2", cid="cw2", text=None))
                )
                v_degraded = bot_session.panel(d, db, {"cmd": "view"})
                self.assertEqual(v_degraded["target"], "m_gemini")
                self.assertFalse(v_degraded["on"])

                with self.assertRaises(ValueError):
                    bot_session.panel(
                        d,
                        db,
                        {"cmd": "save", "key": k2, "selected": ["m_claude"], "mode": 1, "target": "m_gemini"},
                    )
                with self.assertRaises(ValueError):
                    bot_session.panel(
                        d,
                        db,
                        {"cmd": "save", "key": k2, "selected": ["m_claude"], "mode": 1, "target": ""},
                    )

                # Explicit user switch to m_claude succeeds; then close retires k3 and replay of k3 is rejected.
                v_fixed = bot_session.panel(
                    d,
                    db,
                    {"cmd": "save", "key": k2, "selected": ["m_claude"], "mode": 1, "target": "m_claude"},
                )
                k3 = v_fixed["key"]
                self.assertTrue(v_fixed["on"])
                bot_session.panel(d, db, {"cmd": "close", "key": k3})
                with self.assertRaises(ValueError):
                    bot_session.panel(d, db, {"cmd": "close", "key": k3})

    def test_07_reverify_revocation_permissions_project_lead_rev_and_ownership(self) -> None:
        def setup_saved(label: str) -> tuple[BotSandbox, str]:
            sb = BotSandbox(label)
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                bot_session.guide(d, db, sb.make_x(sid="s-main", turn="t1", cid="c1", text="打开 Bot 模式"))
                k0 = bot_session.panel(d, db, {"cmd": "view"})["key"]
                v1 = bot_session.panel(
                    d,
                    db,
                    {"cmd": "save", "key": k0, "selected": ["m_claude"], "mode": 0, "target": ""},
                )
                return sb, v1["key"]

        # 1. Revoked grant
        sb1, k1 = setup_saved("inv_revoke")
        with L.use_home(sb1.home), L.store(with_db=True) as (d, db):
            del d["nativeGrants"]["codex"]
            self.assertIsNone(bot_session.current(d, db, sb1.make_x(sid="s-main", turn="t2", text=None)))
            self.assertEqual(bot_session.panel(d, db, {"cmd": "view"})["key"], "")
            with self.assertRaises(ValueError):
                bot_session.panel(
                    d, db, {"cmd": "save", "key": k1, "selected": ["m_claude"], "mode": 0, "target": ""}
                )
            with self.assertRaises(ValueError):
                bot_session.panel(d, db, {"cmd": "close", "key": k1})

        # 2. Workshop paused
        sb2, k2 = setup_saved("inv_paused")
        with L.use_home(sb2.home), L.store(with_db=True) as (d, db):
            d["paused"] = True
            self.assertIsNone(bot_session.current(d, db, sb2.make_x(sid="s-main", turn="t2", text=None)))
            self.assertEqual(bot_session.panel(d, db, {"cmd": "view"})["key"], "")
            with self.assertRaises(ValueError):
                bot_session.panel(
                    d, db, {"cmd": "save", "key": k2, "selected": ["m_claude"], "mode": 0, "target": ""}
                )

        # 3. Permission change (dispatch flag disabled & scope changed)
        sb3, k3 = setup_saved("inv_perm")
        with L.use_home(sb3.home), L.store(with_db=True) as (d, db):
            d["panelActive"]["flags"][4] = False  # handoff flag narrowed without rev bump
            self.assertIsNone(bot_session.current(d, db, sb3.make_x(sid="s-main", turn="t2", text=None)))
            with self.assertRaises(ValueError):
                bot_session.panel(
                    d, db, {"cmd": "save", "key": k3, "selected": ["m_claude"], "mode": 0, "target": ""}
                )
            d["panelActive"]["flags"][4] = True
            d["panelActive"]["flags"][1] = False  # dispatch flag disabled: normal chat guide returns None, not crash!
            self.assertIsNone(
                bot_session.guide(d, db, sb3.make_x(sid="s-main", turn="t3", cid="c3", text="普通独做对话"))
            )
            with self.assertRaises(ValueError):
                bot_session.guide(d, db, sb3.make_x(sid="s-main", turn="t4", cid="c4", text="打开 Bot 模式"))

        # 4. Project identity change
        sb4, k4 = setup_saved("inv_project")
        with L.use_home(sb4.home), L.store(with_db=True) as (d, db):
            # Tamper recorded project identity in grant or pass unregistered project
            self.assertIsNone(
                bot_session.current(
                    d, db, sb4.make_x(sid="s-main", turn="t2", project=str(sb4.other_project), text=None)
                )
            )
            d["nativeGrants"]["codex"]["projects"][str(sb4.project)]["identity"] = [0, 0]
            self.assertIsNone(bot_session.current(d, db, sb4.make_x(sid="s-main", turn="t3", text=None)))
            with self.assertRaises(ValueError):
                bot_session.panel(
                    d, db, {"cmd": "save", "key": k4, "selected": ["m_claude"], "mode": 0, "target": ""}
                )

        # 5. Lead change (both via roster lead.id and via panelActive lead model)
        sb5, k5 = setup_saved("inv_lead")
        with L.use_home(sb5.home), L.store(with_db=True) as (d, db):
            self.fake_roster.lead = {"id": "lead_new", "name": "New Lead", "detail": "codex/gpt-5.5"}
            self.assertIsNone(bot_session.current(d, db, sb5.make_x(sid="s-main", turn="t2", text=None)))
            self.assertEqual(bot_session.panel(d, db, {"cmd": "view"})["key"], "")
            with self.assertRaises(ValueError):
                bot_session.panel(
                    d, db, {"cmd": "save", "key": k5, "selected": ["m_claude"], "mode": 0, "target": ""}
                )

        # 6. rev change (and x['rev'] mismatch)
        self.fake_roster.lead = {"id": "lead_codex", "name": "Codex 主导", "detail": "codex/gpt-5.4"}
        sb6, k6 = setup_saved("inv_rev")
        with L.use_home(sb6.home), L.store(with_db=True) as (d, db):
            self.assertIsNone(bot_session.current(d, db, sb6.make_x(sid="s-main", turn="t2", rev=999, text=None)))
            d["rev"] += 1
            self.assertIsNone(bot_session.current(d, db, sb6.make_x(sid="s-main", turn="t3", text=None)))
            self.assertIsNone(
                bot_session.guide(d, db, sb6.make_x(sid="s-main", turn="t3g", cid="c3g", text="版本变化后的普通消息"))
            )
            self.assertEqual(bot_session.panel(d, db, {"cmd": "view"})["key"], "")
            with self.assertRaises(ValueError):
                bot_session.panel(
                    d, db, {"cmd": "save", "key": k6, "selected": ["m_claude"], "mode": 0, "target": ""}
                )

        # 7. bot_roster.resolve failure & DB ownership tamper re-check
        sb7, _k7 = setup_saved("inv_resolve_and_owner")
        with L.use_home(sb7.home), L.store(with_db=True) as (d, db):
            self.fake_roster.fail_resolve_ids.add("m_claude")
            self.assertIsNone(bot_session.current(d, db, sb7.make_x(sid="s-main", turn="t2", text=None)))
            self.fake_roster.fail_resolve_ids.clear()
            self.assertIsNotNone(bot_session.current(d, db, sb7.make_x(sid="s-main", turn="t3", text=None)))

            # Tamper stored sid in bot_rooms while keeping primary key owner: ownership re-check must catch it!
            db.execute("UPDATE bot_rooms SET sid = 'tampered-sid'")
            self.assertIsNone(bot_session.current(d, db, sb7.make_x(sid="s-main", turn="t4", text=None)))


if __name__ == "__main__":
    unittest.main(verbosity=2)
