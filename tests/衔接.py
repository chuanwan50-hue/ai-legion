"""V3 面板与原聊天接入衔接离线补测（Python 3.12 / unittest）。

运行方式（在当前目录执行）：
    PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD/core" python3.12 -B 衔接.py

约束：
- 仅复用同目录 test_onboard.py 的 TestOnboardBlackBox._new_env / _rpc / _make_form
  及其隔离工作区（_test_onboard_runs/），不修改产品文件，不删除任何文件。
- 屏蔽标准库网络出口、子进程启动、系统工具扫描与 beaver_wire.send，不发起真实请求。
"""

from __future__ import annotations

import contextlib
import copy
import errno
import json
import os
import re
import socket
import sqlite3
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

_HERE = Path(__file__).resolve().parent
_CORE = _HERE.parent / "源码" / "core"
for _p in (str(_HERE), str(_CORE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import beaver_live  # noqa: E402
import beaver_view  # noqa: E402
import beaver_wire  # noqa: E402
import clients  # noqa: E402
import legion  # noqa: E402
import panel  # noqa: E402
import test_onboard  # noqa: E402

_BUNDLED_BOOK = (_CORE / "handbook.md").read_text(encoding="utf-8-sig").strip()
_FLAGS_RE = re.compile(
    r"六项有效权限依次为拆单、派活、原人补一次、额度调度、跨模型交接、验收 (\[[^\]]+\])"
)
_INTERSECTION_RE = re.compile(r"当前开关与登记交集：([^。]+)。")
_AUTO_LINE_RE = re.compile(r"^本次自动化：(.*)$", re.MULTILINE)


def _forbid(label: str):
    def _blocker(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"离线测试禁止 {label}: args={args!r}, kwargs={kwargs!r}")

    return _blocker


def _parse_live_guide(raw: Any) -> tuple[dict[str, Any], list[bool]]:
    if not isinstance(raw, str):
        raise AssertionError(f"beaver_live guide 应返回 JSON 字符串，实际: {type(raw)}")
    data = json.loads(raw)
    match = _FLAGS_RE.search(data["guide"])
    if not match:
        raise AssertionError(f"guide 缺少六项有效权限段落: {data['guide']!r}")
    flags = json.loads(match.group(1))
    return data, flags


def _parse_intersection(notice: str) -> str:
    match = _INTERSECTION_RE.search(notice)
    if not match:
        raise AssertionError(f"登记提示缺少“当前开关与登记交集”字段: {notice!r}")
    return match.group(1)


def _read_team_body(legion_home: Path) -> dict[str, Any]:
    db_path = legion_home / "legion.sqlite3"
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    with contextlib.closing(sqlite3.connect(uri, uri=True)) as conn:
        row = conn.execute("SELECT body FROM team WHERE id = 1").fetchone()
    if not row:
        raise AssertionError(f"team 表为空: {db_path}")
    return json.loads(row[0])


def _write_legacy_db(legion_home: Path, *, user_version: int) -> None:
    db_path = legion_home / "legion.sqlite3"
    body = {
        "members": [],
        "sources": [],
        "lead": "",
        "prefer": "",
        "review": "",
        "previous": "",
        "days": 0,
        "until": 0,
        "jobs": [],
        "tickets": [],
        "rev": 0,
        "paused": False,
        "projects": [],
    }
    with contextlib.closing(sqlite3.connect(db_path)) as conn:
        conn.execute(f"PRAGMA user_version = {user_version}")
        conn.execute("CREATE TABLE IF NOT EXISTS team(id INTEGER PRIMARY KEY, body TEXT NOT NULL)")
        conn.execute(
            "REPLACE INTO team VALUES (1, ?)",
            (json.dumps(body, ensure_ascii=False, separators=(",", ":")),),
        )
        conn.commit()


class TestV3Bridge(unittest.TestCase):
    def _new_env(self, *args: Any, **kwargs: Any) -> test_onboard.CaseEnv:
        return test_onboard.TestOnboardBlackBox._new_env(self, *args, **kwargs)

    def _make_form(self, *args: Any, **kwargs: Any) -> dict[str, Any]:
        return test_onboard.TestOnboardBlackBox._make_form(self, *args, **kwargs)

    @contextlib.contextmanager
    def _sandbox(self, *, found: dict[str, str] | None = None) -> Iterator[None]:
        scan_result = dict(found) if found is not None else {}
        with contextlib.ExitStack() as stack:
            patched = stack.enter_context(mock.patch.dict(os.environ, {"PATH": ""}, clear=False))
            for key in ("LEGION_WORKER", "LEGION_LAUNCH", "BEAVER_OC_CONFIG"):
                patched.pop(key, None)
            stack.enter_context(mock.patch.object(panel, "scan", return_value=scan_result))
            stack.enter_context(mock.patch.object(clients, "search", side_effect=_forbid("clients.search")))
            stack.enter_context(mock.patch.object(beaver_wire, "send", side_effect=_forbid("beaver_wire.send")))
            stack.enter_context(mock.patch.object(socket.socket, "connect", side_effect=_forbid("socket.connect")))
            stack.enter_context(
                mock.patch.object(socket.socket, "connect_ex", side_effect=_forbid("socket.connect_ex"))
            )
            for name in ("Popen", "run", "call", "check_call", "check_output"):
                stack.enter_context(mock.patch.object(subprocess, name, side_effect=_forbid(f"subprocess.{name}")))
            stack.enter_context(mock.patch.object(os, "system", side_effect=_forbid("os.system")))
            for name in ("posix_spawn", "posix_spawnp"):
                if hasattr(os, name):
                    stack.enter_context(mock.patch.object(os, name, side_effect=_forbid(f"os.{name}")))
            yield

    def _rpc(
        self,
        env: test_onboard.CaseEnv,
        op: str,
        *,
        found: dict[str, str] | None = None,
        **kwargs: Any,
    ) -> Any:
        with self._sandbox(found=found):
            return test_onboard.TestOnboardBlackBox._rpc(self, env, op, **kwargs)

    def _live(self, env: test_onboard.CaseEnv, payload: dict[str, Any]) -> Any:
        with self._sandbox(), test_onboard._isolated_runtime(env):
            return beaver_live.run(env.legion_home, payload)

    def _live_guide(self, env: test_onboard.CaseEnv, grant_id: str, text: str = "可发：你好") -> Any:
        return self._live(
            env,
            {
                "guide": True,
                "grant": grant_id,
                "project": str(env.proj_dir),
                "model": "local/gpt-4",
                "text": text,
            },
        )

    def _fake_found(self, env: test_onboard.CaseEnv) -> dict[str, str]:
        bin_dir = env.fake_home / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        out: dict[str, str] = {}
        for kind in ("codex", "agy"):
            stub = bin_dir / kind
            if not stub.exists():
                stub.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
                stub.chmod(0o700)
            out[kind] = str(stub.resolve())
        return out

    def _connect(
        self,
        env: test_onboard.CaseEnv,
        **form_overrides: Any,
    ) -> tuple[dict[str, Any], str, str]:
        status = self._rpc(env, "onboard")
        self.assertIs(status["available"], True)
        self.assertIs(status["installed"], False)
        form = self._make_form(env, rev=status["rev"], **form_overrides)
        preview = self._rpc(env, "preview", form=form)
        self._rpc(env, "connect", form=form, token=preview["token"])
        after = self._rpc(env, "onboard")
        self.assertIs(after["installed"], True)
        return form, preview["token"], after["token"]

    def _assert_connection_synced(self, env: test_onboard.CaseEnv) -> tuple[dict[str, Any], dict[str, Any], str]:
        st = self._rpc(env, "state")
        jb = self._rpc(env, "jobs")
        self.assertEqual(jb["connection"], st["connection"])
        return st, jb, st["connection"]

    # ------------------------------------------------------------------
    # 1. 新库分享版随包、旧库缺 panelBook 保持独用、三种选择保存后 guide 回读
    # ------------------------------------------------------------------

    def test_1_handbook_defaults_and_three_choices_roundtrip(self) -> None:
        self.assertTrue(_BUNDLED_BOOK, "随包 core/handbook.md 不应为空")

        # 新库：默认 panelBook=0（分享版）且无独立文件时读取随包通用正文
        env_new = self._new_env("book_new", seed_team=False)
        st = self._rpc(env_new, "state")
        gd = self._rpc(env_new, "guide")
        expected_bundled_0 = {
            "index": 0,
            "text": _BUNDLED_BOOK,
            "origin": "分享版 1.1.3 · 通用八节",
        }
        self.assertEqual(_read_team_body(env_new.legion_home).get("panelBook"), 0)
        self.assertEqual(st["book"], expected_bundled_0)
        self.assertEqual(gd["handbook"], expected_bundled_0)

        # 三种选择（1 / 2 / 0）依次保存后通过 guide 回读，同时核对独立文件优先与过期版本拒绝
        rev, seq = st["rev"], st["seq"]
        st1 = self._rpc(env_new, "book", rev=rev, seq=seq, index=1)
        self.assertGreater(st1["rev"], rev)
        self.assertEqual(st1["seq"], seq + 1)
        expected_bundled_1 = {
            "index": 1,
            "text": _BUNDLED_BOOK+"\n\n"+(_CORE/"workshop_notes.md").read_text(encoding="utf-8").strip(),
            "origin": "完整版 2.3.3 · 通用八节和工坊协作附录（不读取私人工作台）",
        }
        self.assertEqual(st1["book"], expected_bundled_1)
        self.assertEqual(self._rpc(env_new, "guide")["handbook"], expected_bundled_1)

        custom_full = "# 独立完整版\n完整版自定义内容-FULL"
        (env_new.legion_home / "完整版.md").write_text(custom_full + "\n", encoding="utf-8")
        gd1_custom = self._rpc(env_new, "guide")
        self.assertEqual(
            gd1_custom["handbook"],
            {"index": 1, "text": custom_full, "origin": "独立文件 · 完整版.md"},
        )

        # 使用过期 rev/seq 保存必须失败且不改写 panelBook
        with self.assertRaises(ValueError):
            self._rpc(env_new, "book", rev=rev, seq=seq, index=2)
        self.assertEqual(_read_team_body(env_new.legion_home).get("panelBook"), 1)

        st2 = self._rpc(env_new, "book", rev=st1["rev"], seq=st1["seq"], index=2)
        self.assertGreater(st2["rev"], st1["rev"])
        expected_solo = {"index": 2, "text": "", "origin": "仅工坊规则"}
        self.assertEqual(st2["book"], expected_solo)
        self.assertEqual(self._rpc(env_new, "guide")["handbook"], expected_solo)

        st0 = self._rpc(env_new, "book", rev=st2["rev"], seq=st2["seq"], index=0)
        self.assertGreater(st0["rev"], st2["rev"])
        self.assertEqual(st0["book"], expected_bundled_0)
        self.assertEqual(self._rpc(env_new, "guide")["handbook"], expected_bundled_0)

        custom_share = "# 独立分享版\n分享版自定义内容-SHARE"
        (env_new.legion_home / "分享版.md").write_text(custom_share + "\n", encoding="utf-8")
        gd0_custom = self._rpc(env_new, "guide")
        self.assertEqual(
            gd0_custom["handbook"],
            {"index": 0, "text": custom_share, "origin": "独立文件 · 分享版.md"},
        )

        # 旧库：无 panelBook 键时保持独用，且不自动补写 panelBook
        for user_version in (3, 2):
            with self.subTest(legacy_user_version=user_version):
                env_old = self._new_env(f"book_legacy_v{user_version}", seed_team=False)
                _write_legacy_db(env_old.legion_home, user_version=user_version)
                st_old = self._rpc(env_old, "state")
                gd_old = self._rpc(env_old, "guide")
                expected_legacy = {
                    "index": 2,
                    "text": "",
                    "origin": "旧库沿用工坊独用，可在此选择手册",
                }
                self.assertEqual(st_old["book"], expected_legacy)
                self.assertEqual(gd_old["handbook"], expected_legacy)
                self.assertNotIn("panelBook", _read_team_body(env_old.legion_home))

                # 显式保存 0 后，旧库也可切换并由 guide 回读
                st_switched = self._rpc(env_old, "book", rev=st_old["rev"], seq=st_old["seq"], index=0)
                self.assertEqual(st_switched["book"], expected_bundled_0)
                self.assertEqual(self._rpc(env_old, "guide")["handbook"], expected_bundled_0)

    # ------------------------------------------------------------------
    # 2. 改隔离手册使令牌失效并重读独立正文；manual 与关闭自动派活收窄
    # ------------------------------------------------------------------

    def test_2_handbook_change_invalidates_token_and_loads_custom_text(self) -> None:
        for book_index, filename in ((0, "分享版.md"), (1, "完整版.md")):
            with self.subTest(book_index=book_index, filename=filename):
                env = self._new_env(f"book_tok_{book_index}")
                st = self._rpc(env, "state")
                if book_index != st["book"]["index"]:
                    st = self._rpc(env, "book", rev=st["rev"], seq=st["seq"], index=book_index)
                form = self._make_form(env, rev=st["rev"])

                p1 = self._rpc(env, "preview", form=form)
                self.assertIn(("分享版 1.1.3 · 通用八节","完整版 2.3.3 · 通用八节和工坊协作附录")[book_index], p1["summary"])

                # 预览后新建独立手册 -> 旧令牌失效且不落盘
                book_file = env.legion_home / filename
                alpha = f"# 独立手册\n仅测试独立正文-ALPHA-{book_index}"
                book_file.write_text(alpha + "\n", encoding="utf-8")
                cfg_snap = test_onboard._snapshot_tree(env.cfg_dir)
                with self.assertRaises(ValueError):
                    self._rpc(env, "connect", form=form, token=p1["token"])
                self.assertEqual(test_onboard._snapshot_tree(env.cfg_dir), cfg_snap)
                self.assertIs(self._rpc(env, "onboard")["installed"], False)

                # 重新预览后，再修改独立手册正文 -> 第二枚令牌同样失效
                p2 = self._rpc(env, "preview", form=form)
                self.assertNotEqual(p2["token"], p1["token"])
                self.assertIn(f"独立文件 · {filename}", p2["summary"])

                beta = f"# 独立手册\n仅测试独立正文-BETA-{book_index}"
                book_file.write_text(beta + "\n", encoding="utf-8")
                with self.assertRaises(ValueError):
                    self._rpc(env, "connect", form=form, token=p2["token"])
                self.assertEqual(test_onboard._snapshot_tree(env.cfg_dir), cfg_snap)
                self.assertIs(self._rpc(env, "onboard")["installed"], False)

                # 再次重新预览并确认 -> 面板 guide 与原聊天 beaver_live.run 均读到最新独立正文
                p3 = self._rpc(env, "preview", form=form)
                self.assertNotEqual(p3["token"], p2["token"])
                self._rpc(env, "connect", form=form, token=p3["token"])
                grant_id = self._rpc(env, "onboard")["token"]

                gd = self._rpc(env, "guide")
                self.assertEqual(gd["handbook"]["origin"], f"独立文件 · {filename}")
                self.assertEqual(gd["handbook"]["text"], beta)

                live_data, _ = _parse_live_guide(self._live_guide(env, grant_id))
                self.assertIn(beta, live_data["guide"])
                self.assertNotIn(alpha, live_data["guide"])
                self.assertNotIn(_BUNDLED_BOOK, live_data["guide"])

    def test_2_manual_and_disable_auto_dispatch_narrow_permissions(self) -> None:
        env = self._new_env("manual_narrow")
        rev = self._rpc(env, "onboard")["rev"]

        # 对照：manual=False 时预览包含自动验收
        form_auto = self._make_form(env, rev=rev, manual=False)
        p_auto = self._rpc(env, "preview", form=form_auto)
        auto_line = _AUTO_LINE_RE.search(p_auto["summary"])
        self.assertIsNotNone(auto_line)
        self.assertIn("自动验收", auto_line.group(1))
        self.assertIn("自动派活", auto_line.group(1))

        # manual=True：预览不含自动验收，提示需本人最终确认
        form_manual = self._make_form(env, rev=rev, manual=True)
        p_manual = self._rpc(env, "preview", form=form_manual)
        manual_line = _AUTO_LINE_RE.search(p_manual["summary"])
        self.assertIsNotNone(manual_line)
        self.assertNotIn("自动验收", manual_line.group(1))
        self.assertIn("自动派活", manual_line.group(1))
        self.assertIn("需本人最终确认。", p_manual["summary"])

        self._rpc(env, "connect", form=form_manual, token=p_manual["token"])
        ob_before = self._rpc(env, "onboard")
        grant_id = ob_before["token"]
        inter_before = _parse_intersection(ob_before["notice"])
        self.assertIn("自动派活", inter_before)
        self.assertNotIn("自动验收", inter_before)
        self.assertIn("本次须本人最终确认。", ob_before["notice"])

        live_before, flags_before = _parse_live_guide(self._live_guide(env, grant_id))
        self.assertEqual(len(flags_before), 6)
        self.assertIs(flags_before[-1], False)
        self.assertEqual(flags_before, [True, True, True, True, True, False])
        self.assertEqual(live_before["rev"], rev)

        # 通过 panel apply 关掉已采用的自动派活（flags[1]=False）
        st_before = self._rpc(env, "state")
        team = copy.deepcopy(st_before["active"])
        team["flags"][1] = False
        st_after = self._rpc(
            env,
            "apply",
            found=self._fake_found(env),
            rev=st_before["rev"],
            seq=st_before["seq"],
            team=team,
        )
        self.assertEqual(st_after["active"]["flags"], [True, False, True, True, True, True])
        self.assertGreater(st_after["rev"], st_before["rev"])

        # 原聊天 guide 权限与 rev 同步收窄
        live_after, flags_after = _parse_live_guide(self._live_guide(env, grant_id))
        self.assertEqual(live_after["rev"], st_after["rev"])
        self.assertEqual(flags_after, [True, False, True, True, True, False])

        # 原聊天实际发起 work 派单亦被拦截，且不会触发 beaver_wire.send
        with self.assertRaisesRegex(ValueError, "自动派活未授权"):
            self._live(
                env,
                {
                    "grant": grant_id,
                    "project": str(env.proj_dir),
                    "model": "local/gpt-4",
                    "rev": live_after["rev"],
                    "sid": "s1",
                    "turn": "t1",
                    "cid": "c1",
                    "instance": "i1",
                    "text": "可发：请总结这行",
                    "args": {"action": "work", "parts": [{"slot": 0, "lines": [1]}]},
                },
            )

        # 登记提示同步收窄：交集去掉自动派活（并保留其余四项），同时提示分工已变
        ob_after = self._rpc(env, "onboard")
        self.assertIs(ob_after["installed"], True)
        inter_after = _parse_intersection(ob_after["notice"])
        self.assertNotIn("自动派活", inter_after)
        self.assertNotIn("自动验收", inter_after)
        for kept in ("自动拆单", "原人补一次", "智能额度调度", "跨模型交接"):
            self.assertIn(kept, inter_after)
        self.assertIn("分工已变，请核对原登记范围", ob_after["notice"])

    # ------------------------------------------------------------------
    # 3. connection 更新、退出重开保持暂停、保留改过插件、拒 guide、旧工具方式拦截
    # ------------------------------------------------------------------

    def test_3_connection_pause_quit_and_resume(self) -> None:
        env = self._new_env("conn_pause_quit")
        _, _, conn0 = self._assert_connection_synced(env)
        self.assertEqual(conn0, "原聊天未登记")
        with self.assertRaises(ValueError):
            self._live_guide(env, "missing-grant")

        _, _, grant_id = self._connect(env, calls=2, hours=1)
        _, _, conn_ok = self._assert_connection_synced(env)
        self.assertEqual(conn_ok, "已登记 · 重开 OpenCode 后加载，实际调用以工单为准")
        _parse_live_guide(self._live_guide(env, grant_id))

        # 暂停 -> connection 更新且拒绝原窗 guide
        st_p = self._rpc(env, "pause", paused=True)
        self.assertIs(st_p["paused"], True)
        self.assertIn("已暂停", st_p["connection"])
        _, jb_p, conn_p = self._assert_connection_synced(env)
        self.assertIs(jb_p["paused"], True)
        self.assertIn("已暂停", conn_p)
        with self.assertRaisesRegex(ValueError, "暂停"):
            self._live_guide(env, grant_id)

        # 恢复 -> 恢复正常并重新允许原窗 guide
        st_r = self._rpc(env, "pause", paused=False)
        self.assertIs(st_r["paused"], False)
        _, _, conn_r = self._assert_connection_synced(env)
        self.assertEqual(conn_r, "已登记 · 重开 OpenCode 后加载，实际调用以工单为准")
        _parse_live_guide(self._live_guide(env, grant_id))

        # 退出（quit）-> 持久化 paused=True，模拟重开（重新查库与 state/jobs/onboard）仍保持暂停
        st_q = self._rpc(env, "quit")
        self.assertIs(st_q["paused"], True)
        self.assertIn("已暂停", st_q["connection"])
        self.assertIs(_read_team_body(env.legion_home)["paused"], True)

        st_reopen, jb_reopen, conn_reopen = self._assert_connection_synced(env)
        self.assertIs(st_reopen["paused"], True)
        self.assertIs(jb_reopen["paused"], True)
        self.assertIn("已暂停", conn_reopen)
        self.assertIn("已暂停", self._rpc(env, "onboard")["notice"])
        with self.assertRaisesRegex(ValueError, "暂停"):
            self._live_guide(env, grant_id)

    def test_3_connection_exhausted_expired_tampered_and_revoked(self) -> None:
        # (a) 次数耗尽
        env_cap = self._new_env("conn_exhausted")
        _, _, grant_cap = self._connect(env_cap, calls=2, hours=1)
        with legion.use_home(str(env_cap.legion_home)), legion.store() as d:
            d["beaverGrant"]["used"] = 2
        _, _, conn_cap = self._assert_connection_synced(env_cap)
        self.assertIn("次数已用完", conn_cap)
        self.assertNotIn("已到期", conn_cap)
        ob_cap = self._rpc(env_cap, "onboard")
        self.assertEqual((ob_cap["used"], ob_cap["calls"]), (2, 2))
        self.assertIn("次数已用完", ob_cap["notice"])
        # 实测契约：authorized() 不拦 used>=calls（以便 read/accept），但新派 work 被拦
        guide_cap, _ = _parse_live_guide(self._live_guide(env_cap, grant_cap))
        with self.assertRaisesRegex(ValueError, "授权次数已用完"):
            self._live(
                env_cap,
                {
                    "grant": grant_cap,
                    "project": str(env_cap.proj_dir),
                    "model": "local/gpt-4",
                    "rev": guide_cap["rev"],
                    "sid": "s1",
                    "turn": "t1",
                    "cid": "c1",
                    "instance": "i1",
                    "text": "可发：超次派单",
                    "args": {"action": "work", "parts": [{"slot": 0, "lines": [1]}]},
                },
            )

        # (b) 到期
        env_exp = self._new_env("conn_expired")
        _, _, grant_exp = self._connect(env_exp, calls=2, hours=1)
        with legion.use_home(str(env_exp.legion_home)), legion.store() as d:
            d["beaverGrant"]["expires"] = time.time() - 60
        _, _, conn_exp = self._assert_connection_synced(env_exp)
        self.assertIn("已到期", conn_exp)
        self.assertNotIn("次数已用完", conn_exp)
        with self.assertRaisesRegex(ValueError, "过期"):
            self._live_guide(env_exp, grant_exp)

        # (c) 登记文件被改 -> connection 告警、拒绝 guide -> 撤销后保留改过的插件并更新 connection、继续拒绝 guide
        env_tamper = self._new_env("conn_tamper_revoke")
        _, _, grant_tamper = self._connect(env_tamper, calls=2, hours=1)
        plugin_file = env_tamper.cfg_dir / "plugins" / "beaver-workshop.js"
        self.assertTrue(plugin_file.is_file())
        edited_bytes = plugin_file.read_bytes() + b"\n// user-modified-keep-me\n"
        plugin_file.write_bytes(edited_bytes)

        _, _, conn_tamper = self._assert_connection_synced(env_tamper)
        self.assertIn("登记文件已变化，请撤销核对", conn_tamper)
        with self.assertRaisesRegex(ValueError, "登记文件已变化"):
            self._live_guide(env_tamper, grant_tamper)

        revoke_res = self._rpc(env_tamper, "disconnect", token=grant_tamper)
        self.assertIn("保留", revoke_res["message"])
        self.assertTrue(plugin_file.is_file(), "改过的插件在撤销后必须保留")
        self.assertEqual(plugin_file.read_bytes(), edited_bytes)
        self.assertIs(self._rpc(env_tamper, "onboard")["installed"], False)

        _, _, conn_revoked = self._assert_connection_synced(env_tamper)
        self.assertEqual(conn_revoked, "原聊天未登记")
        with self.assertRaises(ValueError):
            self._live_guide(env_tamper, grant_tamper)

    def test_3_non_exclusive_old_modes_warn_and_reject_preview(self) -> None:
        for old_mode in (1, 2, 3):
            with self.subTest(old=old_mode):
                env = self._new_env(f"old_mode_{old_mode}")
                self.assertIs(self._rpc(env, "onboard")["available"], True)

                st0 = self._rpc(env, "state")
                team = copy.deepcopy(st0["active"])
                team["old"] = old_mode
                st1 = self._rpc(
                    env,
                    "apply",
                    found=self._fake_found(env),
                    rev=st0["rev"],
                    seq=st0["seq"],
                    team=team,
                )
                self.assertEqual(st1["active"]["old"], old_mode)

                cfg_before = test_onboard._snapshot_tree(env.cfg_dir)
                proj_before = test_onboard._snapshot_tree(env.proj_dir)

                _, _, conn = self._assert_connection_synced(env)
                self.assertEqual(conn, "未登记 · 已有工具分工，无法确认唯一发送方")

                # 填表前（onboard）即不可用并给出明确提示
                ob = self._rpc(env, "onboard")
                self.assertIs(ob["installed"], False)
                self.assertIs(ob["available"], False)
                self.assertIn("其他派活方式", ob["notice"])
                self.assertIn("只用工坊", ob["notice"])
                self.assertIn("未登记", ob["notice"])

                # detect / preview / connect 均拒绝且不改动任何目录
                with self.assertRaises(ValueError):
                    self._rpc(env, "detect", config=str(env.cfg_dir))
                form = self._make_form(env, rev=ob["rev"])
                with self.assertRaises(ValueError):
                    self._rpc(env, "preview", form=form)
                with self.assertRaises(ValueError):
                    self._rpc(env, "connect", form=form, token="forged-token")

                self.assertEqual(test_onboard._snapshot_tree(env.cfg_dir), cfg_before)
                self.assertEqual(test_onboard._snapshot_tree(env.proj_dir), proj_before)

    # ------------------------------------------------------------------
    # 4. beaver_view._map_row 对 pending 的 running / wait 判定
    # ------------------------------------------------------------------

    def test_4_beaver_view_map_row_pending_states(self) -> None:
        now = 1_750_000_000.0
        row_id = "a" * 32
        live_pid = os.getpid()

        with mock.patch.object(beaver_view.time, "time", return_value=now):
            # 活进程且未超时（含 0 与 119.5 秒边界）-> running
            for offset in (0, 10, 119.5):
                with self.subTest(live_offset=offset):
                    row = beaver_view._map_row(
                        row_id,
                        {
                            "status": "pending",
                            "dispatchPid": live_pid,
                            "at": now - offset,
                            "kind": "agy",
                            "slot": 0,
                            "model": "gemini-4",
                        },
                    )
                    self.assertEqual(row["id"], row_id)
                    self.assertEqual(row["kind"], "running")
                    self.assertEqual(row["phase"], "处理中 · 交出待核")
                    self.assertEqual(row["project"], "项目已隐藏")
                    self.assertEqual(row["chat"], "会话已隐藏")
                    self.assertIs(row["canCancel"], False)
                    self.assertEqual(row["steps"][0]["state"], "unknown")

            # 过时（含 120 秒边界）或未来时间戳 -> wait
            for label, ts in (("exact_120s", now - 120), ("stale_600s", now - 600), ("future_1s", now + 1)):
                with self.subTest(stale=label):
                    row = beaver_view._map_row(
                        row_id,
                        {"status": "pending", "dispatchPid": live_pid, "at": ts},
                    )
                    self.assertEqual(row["kind"], "wait")
                    self.assertEqual(row["phase"], "已预占")

            # 进程退出（ESRCH）或无权探测（EPERM）-> wait（不触碰真实外部 PID）
            for label, exc in (
                ("exited", ProcessLookupError(errno.ESRCH, "No such process")),
                ("eperm", PermissionError(errno.EPERM, "Operation not permitted")),
            ):
                with self.subTest(kill_error=label):
                    with mock.patch.object(beaver_view.os, "kill", side_effect=exc) as kill_mock:
                        row = beaver_view._map_row(
                            row_id,
                            {"status": "pending", "dispatchPid": 999999, "at": now - 5},
                        )
                    kill_mock.assert_called_once_with(999999, 0)
                    self.assertEqual(row["kind"], "wait")
                    self.assertEqual(row["phase"], "已预占")

            # 无证据或字段非法 -> 不调用 os.kill，保持 wait
            invalid_bodies: list[tuple[str, dict[str, Any]]] = [
                ("missing_both", {"status": "pending"}),
                ("missing_pid", {"status": "pending", "at": now - 5}),
                ("missing_at", {"status": "pending", "dispatchPid": live_pid}),
                ("pid_none", {"status": "pending", "dispatchPid": None, "at": now - 5}),
                ("pid_bool", {"status": "pending", "dispatchPid": True, "at": now - 5}),
                ("pid_zero", {"status": "pending", "dispatchPid": 0, "at": now - 5}),
                ("pid_neg", {"status": "pending", "dispatchPid": -1, "at": now - 5}),
                ("pid_overflow", {"status": "pending", "dispatchPid": 2**31, "at": now - 5}),
                ("pid_str", {"status": "pending", "dispatchPid": str(live_pid), "at": now - 5}),
                ("pid_float", {"status": "pending", "dispatchPid": float(live_pid), "at": now - 5}),
                ("at_none", {"status": "pending", "dispatchPid": live_pid, "at": None}),
                ("at_bool", {"status": "pending", "dispatchPid": live_pid, "at": True}),
                ("at_str", {"status": "pending", "dispatchPid": live_pid, "at": str(now)}),
                ("at_nan", {"status": "pending", "dispatchPid": live_pid, "at": float("nan")}),
                ("at_inf", {"status": "pending", "dispatchPid": live_pid, "at": float("inf")}),
            ]
            with mock.patch.object(beaver_view.os, "kill", side_effect=_forbid("os.kill")):
                for label, body in invalid_bodies:
                    with self.subTest(no_evidence=label):
                        row = beaver_view._map_row(row_id, body)
                        self.assertEqual(row["kind"], "wait")
                        self.assertEqual(row["phase"], "已预占")


if __name__ == "__main__":
    unittest.main(verbosity=2)
