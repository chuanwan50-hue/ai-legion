"""Offline isolated verification for bot_roster (roster and resolve).

- Reuses synthetic Sandbox fixtures from `验证/test_native_hosts.py`.
- Writes ONLY under workspace-local `验证/` (never system temp dirs or user dirs).
- Never deletes any file or directory.
- Performs zero network traffic (even loopback connections are forbidden during roster/resolve).
- Run with: `python3.12 -B -m unittest -v 验证/test_bot_roster.py`
"""

from __future__ import annotations

import contextlib
import copy
import http.client
import json
import os
from pathlib import Path
import socket
import sys
import time
import unittest
from typing import Any
from unittest import mock

VERIFY_DIR = Path(__file__).resolve().parent
WORK_ROOT = VERIFY_DIR.parent
CORE_DIR = WORK_ROOT / "源码" / "core"

for _p in (str(CORE_DIR), str(VERIFY_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import test_native_hosts as TNH  # noqa: E402
from test_native_hosts import FAKE_KEY, KEY_ENV, Sandbox, _conn, _make_team, _snapshot  # noqa: E402

import beaver_register as reg  # noqa: E402
import bot_roster as BR  # noqa: E402
import channel_book  # noqa: E402
import extension_bridge  # noqa: E402
import legion as L  # noqa: E402
import native_hosts as NH  # noqa: E402
import panel  # noqa: E402
import responsibility  # noqa: E402

KEY_ENV_2 = "BEAVER_KEY_SYNTH_SECOND"
FAKE_KEY_2 = "synth-second-secret-value-554433"


@contextlib.contextmanager
def _no_network_probe():
    """Fail immediately if bot_roster attempts any socket or HTTP connection."""

    def _forbid(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"Unexpected network probe: args={args!r} kwargs={kwargs!r}")

    with (
        mock.patch.object(socket, "create_connection", side_effect=_forbid),
        mock.patch.object(http.client.HTTPConnection, "connect", side_effect=_forbid),
        mock.patch.object(http.client.HTTPSConnection, "connect", side_effect=_forbid),
    ):
        yield


def _make_x(
    sb: Sandbox,
    grant: str,
    *,
    host: str = "codebuddy",
    model: str = "codebuddy/deepseek-v4.1-flash",
    sid: str = "sess-1",
    turn: str = "turn-1",
    cid: str = "call-1",
    text: str = "请帮我核对方案\n可发：河狸工坊名单验证",
) -> dict[str, Any]:
    return {
        "grant": grant,
        "host": host,
        "project": str(sb.project),
        "sid": sid,
        "model": model,
        "turn": turn,
        "cid": cid,
        "text": text,
    }


class TestBotRoster(unittest.TestCase):
    def _assert_redacted(
        self,
        payload: Any,
        *,
        sb: Sandbox,
        grant_id: str,
        extra_forbidden: tuple[str, ...] = (),
    ) -> None:
        raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
        low = raw.lower()
        for token in (
            FAKE_KEY,
            FAKE_KEY_2,
            KEY_ENV,
            KEY_ENV_2,
            str(sb.project),
            str(sb.home),
            str(sb.fake_home),
            grant_id,
            *extra_forbidden,
        ):
            if token:
                self.assertNotIn(token, raw)
                self.assertNotIn(token.lower(), low)
        for pattern in ("http://", "https://", "127.0.0.1", "beaver_key_"):
            self.assertNotIn(pattern, low)

    def test_multi_tool_multi_model_order_and_resolve_copies(self) -> None:
        team = _make_team(
            "codebuddy",
            "deepseek-v4.1-flash",
            helper_kinds=("claude", "codex", "agy"),
        )
        # 3 compliant models on codex (slot0=high, slot1=medium, catalog extra=low via slot2),
        # 2 compliant models on agy, 1 compliant model on claude -> 6 members (>3, no fixed cap).
        team["catalog"][0] = ["gpt-5.4", "o3", "gpt-5.4-mini"]
        team["model"][0] = [[0, 3], [1, 2], [0, 1], [0, 3]]  # high, medium, low
        team["catalog"][1] = ["gemini-2.5-pro", "gemini-2.5-flash"]
        team["model"][1] = [[0, 0], [1, 0], [0, 0], [0, 0]]
        team["catalog"][2] = ["claude-sonnet-4-5"]
        team["model"][2] = [[0, 2], [0, 2], [0, 2], [0, 2]]  # medium

        sb = Sandbox("multi_tool_six_models", team)
        proj_before = _snapshot(sb.project)
        user_before = _snapshot(sb.fake_home)

        conns = {
            "codex": {
                "url": "http://127.0.0.1:29101/v1/chat/completions",
                "source": "src-codex",
                "family": "gpt",
                "models": {
                    "gpt-5.4": ["high"],
                    "o3": ["medium"],
                    "gpt-5.4-mini": ["low"],
                },
                "remaining": 8,
                "allow_unknown": False,
                "limit": 2,
                "key_env": KEY_ENV,
            },
            "agy": {
                "url": "https://api.example.test/v1/chat/completions",
                "source": "src-agy",
                "family": "gemini",
                "models": {
                    "gemini-2.5-pro": ["default"],
                    "gemini-2.5-flash": ["default"],
                },
                "remaining": None,
                "allow_unknown": True,
                "limit": 1,
            },
            "claude": {
                "url": "http://127.0.0.1:29103/v1/chat/completions",
                "source": "src-claude",
                "family": "claude",
                "models": {"claude-sonnet-4-5": ["medium", "high"]},
                "remaining": 4,
                "allow_unknown": True,
                "limit": 1,
                "key_env": KEY_ENV_2,
            },
        }
        gid = sb.connect("codebuddy", "deepseek-v4.1-flash", conns, calls=6, hours=2)["token"]
        x = _make_x(sb, gid)

        with (
            sb.isolated_env({KEY_ENV: FAKE_KEY, KEY_ENV_2: FAKE_KEY_2}),
            _no_network_probe(),
            L.use_home(sb.home),
            L.store() as d,
        ):
            d_before = copy.deepcopy(d)
            x_before = copy.deepcopy(x)

            res = BR.roster(d, x)
            self.assertEqual(set(res.keys()), {"lead", "members", "unavailable"})
            self.assertEqual(set(res["lead"].keys()), {"id", "name", "detail"})
            self.assertTrue(res["lead"]["id"].startswith("bl-"))
            self.assertIn("deepseek-v4.1-flash", res["lead"]["name"])
            self.assertEqual(res["unavailable"], [])
            self.assertEqual(len(res["members"]), 6)

            # Respects t['order'] = [claude(2), codex(0), agy(1)], then catalog order.
            names = [m["name"] for m in res["members"]]
            self.assertEqual(
                names,
                [
                    "Claude Code · claude-sonnet-4-5",
                    "Codex · gpt-5.4",
                    "Codex · o3",
                    "Codex · gpt-5.4-mini",
                    "反重力 · gemini-2.5-pro",
                    "反重力 · gemini-2.5-flash",
                ],
            )
            member_ids = [m["id"] for m in res["members"]]
            self.assertEqual(len(set(member_ids)), 6)
            self.assertNotIn(res["lead"]["id"], member_ids)
            for m in res["members"]:
                self.assertEqual(set(m.keys()), {"id", "name", "detail"})
                self.assertRegex(m["id"], r"\Abm-[0-9a-f]{32}\Z")

            self._assert_redacted(
                res,
                sb=sb,
                grant_id=gid,
                extra_forbidden=("api.example.test", "29101", "29103", "src-codex", "src-agy"),
            )

            # Resolve in caller-specified reverse/mixed order; verify route copies & no mutation.
            pick_order = [member_ids[4], member_ids[1], member_ids[0], member_ids[3]]
            routes = BR.resolve(d, x, pick_order)
            self.assertEqual(len(routes), 4)
            self.assertEqual(
                [(r["kind"], r["model"], r["effort"]) for r in routes],
                [
                    ("agy", "gemini-2.5-pro", "default"),
                    ("codex", "gpt-5.4", "high"),
                    ("claude", "claude-sonnet-4-5", "medium"),
                    ("codex", "gpt-5.4-mini", "low"),
                ],
            )
            self.assertEqual([r["id"] for r in routes], pick_order)
            self.assertEqual(routes[1]["key_env"], KEY_ENV)
            self.assertNotIn(FAKE_KEY, json.dumps(routes, ensure_ascii=False))

            # Mutating returned structures never mutates d, x, or subsequent resolve outputs.
            res["members"].clear()
            routes[1]["url"] = "https://mutated.invalid/v1/chat/completions"
            routes[1]["models"]["gpt-5.4"].append("tampered")
            routes_again = BR.resolve(d, x, (member_ids[1],))
            self.assertEqual(routes_again[0]["url"], "http://127.0.0.1:29101/v1/chat/completions")
            self.assertEqual(routes_again[0]["models"]["gpt-5.4"], ["high"])
            self.assertEqual(d, d_before)
            self.assertEqual(x, x_before)
            self.assertEqual(d["nativeGrants"]["codebuddy"]["used"], 0)

        self.assertEqual(_snapshot(sb.project), proj_before)
        self.assertEqual(_snapshot(sb.fake_home), user_before)

    def test_intersection_effort_roles_enabled_and_lead_exclusion(self) -> None:
        team = _make_team(
            "codex",
            "gpt-5.4",
            helper_kinds=("codebuddy", "claude"),
            reviewer_kind="agy",
            reviewer_model="gemini-2.5-pro",
        )
        # codebuddy: catalog has [deepseek-v4.1-flash (ok), deepseek-r1 (effort mismatch), cat-only-m (not in conn)]
        team["catalog"][3] = ["deepseek-v4.1-flash", "deepseek-r1", "deepseek-cat-only"]
        team["model"][3] = [[0, 0], [1, 3], [0, 0], [0, 0]]  # deepseek-r1 requires 'high'
        # agy is review-only (roles[1] = [False, False, True] -> NOT executable!)
        self.assertEqual(team["roles"][1], [False, False, True])

        sb = Sandbox("intersection_and_roles", team)
        conns = {
            "codebuddy": {
                "url": "http://127.0.0.1:29111/v1/chat/completions",
                "source": "src-cb",
                "family": "deepseek",
                "models": {
                    "deepseek-v4.1-flash": ["default"],
                    "deepseek-r1": ["low"],  # fails 'high' (no downgrade!)
                    "deepseek-conn-only": ["default"],  # not in adopted catalog
                },
                "remaining": 5,
                "allow_unknown": True,
                "limit": 1,
            },
            "claude": _conn("http://127.0.0.1:29112/v1/chat/completions", "claude-sonnet-4-5", "claude", source="src-cl"),
            "agy": _conn("http://127.0.0.1:29113/v1/chat/completions", "gemini-2.5-pro", "gemini", source="src-ag"),
        }
        gid = sb.connect("codex", "gpt-5.4", conns, calls=5, hours=1)["token"]
        x = _make_x(sb, gid, host="codex", model="codex/gpt-5.4")

        with sb.isolated_env(), _no_network_probe(), L.use_home(sb.home), L.store() as d:
            # Disable claude in adopted team after connect; also inject lead kind into order/connections copy to test exclusion.
            d_view = copy.deepcopy(d)
            d_view["panelActive"]["enabled"][2] = False
            d_view["nativeGrants"]["codex"]["connections"]["codex"] = _conn(
                "http://127.0.0.1:29114/v1/chat/completions", "gpt-5.4", "gpt", source="src-lead-dup"
            )

            res = BR.roster(d_view, x)
            self.assertEqual([m["name"] for m in res["members"]], ["CodeBuddy · deepseek-v4.1-flash"])
            unavail_by_name = {u["name"]: u["reason"] for u in res["unavailable"]}

            self.assertIn("CodeBuddy · deepseek-r1", unavail_by_name)
            self.assertIn("档位", unavail_by_name["CodeBuddy · deepseek-r1"])
            self.assertIn("CodeBuddy · deepseek-cat-only", unavail_by_name)
            self.assertIn("CodeBuddy · deepseek-conn-only", unavail_by_name)
            self.assertIn("Claude Code · claude-sonnet-4-5", unavail_by_name)
            self.assertIn("未在当前分工中启用", unavail_by_name["Claude Code · claude-sonnet-4-5"])
            self.assertIn("反重力 · gemini-2.5-pro", unavail_by_name)
            self.assertIn("执行", unavail_by_name["反重力 · gemini-2.5-pro"])
            # Lead is excluded from both members and unavailable.
            self.assertFalse(any("gpt-5.4" in u["name"] for u in res["unavailable"]))

            # Lead ID cannot be resolved as a dispatch target.
            with self.assertRaises(ValueError):
                BR.resolve(d_view, x, [res["lead"]["id"]])

    def test_shared_source_dedup_quota_observed_and_unknown_policy(self) -> None:
        team = _make_team(
            "claude",
            "claude-sonnet-4-5",
            helper_kinds=("codex", "codebuddy", "agy"),
        )
        # Both codex and codebuddy share source 'src-shared' and both list 'mystery-shared-1',
        # plus distinct models on 'src-shared'; agy is on 'src-unk' with remaining=None, allow_unknown=False.
        team["catalog"][0] = ["gpt-5.4", "mystery-shared-1"]
        team["catalog"][3] = ["mystery-shared-1", "deepseek-v4.1-flash"]
        team["catalog"][1] = ["gemini-2.5-pro"]
        # Test with flags[3] (智能额度调度) = False to confirm allow_unknown=False is STILL enforced!
        team["flags"] = [True, True, True, False, True, False]

        sb = Sandbox("shared_source_and_observed", team)
        conns = {
            "codex": {
                "url": "http://127.0.0.1:29120/v1/chat/completions",
                "source": "src-shared",
                "family": "gpt",
                "models": {
                    "gpt-5.4": ["default"],
                    "mystery-shared-1": ["default"],
                },
                "remaining": None,
                "allow_unknown": True,
                "limit": 1,
            },
            "codebuddy": {
                "url": "http://127.0.0.1:29120/v1/chat/completions",
                "source": "src-shared",
                "family": "deepseek",
                "models": {
                    "mystery-shared-1": ["default"],
                    "deepseek-v4.1-flash": ["default"],
                },
                "remaining": None,
                "allow_unknown": True,
                "limit": 1,
            },
            "agy": {
                "url": "http://127.0.0.1:29121/v1/chat/completions",
                "source": "src-unk",
                "family": "gemini",
                "models": {"gemini-2.5-pro": ["default"]},
                "remaining": None,
                "allow_unknown": False,
                "limit": 1,
            },
        }
        gid = sb.connect("claude", "claude-sonnet-4-5", conns, calls=5, hours=1)["token"]
        x = _make_x(sb, gid, host="claude", model="claude/claude-sonnet-4-5")

        with sb.isolated_env(), _no_network_probe(), L.use_home(sb.home), L.store() as d:
            # 1. Deduplication by (source, model) and unknown quota rejection on agy.
            r1 = BR.roster(d, x)
            self.assertEqual(
                [m["name"] for m in r1["members"]],
                [
                    "Codex · gpt-5.4",
                    "Codex · mystery-shared-1",
                    "CodeBuddy · deepseek-v4.1-flash",
                ],
            )
            for m in r1["members"]:
                self.assertIn("同源共享", m["detail"])
            self.assertEqual(len(r1["unavailable"]), 1)
            self.assertEqual(r1["unavailable"][0]["name"], "反重力 · gemini-2.5-pro")
            self.assertIn("余量未知", r1["unavailable"][0]["reason"])

            ids_shared = [m["id"] for m in r1["members"]]
            self.assertEqual(len(BR.resolve(d, x, ids_shared[:2])), 2)

            # 2. Fresh observed left=1 on src-shared: individually available, batch of 2 rejected!
            g = d["nativeGrants"]["claude"]
            g["observed"] = {
                "src-shared": {"left": 1, "at": time.time()},
                "src-unk": {"left": 2, "at": time.time()},  # fresh observed unlocks allow_unknown=False!
            }
            r2 = BR.roster(d, x)
            self.assertEqual(len(r2["members"]), 4)
            self.assertIn("余 1 次", r2["members"][0]["detail"])
            self.assertEqual(len(BR.resolve(d, x, [ids_shared[0]])), 1)
            with self.assertRaisesRegex(ValueError, "共享来源"):
                BR.resolve(d, x, [ids_shared[0], ids_shared[2]])

            # 3. Stale non-zero observed (>4h) is ignored: src-shared returns to unlimited, src-unk blocked again.
            g["observed"] = {
                "src-shared": {"left": 1, "at": time.time() - 20_000},
                "src-unk": {"left": 2, "at": time.time() - 20_000},
            }
            r3 = BR.roster(d, x)
            self.assertEqual(len(r3["members"]), 3)
            self.assertEqual(len(BR.resolve(d, x, [ids_shared[0], ids_shared[2]])), 2)

            # 4. observed left=0 blocks entire shared source even when timestamp is >4h old!
            g["observed"] = {"src-shared": {"left": 0, "at": time.time() - 20_000}}
            r4 = BR.roster(d, x)
            self.assertEqual(r4["members"], [])
            self.assertTrue(all("耗尽" in u["reason"] for u in r4["unavailable"] if "反重力" not in u["name"]))
            with self.assertRaises(ValueError):
                BR.resolve(d, x, [ids_shared[0]])

            # 5. Sibling connection remaining=0 blocks entire shared source even if other sibling has remaining=5.
            g.pop("observed", None)
            g["connections"]["codebuddy"]["remaining"] = 0
            g["connections"]["codex"]["remaining"] = 5
            r5 = BR.roster(d, x)
            self.assertEqual(r5["members"], [])
            with self.assertRaises(ValueError):
                BR.resolve(d, x, [ids_shared[0]])

    def test_solo_dispatch_flag_old_entry_calls_and_credentials(self) -> None:
        team = _make_team(
            "codebuddy",
            "deepseek-v4.1-flash",
            helper_kinds=("codex", "claude"),
        )
        sb = Sandbox("gates_and_creds", team)
        conns = {
            "codex": _conn("http://127.0.0.1:29131/v1/chat/completions", "gpt-5.4", "gpt", source="s1", key_env=KEY_ENV),
            "claude": _conn("http://127.0.0.1:29132/v1/chat/completions", "claude-sonnet-4-5", "claude", source="s2"),
        }
        gid = sb.connect("codebuddy", "deepseek-v4.1-flash", conns, calls=2, hours=1)["token"]
        x = _make_x(sb, gid)

        # Credential checks: missing, whitespace, control char, non-ASCII -> codex unavailable, claude available.
        for bad_env in ({}, {KEY_ENV: ""}, {KEY_ENV: "   "}, {KEY_ENV: "bad\nkey"}, {KEY_ENV: "中文密钥"}):
            with sb.isolated_env(bad_env), _no_network_probe(), L.use_home(sb.home), L.store() as d:
                r = BR.roster(d, x)
                self.assertEqual([m["name"] for m in r["members"]], ["Claude Code · claude-sonnet-4-5"])
                self.assertEqual(len(r["unavailable"]), 1)
                self.assertIn("凭据", r["unavailable"][0]["reason"])
                self._assert_redacted(r, sb=sb, grant_id=gid)

        with sb.isolated_env({KEY_ENV: FAKE_KEY}), _no_network_probe(), L.use_home(sb.home), L.store() as d:
            r_ok = BR.roster(d, x)
            self.assertEqual(len(r_ok["members"]), 2)
            id_codex, id_claude = [m["id"] for m in r_ok["members"]]

            # 1a. Turn text narrowing (独做 / 不要派 / 仅讨论).
            for txt in ("这次我自己做，不要派", "仅讨论一下方向", "先停下别发"):
                x_narrow = {**x, "text": txt}
                rn = BR.roster(d, x_narrow)
                self.assertEqual(rn["members"], [])
                self.assertEqual(len(rn["unavailable"]), 2)
                with self.assertRaises(ValueError):
                    BR.resolve(d, x_narrow, [id_codex])

            # 1b. Rules assign solo.
            d_rule = copy.deepcopy(d)
            d_rule["rules"] = {"assign": "本阶段全部主导独做，禁止派活"}
            rr = BR.roster(d_rule, x)
            self.assertEqual(rr["members"], [])
            with self.assertRaises(ValueError):
                BR.resolve(d_rule, x, [id_codex])

            # 1c. Adopted team solo (r[1] == -1 and order == []).
            d_solo = copy.deepcopy(d)
            d_solo["panelActive"]["r"][1] = -1
            d_solo["panelActive"]["order"] = []
            rs = BR.roster(d_solo, x)
            self.assertEqual(rs["members"], [])
            with self.assertRaises(ValueError):
                BR.resolve(d_solo, x, [id_codex])

            # 2. Dispatch flag (flags[1] == False).
            d_noflag = copy.deepcopy(d)
            d_noflag["panelActive"]["flags"][1] = False
            rf = BR.roster(d_noflag, x)
            self.assertEqual(rf["members"], [])
            self.assertTrue(all("派活" in u["reason"] for u in rf["unavailable"]))
            with self.assertRaises(ValueError):
                BR.resolve(d_noflag, x, [id_codex])

            # 3. Used calls: calls=2, used=1 allows 1 member in resolve, rejects 2 members; used=2 blocks all.
            d_one_left = copy.deepcopy(d)
            d_one_left["nativeGrants"]["codebuddy"]["used"] = 1
            self.assertEqual(len(BR.roster(d_one_left, x)["members"]), 2)
            self.assertEqual(len(BR.resolve(d_one_left, x, [id_codex])), 1)
            with self.assertRaisesRegex(ValueError, "次数"):
                BR.resolve(d_one_left, x, [id_codex, id_claude])

            d_exhausted = copy.deepcopy(d)
            d_exhausted["nativeGrants"]["codebuddy"]["used"] = 2
            rexh = BR.roster(d_exhausted, x)
            self.assertEqual(rexh["members"], [])
            self.assertTrue(all("次数" in u["reason"] for u in rexh["unavailable"]))
            with self.assertRaises(ValueError):
                BR.resolve(d_exhausted, x, [id_codex])

            # 4. Old entry exclusivity (old != 0, chatLink.on, globalLink.on).
            for mut in (
                lambda s: s["panelActive"].__setitem__("old", 1),
                lambda s: s.__setitem__("chatLink", {"on": True}),
                lambda s: s.__setitem__("globalLink", {"on": True}),
            ):
                d_bad = copy.deepcopy(d)
                mut(d_bad)
                with self.assertRaises(ValueError) as ctx_err:
                    BR.roster(d_bad, x)
                self._assert_redacted(str(ctx_err.exception), sb=sb, grant_id=gid)
                with self.assertRaises(ValueError):
                    BR.resolve(d_bad, x, [id_codex])

    def test_opaque_id_stability_revocation_regrant_and_invalid_ids(self) -> None:
        team = _make_team("codex", "gpt-5.4", helper_kinds=("agy", "claude"))
        sb = Sandbox("id_lifecycle_revoke", team)
        conns = {
            "agy": _conn("http://127.0.0.1:29141/v1/chat/completions", "gemini-2.5-pro", "gemini", source="s-ag"),
            "claude": _conn("http://127.0.0.1:29142/v1/chat/completions", "claude-sonnet-4-5", "claude", source="s-cl"),
        }
        gid1 = sb.connect("codex", "gpt-5.4", conns, calls=4, hours=1)["token"]
        x1 = _make_x(sb, gid1, host="codex", model="codex/gpt-5.4", turn="t-1", cid="c-1")
        x2 = _make_x(sb, gid1, host="codex", model="codex/gpt-5.4", sid="sess-2", turn="t-2", cid="c-2", text="另一轮正常请求")

        with sb.isolated_env(), _no_network_probe():
            with L.use_home(sb.home), L.store() as d:
                r1 = BR.roster(d, x1)
                r2 = BR.roster(d, x2)
                # Stable across turns, call IDs, and sessions within the same grant & target.
                self.assertEqual(r1["lead"]["id"], r2["lead"]["id"])
                self.assertEqual([m["id"] for m in r1["members"]], [m["id"] for m in r2["members"]])
                old_ids = [m["id"] for m in r1["members"]]

                # Invalid ids rejected by resolve.
                for bad_ids in (
                    [],
                    (),
                    None,
                    old_ids[0],
                    set(old_ids),
                    [""],
                    ["   "],
                    [f" {old_ids[0]} "],
                    ["bm-bad\nid"],
                    [old_ids[0], old_ids[0]],
                    ["bm-" + "0" * 32],
                ):
                    with self.assertRaises(ValueError):
                        BR.resolve(d, x1, bad_ids)  # type: ignore[arg-type]

                # Malformed x / unauthorized states rejected.
                for bad_x in (
                    {**x1, "sid": ""},
                    {**x1, "turn": ""},
                    {**x1, "cid": ""},
                    {**x1, "text": ""},
                    {**x1, "text": "   "},
                    {**x1, "model": "gpt-5.4"},
                    {**x1, "host": "agy"},
                    {**x1, "host": ""},
                    {**x1, "project": str(sb.other_project)},
                    {**x1, "rev": 999},
                    {**x1, "instance": ""},
                ):
                    with self.assertRaises(ValueError):
                        BR.roster(d, bad_x)

                # Tampered connection injecting plaintext apiKey rejected without leaking it.
                d_tampered = copy.deepcopy(d)
                d_tampered["nativeGrants"]["codex"]["connections"]["agy"]["apiKey"] = "sk-plaintext-leak-999999"
                with self.assertRaises(ValueError) as exc_info:
                    BR.roster(d_tampered, x1)
                self.assertNotIn("sk-plaintext-leak-999999", str(exc_info.exception))

            # Revoke grant 1 -> old grant fails immediately.
            NH.panel(sb.home, {"cmd": "revoke", "client": "codex", "token": gid1})
            with L.use_home(sb.home), L.store() as d:
                with self.assertRaises(ValueError):
                    BR.roster(d, x1)
                with self.assertRaises(ValueError):
                    BR.resolve(d, x1, [old_ids[0]])

        # Re-connect identical host/project/models -> brand new grant ID produces NEW opaque member IDs; old IDs rejected!
        gid2 = sb.connect("codex", "gpt-5.4", conns, calls=4, hours=1)["token"]
        self.assertNotEqual(gid1, gid2)
        x_new = _make_x(sb, gid2, host="codex", model="codex/gpt-5.4")
        with sb.isolated_env(), _no_network_probe(), L.use_home(sb.home), L.store() as d:
            r_new = BR.roster(d, x_new)
            new_ids = [m["id"] for m in r_new["members"]]
            self.assertNotEqual(r1["lead"]["id"], r_new["lead"]["id"])
            self.assertTrue(set(old_ids).isdisjoint(set(new_ids)))
            with self.assertRaises(ValueError):
                BR.resolve(d, x_new, [old_ids[0]])
            self.assertEqual(len(BR.resolve(d, x_new, new_ids)), 2)

    def test_opencode_beaver_grant_and_channel_book_bridge(self) -> None:
        # Part A: OpenCode beaverGrant via beaver_register.register (no file deletion).
        team_oc = _make_team("codebuddy", "deepseek-v4.1-flash", helper_kinds=("codex",))
        sb_oc = Sandbox("opencode_grant", team_oc)
        oc_cfg = sb_oc.root / "opencode_cfg"
        oc_cfg.mkdir(parents=True, exist_ok=True)
        (oc_cfg / "opencode.json").write_text('{"model":"workbuddy/deepseek-v4.1-flash"}\n', encoding="utf-8")

        spec = {
            "projects": {str(sb_oc.project): {"scope": "marked", "handoff": True}},
            "expires": int(time.time()) + 3600,
            "calls": 4,
            "permission": "ask",
            "lead": {
                "kind": "codebuddy",
                "provider": "workbuddy",
                "model": "deepseek-v4.1-flash",
                "family": "deepseek",
            },
            "connections": {
                "codex": _conn(
                    "http://127.0.0.1:29151/v1/chat/completions",
                    "gpt-5.4",
                    "gpt",
                    source="src-oc",
                    key_env=KEY_ENV,
                )
            },
            "flags": [True, True, True, True, True, False],
            "manual": True,
            "old": "none",
            "allow_rules": True,
        }
        uid = reg.register(sb_oc.home, oc_cfg, spec)

        with sb_oc.isolated_env({KEY_ENV: FAKE_KEY}), _no_network_probe(), L.use_home(sb_oc.home), L.store() as d:
            d["beaverGrant"]["bookKey"] = responsibility.book_key(panel.read_book(d))
            for host_val in ("", "opencode"):
                x_oc = _make_x(
                    sb_oc,
                    uid,
                    host=host_val,
                    model="workbuddy/deepseek-v4.1-flash",
                )
                r_oc = BR.roster(d, x_oc)
                self.assertEqual(len(r_oc["members"]), 1)
                self.assertEqual(r_oc["members"][0]["name"], "Codex · gpt-5.4")
                self._assert_redacted(r_oc, sb=sb_oc, grant_id=uid)
                resolved = BR.resolve(d, x_oc, [r_oc["members"][0]["id"]])
                self.assertEqual(resolved[0]["model"], "gpt-5.4")

            # Tampering plugin file invalidates intact(g) via beaver_live.authorized.
            installed_js = Path(d["beaverGrant"]["installed"])
            installed_js.write_text("// tampered\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                BR.roster(d, _make_x(sb_oc, uid, host="", model="workbuddy/deepseek-v4.1-flash"))

        # Part B: extension_bridge + channel_book channel_ids live sync & non-mutation of caller d.
        team_cb = _make_team("codex", "gpt-5.4", helper_kinds=("codebuddy",))
        sb_cb = Sandbox("channel_book_bridge", team_cb)
        with sb_cb.isolated_env():
            snap = channel_book.panel(
                sb_cb.home,
                {
                    "cmd": "save",
                    "name": "local-cb",
                    "base": "http://127.0.0.1:29152/v1",
                    "key_env": "",
                    "models": ["deepseek-v4.1-flash"],
                    "kind": "codebuddy",
                },
            )
            ch_id = snap["channels"][0]["id"]
            channel_book.panel(sb_cb.home, {"cmd": "enable", "channel": ch_id, "enabled": True})
            with L.use_home(sb_cb.home):
                prev = extension_bridge.handle(
                    sb_cb.home,
                    {
                        "section": "hosts",
                        "cmd": "preview",
                        "client": "codex",
                        "project": str(sb_cb.project),
                        "model": "gpt-5.4",
                        "calls": 5,
                        "hours": 1,
                        "channel_ids": [ch_id],
                    },
                )
                conn_res = extension_bridge.handle(
                    sb_cb.home,
                    {
                        "section": "hosts",
                        "cmd": "connect",
                        "client": "codex",
                        "project": str(sb_cb.project),
                        "model": "gpt-5.4",
                        "calls": 5,
                        "hours": 1,
                        "channel_ids": [ch_id],
                        "token": prev["token"],
                    },
                )
            gid_cb = conn_res["token"]
            x_cb = _make_x(sb_cb, gid_cb, host="codex", model="codex/gpt-5.4")

            with _no_network_probe(), L.use_home(sb_cb.home), L.store() as d:
                r_init = BR.roster(d, x_cb)
                self.assertEqual(len(r_init["members"]), 1)
                mid_cb = r_init["members"][0]["id"]

            # Observe 0 remaining in channel_book -> beaver_live.authorized propagates remaining=0 without mutating caller d.
            channel_book.observe(
                sb_cb.home, "http://127.0.0.1:29152/v1/chat/completions", 0, 10
            )
            with _no_network_probe(), L.use_home(sb_cb.home), L.store() as d:
                self.assertIsNone(d["nativeGrants"]["codex"]["connections"]["codebuddy"]["remaining"])
                r_zero = BR.roster(d, x_cb)
                self.assertEqual(r_zero["members"], [])
                self.assertIn("耗尽", r_zero["unavailable"][0]["reason"])
                # Confirm caller's d was NOT mutated by beaver_live.authorized!
                self.assertIsNone(d["nativeGrants"]["codex"]["connections"]["codebuddy"]["remaining"])
                with self.assertRaises(ValueError):
                    BR.resolve(d, x_cb, [mid_cb])

            # Disabling the channel in channel_book fails beaver_live.authorized.
            channel_book.panel(sb_cb.home, {"cmd": "enable", "channel": ch_id, "enabled": False})
            with _no_network_probe(), L.use_home(sb_cb.home), L.store() as d:
                with self.assertRaises(ValueError):
                    BR.roster(d, x_cb)

        # Part C: Qwen host (non-PANEL_KIND_BOUND) + secret-like custom effort rejection.
        team_qw = _make_team("codebuddy", "qwen3-coder-plus", helper_kinds=("agy", "codex"))
        team_qw["model"][0] = [[0, 2, "BEAVER_KEY_LEAK"], [0, 2, "BEAVER_KEY_LEAK"], [0, 2, "BEAVER_KEY_LEAK"], [0, 2, "BEAVER_KEY_LEAK"]]
        sb_qw = Sandbox("qwen_and_effort_redact", team_qw)
        gid_qw = sb_qw.connect(
            "qwen",
            "qwen3-coder-plus",
            {
                "agy": _conn("http://127.0.0.1:29153/v1/chat/completions", "gemini-2.5-pro", "gemini", source="sq-1"),
                "codex": {
                    **_conn("http://127.0.0.1:29154/v1/chat/completions", "gpt-5.4", "gpt", source="sq-2"),
                    "models": {"gpt-5.4": ["BEAVER_KEY_LEAK"]},
                },
            },
        )["token"]
        x_qw = _make_x(sb_qw, gid_qw, host="qwen", model="qwen/qwen3-coder-plus")
        with sb_qw.isolated_env(), _no_network_probe(), L.use_home(sb_qw.home), L.store() as d:
            r_qw = BR.roster(d, x_qw)
            self.assertEqual(r_qw["lead"]["name"], "千问 · qwen3-coder-plus")
            self.assertEqual([m["name"] for m in r_qw["members"]], ["反重力 · gemini-2.5-pro"])
            self.assertEqual(r_qw["unavailable"][0]["name"], "Codex · gpt-5.4")
            self._assert_redacted(r_qw, sb=sb_qw, grant_id=gid_qw)


if __name__ == "__main__":
    unittest.main()
