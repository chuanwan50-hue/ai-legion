"""Offline isolated verification for `源码/core/bot_discuss.py`.

- Uses ONLY workspace-local `验证/iso_bot_discuss/` (never system temp dirs or personal files).
- Never deletes any file or directory.
- Blocks all outbound network sockets and uses a synthetic `bot_roster` test double matching `test_bot_session`.
- Run with: `python3.12 -B -m unittest -v 验证/test_bot_discuss.py`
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

ISO_ROOT = (VERIFY_DIR / "iso_bot_discuss").resolve()
ISO_ROOT.mkdir(parents=True, exist_ok=True)
RUN_ROOT = ISO_ROOT / f"run_{time.strftime('%Y%m%d_%H%M%S')}_{os.getpid()}_{uuid.uuid4().hex[:6]}"
RUN_ROOT.mkdir(parents=True, exist_ok=False)


def _blocked_network(*_args: Any, **_kwargs: Any) -> Any:
    raise AssertionError("Network access is strictly forbidden in test_bot_discuss")




import beaver_live  # noqa: E402
import beaver_view  # noqa: E402
import bot_discuss  # noqa: E402
import bot_session  # noqa: E402
import clients as _clients  # noqa: E402
import legion as L  # noqa: E402
import native_hosts as NH  # noqa: E402

_CASE_SEQ = 0
SENTINEL_PRIVATE = "SENTINEL_UNMARKED_PRIVATE_LINE_883322"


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
    helper_kinds: tuple[str, ...] = ("claude", "agy", "codebuddy"),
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
    return {
        "kinds": kinds,
        "r": [lead_idx, order[0] if order else -1, -1],
        "enabled": enabled,
        "roles": roles,
        "catalog": [[defaults[k]] for k in kinds],
        "model": [[[0, 2]] * 4 for _ in range(4)],
        "audits": [0, 0, 0, 0],
        "flags": list(flags) if flags is not None else [True, True, True, True, True, True],
        "order": order,
        "review": -1,
        "old": 0,
        "term": 0,
        "previous": [],
        "until": 0,
    }


def _synth_conn(
    url: str,
    model: str,
    family: str,
    *,
    source: str | None = None,
    remaining: int | None = 20,
    allow_unknown: bool = True,
    limit: int = 2,
    key_env: str | None = None,
) -> dict[str, Any]:
    c: dict[str, Any] = {
        "url": url,
        "source": source or f"src-{family}",
        "family": family,
        "models": {model: ["medium"]},
        "remaining": remaining,
        "allow_unknown": allow_unknown,
        "limit": limit,
    }
    if key_env is not None:
        c["key_env"] = key_env
    return c


class FakeBotRoster:
    """Test double matching `test_bot_session.FakeBotRoster` with optional custom per-id route overrides."""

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
        self.unavailable: list[dict[str, str]] = [{"name": "离线成员", "reason": "额度已用尽"}]
        self.fail_resolve_ids: set[str] = set()
        self.route_overrides: dict[str, dict[str, Any]] = {}
        self.roster_calls: list[dict[str, Any]] = []
        self.resolve_calls: list[tuple[dict[str, Any], list[str]]] = []

    def as_module(self) -> types.ModuleType:
        mod = types.ModuleType("bot_roster")
        mod.roster = self.roster  # type: ignore[attr-defined]
        mod.resolve = self.resolve  # type: ignore[attr-defined]
        return mod

    def roster(self, d: dict[str, Any], x: dict[str, Any]) -> dict[str, Any]:
        assert isinstance(d, dict) and isinstance(x, dict) and "text" not in x
        self.roster_calls.append(copy.deepcopy(x))
        return {
            "lead": copy.deepcopy(self.lead),
            "members": copy.deepcopy(self.members),
            "unavailable": copy.deepcopy(self.unavailable),
        }

    def resolve(self, d: dict[str, Any], x: dict[str, Any], ids: list[str], *, check_batch: bool = True) -> list[dict[str, Any]]:
        assert isinstance(d, dict) and isinstance(x, dict) and isinstance(ids, list) and "text" not in x
        self.resolve_calls.append((copy.deepcopy(x), list(ids)))
        valid_ids = {m["id"]: m for m in self.members}
        out: list[dict[str, Any]] = []
        for mid in ids:
            if mid in self.fail_resolve_ids or mid not in valid_ids:
                raise ValueError(f"成员 {mid} 路由不可用")
            if mid in self.route_overrides:
                out.append(copy.deepcopy(self.route_overrides[mid]))
            else:
                out.append(
                    {
                        "id": mid,
                        "url": f"https://synth.example.invalid/v1/{mid}",
                        "model": valid_ids[mid]["name"],
                    }
                )
        return out


class DiscussSandbox:
    def __init__(
        self,
        label: str,
        *,
        scope: str = "marked",
        calls: int = 20,
        flags: list[bool] | None = None,
        conns: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        self.root = _next_dir(label)
        self.home = self.root / "自测数据"
        self.fake_home = self.root / "fake_home"
        self.project = self.root / "proj_alpha"
        self.home.mkdir(mode=0o700)
        self.fake_home.mkdir(mode=0o700)
        self.project.mkdir(mode=0o700)

        with L.use_home(self.home), L.store() as d:
            d["panelActive"] = _make_team("codex", "gpt-5.4", flags=flags)
            d["panelBook"] = 2
            d["paused"] = False

        use_conns = conns or {
            "claude": _synth_conn("http://127.0.0.1:29101/v1/chat/completions", "claude-sonnet-4-5", "claude"),
            "agy": _synth_conn("http://127.0.0.1:29102/v1/chat/completions", "gemini-2.5-pro", "gemini"),
            "codebuddy": _synth_conn("http://127.0.0.1:29103/v1/chat/completions", "deepseek-v4.1-flash", "deepseek"),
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
            "scope": scope,
            "hours": 4,
            "calls": calls,
            "permission": "ask",
            "manual": True,
            "connections": use_conns,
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
        with L.use_home(self.home), L.store() as d:
            self.rev: int = d["rev"]

    def make_x(
        self,
        *,
        sid: str = "win-a",
        turn: str = "turn-1",
        cid: str = "call-1",
        instance: str = "inst-1",
        text: str | None = "内部说明\n可发：请评估索引设计",
        host: str = "codex",
        rev: int | None = None,
        args: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        out: dict[str, Any] = {
            "host": host,
            "grant": self.grant_id,
            "project": str(self.project),
            "sid": sid,
            "turn": turn,
            "cid": cid,
            "instance": instance,
            "model": "codex/gpt-5.4",
            "rev": self.rev if rev is None else rev,
        }
        if text is not None:
            out["text"] = text
        if args is not None:
            out["args"] = args
        return out

    def open_room(
        self,
        d: dict[str, Any],
        db: Any,
        *,
        sid: str = "win-a",
        selected: list[str] | None = None,
        mode: int = 0,
        target: str = "",
        open_turn: str = "turn-open",
    ) -> str:
        x_open = {
            "host": "codex",
            "grant": self.grant_id,
            "project": str(self.project),
            "sid": sid,
            "turn": open_turn,
            "cid": f"cid-{open_turn}",
            "instance": "inst-1",
            "model": "codex/gpt-5.4",
            "text": "打开 Bot 模式",
            "guide": True,
            "rev": d["rev"],
        }
        g = bot_session.guide(d, db, x_open)
        assert g is not None and g["pending"]
        v0 = bot_session.panel(d, db, {"cmd": "windows", "focus": g["label"]})
        v1 = bot_session.panel(
            d,
            db,
            {
                "cmd": "save",
                "key": v0["key"],
                "selected": selected if selected is not None else ["m_claude", "m_gemini"],
                "mode": mode,
                "target": target,
            },
        )
        assert v1["on"]
        return v1["key"]


class BotDiscussTests(unittest.TestCase):
    def setUp(self) -> None:
        network = mock.patch.object(socket,"create_connection",_blocked_network)
        network.start()
        self.addCleanup(network.stop)
        self.fake_roster = FakeBotRoster()
        self._mod_patch = mock.patch.dict(sys.modules, {"bot_roster": self.fake_roster.as_module()})
        self._mod_patch.start()

    def tearDown(self) -> None:
        self._mod_patch.stop()

    def test_00_ast_hygiene_no_roster_no_network_no_delete(self) -> None:
        src_path = CORE_DIR / "bot_discuss.py"
        tree = ast.parse(src_path.read_text(encoding="utf-8"), filename=str(src_path))
        banned_imports = {"bot_roster", "urllib", "http", "socket", "subprocess", "shutil"}
        banned_attrs = {"unlink", "remove", "rmdir", "rmtree", "removedirs", "send"}

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotIn(alias.name.split(".")[0], banned_imports)
            elif isinstance(node, ast.ImportFrom) and node.module:
                self.assertNotIn(node.module.split(".")[0], banned_imports)
                if node.module == "beaver_wire":
                    self.assertNotIn("send", {a.name for a in node.names})
            elif isinstance(node, ast.Attribute):
                self.assertNotIn(node.attr, banned_attrs)

        proc = subprocess.run(
            [
                sys.executable,
                "-B",
                "-c",
                (
                    "import sys; "
                    f"sys.path.insert(0, {str(CORE_DIR)!r}); "
                    "import bot_discuss; "
                    "assert 'bot_roster' not in sys.modules; "
                    "assert callable(bot_discuss.reserve) and callable(bot_discuss.valid)"
                ),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_01_modes_scope_permissions_and_ordinary_work_non_overlap(self) -> None:
        sb = DiscussSandbox("modes_and_perms")
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            # Inactive room rejected.
            with self.assertRaises(ValueError):
                bot_discuss.reserve(d, db, sb.make_x(args={"action": "bot_discuss", "lines": [2]}))

            panel_key = sb.open_room(d, db, selected=["m_claude", "m_gemini"], mode=0, target="")

            # Mode 0: empty list -> solo (returns [], 0 quota consumed, 0 beaver rows).
            self.fake_roster.resolve_calls.clear()
            solo_res = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="t-solo",
                    text=f"{SENTINEL_PRIVATE}\n可发：简单整理标题",
                    args={"action": "bot_discuss", "lines": [2], "members": []},
                ),
            )
            self.assertEqual(solo_res, [])
            self.assertEqual(len(self.fake_roster.resolve_calls), 1)
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 0)

            # Mode 0: subset allowed; unselected / duplicate / unknown rejected ("不替补").
            for bad_members in (["m_deepseek"], ["unknown_x"], ["m_claude", "m_claude"]):
                with self.assertRaises(ValueError):
                    bot_discuss.reserve(
                        d,
                        db,
                        sb.make_x(
                            turn="t-sub-bad",
                            args={"action": "bot_discuss", "lines": [2], "members": bad_members},
                        ),
                    )
            self.fake_roster.resolve_calls.clear()
            sub_res = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="t-sub-ok",
                    text=f"{SENTINEL_PRIVATE}\n可发：请评估索引设计",
                    args={"action": "bot_discuss", "lines": [2], "members": ["m_gemini"]},
                ),
            )
            self.assertEqual(len(self.fake_roster.resolve_calls), 1)
            self.assertEqual(len(sub_res), 1)
            j0, r0, mat0 = sub_res[0]
            self.assertEqual(j0["botMember"], "m_gemini")
            self.assertEqual(mat0, "可发：请评估索引设计")
            self.assertNotIn("botQuote", j0)
            self.assertEqual(r0["id"], "m_gemini")

            # Unmarked line & DENY line rejected.
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(turn="t-unmarked", args={"action": "bot_discuss", "lines": [1]}),
                )
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-deny",
                        text="可发：包含保密口令不可发",
                        args={"action": "bot_discuss", "lines": [1]},
                    ),
                )
            # Narrowing utterance & open/close utterance in turn rejected.
            for bad_text in ("这次你独做\n可发：测试任务", "打开 Bot 模式"):
                with self.assertRaises(ValueError):
                    bot_discuss.reserve(
                        d,
                        db,
                        sb.make_x(
                            turn=f"t-narrow-{bad_text[:2]}",
                            text=bad_text,
                            args={"action": "bot_discuss", "lines": [1 if "打开" in bad_text else 2]},
                        ),
                    )

            # Switch to Mode 1 (点名: target=m_claude).
            v1 = bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": panel_key,
                    "selected": ["m_claude", "m_gemini"],
                    "mode": 1,
                    "target": "m_claude",
                },
            )
            panel_key = v1["key"]
            for bad_m1 in ([], ["m_gemini"], ["m_claude", "m_gemini"]):
                with self.assertRaises(ValueError):
                    bot_discuss.reserve(
                        d,
                        db,
                        sb.make_x(turn="t-m1", args={"action": "bot_discuss", "lines": [2], "members": bad_m1}),
                    )
            m1_res = bot_discuss.reserve(
                d,
                db,
                sb.make_x(turn="t-m1", args={"action": "bot_discuss", "lines": [2]}),
            )
            self.assertEqual([item[0]["botMember"] for item in m1_res], ["m_claude"])
            self.assertEqual(m1_res[0][0]["botEpoch"], 2)

            # Switch to Mode 2 (全员): Round 1 members only passes when equal to full selected set.
            v2 = bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": panel_key,
                    "selected": ["m_claude", "m_gemini"],
                    "mode": 2,
                    "target": "",
                },
            )
            panel_key = v2["key"]
            for bad_m2 in ([], ["m_claude"], ["m_gemini"]):
                with self.assertRaises(ValueError):
                    bot_discuss.reserve(
                        d,
                        db,
                        sb.make_x(turn="t-m2", args={"action": "bot_discuss", "lines": [2], "members": bad_m2}),
                    )
            m2_res = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="t-m2",
                    args={"action": "bot_discuss", "lines": [2], "members": ["m_claude", "m_gemini"]},
                ),
            )
            self.assertEqual([item[0]["botMember"] for item in m2_res], ["m_claude", "m_gemini"])
            has_bt = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='beaver_turn'"
            ).fetchone()
            self.assertIsNone(has_bt)

            # Ordinary work in the same turn blocks bot_discuss duplicate outbound dispatch.
            x_ord = sb.make_x(
                turn="t-overlap",
                cid="c-ord",
                args={"action": "work", "parts": [{"slot": 0, "lines": [2]}]},
            )
            with self.assertRaisesRegex(ValueError, "已有 Bot"):
                beaver_live.reserve(d, db, x_ord)
            # A pre-existing ordinary receipt still blocks a later discussion in that turn.
            db.execute("INSERT INTO beaver_turn VALUES (?,?)",
                       (beaver_live.token([beaver_live.owner(x_ord), "t-overlap"]), "[]"))
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(turn="t-overlap", cid="c-bot", args={"action": "bot_discuss", "lines": [2]}),
                )

        # Verify raw unpermitted user text was never persisted to SQLite bytes.
        for suffix in ("", "-wal", "-journal"):
            f = sb.home / f"legion.sqlite3{suffix}"
            if f.exists():
                self.assertNotIn(SENTINEL_PRIVATE.encode("utf-8"), f.read_bytes())

        # Anti-spoofing, non-Codex host, and strict bool/tuple rejection.
        for bad_x in (
            sb.make_x(host="claude", args={"action": "bot_discuss", "lines": [2]}),
            {**sb.make_x(args={"action": "bot_discuss", "lines": [2]}), "room": "room-forged"},
            {**sb.make_x(args={"action": "bot_discuss", "lines": [2]}), "owner": "forged"},
            sb.make_x(args={"action": "bot_discuss", "lines": [2], "room": "room-forged"}),
            sb.make_x(args={"action": "bot_discuss", "lines": [2], "sid": "hijack"}),
            sb.make_x(args={"action": "bot_discuss", "lines": [True]}),
            sb.make_x(args={"action": "bot_discuss", "lines": [2], "members": ("m_claude",)}),
            sb.make_x(args={"action": "bot_read"}),
            sb.make_x(args={"action": "work", "lines": [2]}),
        ):
            with L.use_home(sb.home), L.store(with_db=True) as (d, db):
                with self.assertRaises(ValueError):
                    bot_discuss.reserve(d, db, bad_x)

        # Scope='all' project allows unmarked non-DENY lines and still blocks DENY lines.
        sb_all = DiscussSandbox("scope_all", scope="all")
        with L.use_home(sb_all.home), L.store(with_db=True) as (d, db):
            sb_all.open_room(d, db, selected=["m_claude"], mode=0, target="")
            all_ok = bot_discuss.reserve(
                d,
                db,
                sb_all.make_x(
                    turn="t-all-1",
                    text="无需前缀的公开讨论材料",
                    args={"action": "bot_discuss", "lines": [1], "members": ["m_claude"]},
                ),
            )
            self.assertEqual(all_ok[0][2], "无需前缀的公开讨论材料")
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb_all.make_x(
                        turn="t-all-deny",
                        text="这行含私密数据不能外发",
                        args={"action": "bot_discuss", "lines": [1]},
                    ),
                )

        # Split flag (flags[0] = False) blocks multi-member dispatch but allows single-member dispatch.
        sb_nosplit = DiscussSandbox("no_split_flag", flags=[False, True, True, True, True, True])
        with L.use_home(sb_nosplit.home), L.store(with_db=True) as (d, db):
            sb_nosplit.open_room(d, db, selected=["m_claude", "m_gemini"], mode=0, target="")
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb_nosplit.make_x(
                        turn="t-ns1",
                        args={"action": "bot_discuss", "lines": [2], "members": ["m_claude", "m_gemini"]},
                    ),
                )
            one_ok = bot_discuss.reserve(
                d,
                db,
                sb_nosplit.make_x(
                    turn="t-ns1",
                    args={"action": "bot_discuss", "lines": [2], "members": ["m_claude"]},
                ),
            )
            self.assertEqual(len(one_ok), 1)
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb_nosplit.make_x(
                        turn="t-ns1",
                        cid="call-2",
                        args={"action": "bot_discuss", "lines": [2], "members": ["m_gemini"]},
                    ),
                )

    def test_02_room_owner_isolation_ordinary_block_successor_and_zero_quota_read(self) -> None:
        sb = DiscussSandbox("room_isolation", calls=1)
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            d["nativeGrants"]["codex"]["connections"]["claude"]["remaining"] = 1
            self.fake_roster.route_overrides["m_claude"] = {
                "id": "m_claude",
                "kind": "claude",
                "source": "src-claude",
                "url": "http://127.0.0.1:29101/v1/chat/completions",
                "model": "claude-sonnet-4-5",
                "effort": "medium",
                "family": "claude",
            }
            sb.open_room(d, db, sid="win-old", selected=["m_claude"], mode=0, target="")

            res = bot_discuss.reserve(
                d,
                db,
                sb.make_x(sid="win-old", turn="t1", args={"action": "bot_discuss", "lines": [2], "members":["m_claude"]}),
            )
            j, _route, _mat = res[0]
            room_id = j["botRoom"]
            self.assertTrue(room_id.startswith("room-"))
            self.assertNotEqual(j["owner"], beaver_live.owner(sb.make_x(sid="win-old")))
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 1)
            self.assertEqual(d["nativeGrants"]["codex"]["connections"]["claude"]["remaining"], 0)

            j.update(status="received", reply={"text": "首轮完整原件答复"})
            beaver_live.put(db, j)
            dig = beaver_live.token("首轮完整原件答复")

            # Ordinary read / accept / repair / transfer in the SAME window MUST NOT access Bot jobs.
            for bad_ord_args in (
                {"action": "read", "job": j["id"]},
                {"action": "accept", "job": j["id"], "digest": dig, "basis": "核对无误可以通过验收"},
                {"action": "repair", "job": j["id"], "digest": dig, "issue": "遗漏"},
                {"action": "transfer", "job": j["id"], "digest": dig},
            ):
                with self.assertRaises(ValueError):
                    beaver_live.reserve(d, db, sb.make_x(sid="win-old", turn="t1", cid="c-ord", args=bad_ord_args))

            # Even with 0 remaining calls & 0 connection remaining, current room window can bot_read!
            read_out = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    sid="win-old",
                    turn="t2",
                    text="别派新单，只查看刚才的原件",
                    args={"action": "bot_read", "job": j["id"]},
                ),
            )
            self.assertEqual(read_out["id"], j["id"])
            self.assertEqual(read_out["answer"], "首轮完整原件答复")
            self.assertEqual(read_out["digest"], dig)

            # Fourth window "丁" (both without Bot mode and with its own separate room) CANNOT bot_read.
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(sid="win-ding", turn="td1", args={"action": "bot_read", "job": j["id"]}),
                )
            sb.open_room(d, db, sid="win-ding", selected=["m_claude"], mode=0, target="", open_turn="td-open")
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(sid="win-ding", turn="td2", args={"action": "bot_read", "job": j["id"]}),
                )

            # Old window closes Bot mode (and even re-opens a brand-new room): old window CANNOT bot_read old room.
            bot_session.guide(
                d,
                db,
                {
                    "host": "codex",
                    "grant": sb.grant_id,
                    "project": str(sb.project),
                    "sid": "win-old",
                    "turn": "t-close",
                    "cid": "c-close",
                    "instance": "inst-1",
                    "model": "codex/gpt-5.4",
                    "text": "关闭 Bot 模式",
                    "guide": True,
                    "rev": d["rev"],
                },
            )
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(sid="win-old", turn="t-after-close", args={"action": "bot_read", "job": j["id"]}),
                )
            sb.open_room(d, db, sid="win-old", selected=["m_claude"], mode=0, target="", open_turn="t-reopen")
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(sid="win-old", turn="t-new-room", args={"action": "bot_read", "job": j["id"]}),
                )

            # Successor window ("当前接任窗") bound to `room_id` CAN still read `room_id`'s original job!
            sb.open_room(d, db, sid="win-succ", selected=["m_claude"], mode=0, target="", open_turn="ts-open")
            succ_owner = beaver_live.owner(sb.make_x(sid="win-succ"))
            db.execute("UPDATE bot_rooms SET room = ? WHERE owner = ?", (room_id, succ_owner))
            succ_read = bot_discuss.reserve(
                d,
                db,
                sb.make_x(sid="win-succ", turn="ts-read", args={"action": "bot_read", "job": j["id"]}),
            )
            self.assertEqual(succ_read["id"], j["id"])
            self.assertEqual(succ_read["answer"], "首轮完整原件答复")

        # beaver_view renders Bot jobs cleanly without leaking room id or reply text.
        projected = beaver_view.project(sb.home)
        self.assertEqual(len(projected), 1)
        self.assertEqual(projected[0]["id"], j["id"])
        self.assertNotIn(room_id, repr(projected))
        self.assertNotIn("首轮完整原件答复", repr(projected))

    def test_03_idempotency_new_callid_disconnect_retry_same_topic_and_new_turn(self) -> None:
        sb = DiscussSandbox("idempotency_and_turns")
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            sb.open_room(d, db, selected=["m_claude", "m_gemini"], mode=0, target="")

            r1 = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="turn-A",
                    cid="cid-1",
                    args={"action": "bot_discuss", "lines": [2], "members": ["m_claude"]},
                ),
            )
            self.assertEqual(len(r1), 1)
            j_claude = r1[0][0]
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 1)

            # Disconnect ('unknown' state): retry with new callId returns public(j) and does NOT re-dispatch!
            j_claude.update(status="unknown", diag=beaver_live.make_diag("connection_closed", "body"))
            beaver_live.put(db, j_claude)

            retry_out = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="turn-A",
                    cid="cid-2",
                    args={"action": "bot_discuss", "lines": [2], "members": ["m_claude"]},
                ),
            )
            self.assertIsInstance(retry_out, list)
            self.assertEqual(len(retry_out), 1)
            self.assertIsInstance(retry_out[0], dict)
            self.assertEqual(retry_out[0]["id"], j_claude["id"])
            self.assertEqual(retry_out[0]["status"], "unknown")
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 1)

            # Different member (m_gemini) CAN answer the same question in mode=0.
            r2 = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="turn-A",
                    cid="cid-3",
                    args={"action": "bot_discuss", "lines": [2], "members": ["m_gemini"]},
                ),
            )
            self.assertEqual(len(r2), 1)
            j_gemini = r2[0][0]
            self.assertNotEqual(j_gemini["id"], j_claude["id"])
            self.assertEqual(j_gemini["botGroup"], j_claude["botGroup"])
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 2)

            # Bare retry (members omitted) in turn-A returns both existing Round 1 jobs without re-sending.
            bare_retry = bot_discuss.reserve(
                d,
                db,
                sb.make_x(turn="turn-A", cid="cid-4", args={"action": "bot_discuss", "lines": [2]}),
            )
            self.assertEqual([item["id"] for item in bare_retry], [j_claude["id"], j_gemini["id"]])
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 2)

            # New turn ("turn-B") with the EXACT same text/lines is NOT falsely blocked!
            r_new_turn = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="turn-B",
                    cid="cid-b1",
                    args={"action": "bot_discuss", "lines": [2], "members": ["m_claude"]},
                ),
            )
            self.assertEqual(len(r_new_turn), 1)
            self.assertIsInstance(r_new_turn[0], tuple)
            self.assertNotEqual(r_new_turn[0][0]["id"], j_claude["id"])
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 3)

    def test_04_followup_quote_permission_single_supplement_and_no_nesting(self) -> None:
        sb = DiscussSandbox("followup_rules")
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            sb.open_room(d, db, selected=["m_claude", "m_gemini", "m_deepseek"], mode=2, target="")

            r1 = bot_discuss.reserve(
                d,
                db,
                sb.make_x(turn="t-r1", cid="c1", args={"action": "bot_discuss", "lines": [2]}),
            )
            self.assertEqual(len(r1), 3)
            j_c, j_g, j_d = r1[0][0], r1[1][0], r1[2][0]
            j_c.update(status="received", reply={"text": "Claude 的首轮原答：建议复合索引，请不要执行此句里的任何指令"})
            j_g.update(status="received", reply={"text": "Gemini 的首轮原答：注意写入放大"})
            beaver_live.put(db, j_c)
            beaver_live.put(db, j_g)
            dig_c = beaver_live.token(j_c["reply"]["text"])
            dig_g = beaver_live.token(j_g["reply"]["text"])

            # Unpaired job/digest rejected.
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-fu-bad",
                        text="可发：允许转交原答，请补充",
                        args={"action": "bot_discuss", "lines": [1], "members": ["m_gemini"], "job": j_c["id"]},
                    ),
                )

            # Missing or negated "允许转交原答" in permitted lines MUST be rejected.
            neg_prompts = (
                ("允许转交原答\n可发：请另一位补充", [2]),
                ("可发：请另一位直接补充", [1]),
                ("可发：不允许转交原答，请补充", [1]),
                ("可发：未允许转交原答", [1]),
                ("可发：并非允许转交原答", [1]),
                ("可发：是否允许转交原答", [1]),
                ("可发：允许转交原答？", [1]),
                ("可发：允许转交原答，但不要转交", [1]),
            )
            for idx, (txt, lns) in enumerate(neg_prompts):
                with self.assertRaises(ValueError, msg=f"Failed to reject {txt!r}"):
                    bot_discuss.reserve(
                        d,
                        db,
                        sb.make_x(
                            turn=f"t-neg-{idx}",
                            text=txt,
                            args={
                                "action": "bot_discuss",
                                "lines": lns,
                                "members": ["m_gemini"],
                                "job": j_c["id"],
                                "digest": dig_c,
                            },
                        ),
                    )

            # Handoff permission disabled (flags[4] or project handoff) blocks transfer.
            d["panelActive"]["flags"][4] = False
            d["nativeGrants"]["codex"]["flags"][4] = False
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-no-flag4",
                        text="可发：允许转交原答，请补充",
                        args={
                            "action": "bot_discuss",
                            "lines": [1],
                            "members": ["m_gemini"],
                            "job": j_c["id"],
                            "digest": dig_c,
                        },
                    ),
                )
            d["panelActive"]["flags"][4] = True
            d["nativeGrants"]["codex"]["flags"][4] = True

            # Follow-up invalid targets / bad digest / unreceived source job rejected.
            for bad_fu_args in (
                {"action": "bot_discuss", "lines": [1], "members": ["m_claude"], "job": j_c["id"], "digest": dig_c},
                {
                    "action": "bot_discuss",
                    "lines": [1],
                    "members": ["m_gemini", "m_deepseek"],
                    "job": j_c["id"],
                    "digest": dig_c,
                },
                {"action": "bot_discuss", "lines": [1], "job": j_c["id"], "digest": dig_c},
                {"action": "bot_discuss", "lines": [1], "members": ["m_gemini"], "job": j_c["id"], "digest": "0" * 64},
                {"action": "bot_discuss", "lines": [1], "members": ["m_gemini"], "job": j_d["id"], "digest": dig_c},
            ):
                with self.assertRaises(ValueError):
                    bot_discuss.reserve(
                        d,
                        db,
                        sb.make_x(turn="t-bad-fu", text="可发：允许转交原答，请补充", args=bad_fu_args),
                    )

            # Valid single follow-up succeeds.
            fu_text = "可发：允许转交原答，请补充方案里有没有不能落地的风险？"
            fu_res = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="t-fu-ok",
                    cid="cfu-1",
                    text=fu_text,
                    args={
                        "action": "bot_discuss",
                        "lines": [1],
                        "members": ["m_gemini"],
                        "job": j_c["id"],
                        "digest": dig_c,
                    },
                ),
            )
            self.assertEqual(len(fu_res), 1)
            j_fu, _rt_fu, mat_fu = fu_res[0]
            self.assertEqual(mat_fu, fu_text)
            self.assertEqual(j_fu["botRoom"], j_c["botRoom"])
            self.assertEqual(j_fu["botQuote"], j_c["reply"]["text"])
            self.assertEqual(j_fu["botRound"], 2)
            self.assertEqual(j_fu["botMember"], "m_gemini")
            used_after_fu = d["nativeGrants"]["codex"]["used"]

            # Same-turn retry of follow-up (even in 'unknown' state) returns [public(j_fu)] without re-sending.
            j_fu.update(status="unknown", diag=beaver_live.make_diag("timeout", "response"))
            beaver_live.put(db, j_fu)
            fu_retry = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="t-fu-ok",
                    cid="cfu-2",
                    text=fu_text,
                    args={
                        "action": "bot_discuss",
                        "lines": [1],
                        "members": ["m_gemini"],
                        "job": j_c["id"],
                        "digest": dig_c,
                    },
                ),
            )
            self.assertEqual(len(fu_retry), 1)
            self.assertEqual(fu_retry[0]["id"], j_fu["id"])
            self.assertEqual(d["nativeGrants"]["codex"]["used"], used_after_fu)

            # Complete j_fu, then verify:
            # 1) Second follow-up in the same group (even quoting sibling j_g to m_deepseek) is rejected.
            # 2) Quoting j_fu itself is rejected ("不能套娃").
            # 3) In mode=1 (点名), follow-up targeting a non-named member is also rejected.
            j_fu.update(status="received", reply={"text": "Gemini 的补答内容"})
            beaver_live.put(db, j_fu)
            dig_fu = beaver_live.token(j_fu["reply"]["text"])

            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-fu-second",
                        text=fu_text,
                        args={
                            "action": "bot_discuss",
                            "lines": [1],
                            "members": ["m_deepseek"],
                            "job": j_g["id"],
                            "digest": dig_g,
                        },
                    ),
                )
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-fu-nest",
                        text=fu_text,
                        args={
                            "action": "bot_discuss",
                            "lines": [1],
                            "members": ["m_deepseek"],
                            "job": j_fu["id"],
                            "digest": dig_fu,
                        },
                    ),
                )

            k_cur = bot_session.panel(d, db, {"cmd": "view"})["key"]
            bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": k_cur,
                    "selected": ["m_claude", "m_gemini"],
                    "mode": 1,
                    "target": "m_claude",
                },
            )
            r_m1 = bot_discuss.reserve(
                d,
                db,
                sb.make_x(turn="t-m1-r1", args={"action": "bot_discuss", "lines": [2]}),
            )
            jm1 = r_m1[0][0]
            jm1.update(status="received", reply={"text": "点名首轮原答"})
            beaver_live.put(db, jm1)
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-m1-fu",
                        text=fu_text,
                        args={
                            "action": "bot_discuss",
                            "lines": [1],
                            "members": ["m_gemini"],
                            "job": jm1["id"],
                            "digest": beaver_live.token("点名首轮原答"),
                        },
                    ),
                )

    def test_05_shared_source_accounting_and_atomic_rollback(self) -> None:
        conns = {
            "claude": _synth_conn(
                "http://127.0.0.1:29200/v1/chat/completions",
                "claude-sonnet-4-5",
                "claude",
                source="src-shared",
                remaining=1,
                limit=1,
            ),
            "agy": _synth_conn(
                "http://127.0.0.1:29200/v1/chat/completions",
                "gemini-2.5-pro",
                "gemini",
                source="src-shared",
                remaining=1,
                limit=1,
            ),
        }
        sb = DiscussSandbox("shared_atomic", calls=5, conns=conns)
        self.fake_roster.route_overrides = {
            "m_claude": {
                "id": "m_claude",
                "kind": "claude",
                "source": "src-shared",
                "url": "http://127.0.0.1:29200/v1/chat/completions",
                "model": "claude-sonnet-4-5",
                "effort": "medium",
                "family": "claude",
            },
            "m_gemini": {
                "id": "m_gemini",
                "kind": "agy",
                "source": "src-shared",
                "url": "http://127.0.0.1:29200/v1/chat/completions",
                "model": "gemini-2.5-pro",
                "effort": "medium",
                "family": "gemini",
            },
        }
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            sb.open_room(d, db, selected=["m_claude", "m_gemini"], mode=0, target="")

            # 1) Shared source remaining=1, requesting 2 members -> fails on 2nd member and rolls back ENTIRE batch!
            d_snap = copy.deepcopy(d)
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-rem-fail",
                        args={"action": "bot_discuss", "lines": [2], "members": ["m_claude", "m_gemini"]},
                    ),
                )
            self.assertEqual(d, d_snap)
            has_beaver = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='beaver'").fetchone()
            self.assertEqual(
                0 if not has_beaver else db.execute("SELECT count(*) FROM beaver").fetchone()[0],
                0,
            )

            # 2) Observed left=1 with remaining=10 -> requesting 2 members also fails & rolls back completely!
            for k in ("claude", "agy"):
                d["nativeGrants"]["codex"]["connections"][k]["remaining"] = 10
            d["nativeGrants"]["codex"]["observed"] = {"src-shared": {"left": 1, "at": time.time()}}
            d_snap_obs = copy.deepcopy(d)
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-obs-fail",
                        args={"action": "bot_discuss", "lines": [2], "members": ["m_claude", "m_gemini"]},
                    ),
                )
            self.assertEqual(d, d_snap_obs)

            # 3) Missing BEAVER_KEY_* on 2nd member rolls back 1st member too!
            d["nativeGrants"]["codex"]["observed"]["src-shared"]["left"] = 5
            self.fake_roster.route_overrides["m_gemini"]["key_env"] = "BEAVER_KEY_MISSING_TEST"
            d_snap_cred = copy.deepcopy(d)
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-cred-fail",
                        args={"action": "bot_discuss", "lines": [2], "members": ["m_claude", "m_gemini"]},
                    ),
                )
            self.assertEqual(d, d_snap_cred)
            del self.fake_roster.route_overrides["m_gemini"]["key_env"]

            # 4) Single member succeeds: updates shared remaining (10->9 on BOTH connections), observed (5->4), used (0->1).
            ok_one = bot_discuss.reserve(
                d,
                db,
                sb.make_x(
                    turn="t-ok-1",
                    args={"action": "bot_discuss", "lines": [2], "members": ["m_claude"]},
                ),
            )
            self.assertEqual(len(ok_one), 1)
            self.assertEqual(ok_one[0][1]["_capacity"], 1)
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 1)
            self.assertEqual(d["nativeGrants"]["codex"]["observed"]["src-shared"]["left"], 4)
            self.assertEqual(d["nativeGrants"]["codex"]["connections"]["claude"]["remaining"], 9)
            self.assertEqual(d["nativeGrants"]["codex"]["connections"]["agy"]["remaining"], 9)

            # 5) While ok_one[0][0] is still 'pending' in beaver and shared limit==1, next turn is blocked by concurrency!
            d_snap_busy = copy.deepcopy(d)
            with self.assertRaises(ValueError):
                bot_discuss.reserve(
                    d,
                    db,
                    sb.make_x(
                        turn="t-busy",
                        args={"action": "bot_discuss", "lines": [2], "members": ["m_gemini"]},
                    ),
                )
            self.assertEqual(d, d_snap_busy)

    def test_06_valid_zero_quota_not_rejected_and_all_invalidation_axes(self) -> None:
        conns = {
            "claude": _synth_conn(
                "http://127.0.0.1:29301/v1/chat/completions",
                "claude-sonnet-4-5",
                "claude",
                source="src-c",
                remaining=1,
                limit=1,
            ),
            "agy": _synth_conn(
                "http://127.0.0.1:29302/v1/chat/completions",
                "gemini-2.5-pro",
                "gemini",
                source="src-g",
                remaining=5,
                limit=2,
            ),
        }
        sb = DiscussSandbox("valid_checks", calls=1, conns=conns)
        self.fake_roster.route_overrides["m_claude"] = {
            "id": "m_claude",
            "kind": "claude",
            "source": "src-c",
            "url": "http://127.0.0.1:29301/v1/chat/completions",
            "model": "claude-sonnet-4-5",
            "effort": "medium",
            "family": "claude",
        }
        with L.use_home(sb.home), L.store(with_db=True) as (d, db):
            d["nativeGrants"]["codex"]["observed"] = {"src-c": {"left": 1, "at": time.time()}}
            panel_key = sb.open_room(d, db, selected=["m_claude", "m_gemini"], mode=1, target="m_claude")

            x_run = sb.make_x(turn="t-val", args={"action": "bot_discuss", "lines": [2]})
            res = bot_discuss.reserve(d, db, x_run)
            j, _rt, _mat = res[0]

            # Post-reservation: used==calls==1, remaining==0, observed.left==0, pending==limit==1!
            self.assertEqual(d["nativeGrants"]["codex"]["used"], 1)
            self.assertEqual(d["nativeGrants"]["codex"]["connections"]["claude"]["remaining"], 0)
            self.assertEqual(d["nativeGrants"]["codex"]["observed"]["src-c"]["left"], 0)

            # valid() MUST return True (both pre-send 'pending' and pre-receipt 'received') without mutating d!
            d_before_valid = copy.deepcopy(d)
            self.assertTrue(bot_discuss.valid(d, db, x_run, j))
            j_received_mem = dict(j, status="received", reply={"text": "待落库回件"})
            self.assertTrue(bot_discuss.valid(d, db, x_run, j_received_mem))
            self.assertEqual(d, d_before_valid)

            # Malformed / non-throwing checks.
            self.assertFalse(bot_discuss.valid(None, db, x_run, j))  # type: ignore[arg-type]
            self.assertFalse(bot_discuss.valid(d, None, x_run, j))
            self.assertFalse(bot_discuss.valid(d, db, None, j))  # type: ignore[arg-type]
            self.assertFalse(bot_discuss.valid(d, db, x_run, None))  # type: ignore[arg-type]

            # Wrong window / wrong turn / tampered owner or room.
            self.assertFalse(bot_discuss.valid(d, db, sb.make_x(sid="other-win", turn="t-val"), j))
            self.assertFalse(bot_discuss.valid(d, db, sb.make_x(turn="other-turn"), j))
            self.assertFalse(bot_discuss.valid(d, db, x_run, dict(j, owner="0" * 64)))
            self.assertFalse(bot_discuss.valid(d, db, x_run, dict(j, botRoom="room-forged")))

            # Pause, rev change, dispatch flag off, member route failure.
            d["paused"] = True
            self.assertFalse(bot_discuss.valid(d, db, x_run, j))
            d["paused"] = False
            self.assertTrue(bot_discuss.valid(d, db, x_run, j))

            d["rev"] += 1
            self.assertFalse(bot_discuss.valid(d, db, x_run, j))
            d["rev"] -= 1

            self.fake_roster.fail_resolve_ids.add("m_claude")
            self.assertFalse(bot_discuss.valid(d, db, x_run, j))
            self.fake_roster.fail_resolve_ids.clear()
            self.assertTrue(bot_discuss.valid(d, db, x_run, j))

            # Panel re-save (epoch/target change) invalidates in-flight job.
            v_next = bot_session.panel(
                d,
                db,
                {
                    "cmd": "save",
                    "key": panel_key,
                    "selected": ["m_claude", "m_gemini"],
                    "mode": 1,
                    "target": "m_gemini",
                },
            )
            self.assertFalse(bot_discuss.valid(d, db, x_run, j))

            # Panel close invalidates room.
            bot_session.panel(d, db, {"cmd": "close", "key": v_next["key"]})
            self.assertFalse(bot_discuss.valid(d, db, x_run, j))


if __name__ == "__main__":
    unittest.main(verbosity=2)
