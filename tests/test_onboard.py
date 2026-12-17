"""面板首次接入（onboard）黑盒验收测试（Python 3.12 / unittest）。

使用方式（由主窗放入验收目录并通过 PYTHONPATH 指向产品 core）：
    PYTHONPATH=/path/to/core python3.12 -m unittest -v test_onboard.py

说明：
- 仅依据任务.md 与接口说明.md 编写，不读取外部代码或个人配置目录。
- 每条用例（含子用例）在当前文件同级的 `_test_onboard_runs/` 下自建独立目录，不删除任何文件。
- RPC 调用期间通过临时环境变量隔离 HOME / XDG_CONFIG_HOME，并拦截标准库网络出口以防意外外发。
- 【主窗核对点】任务.md 与接口说明.md 未给出 `d['panelActive']`（team）的精确字段名
  （四来源列表键名、单项启用/型号/各档键名、主导键名），也未写明分工版本 `rev` 的存储与递增方式。
  这两处已集中隔离在 `_make_team()` 与 `_bump_team_rev()` 中；其余全部断言均不依赖 team 内部键名。
"""

from __future__ import annotations

import contextlib
import copy
import http.client
import json
import os
import socket
import tempfile
import time
import unittest
import urllib.request
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator
from unittest import mock

import legion
import panel

_RUN_ROOT = Path(__file__).resolve().parent / "_test_onboard_runs"
_RUN_STAMP = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{uuid.uuid4().hex[:8]}"

MEMBER_URL = "http://127.0.0.1:27391/v1/chat/completions"

BASE_OPENCODE: dict[str, Any] = {
    "model": "local/gpt-4",
    "provider": {
        "local": {
            "npm": "@ai-sdk/openai-compatible",
            "options": {"baseURL": "http://127.0.0.1:27391/v1"},
            "models": {"gpt-4": {}, "gemini-4": {}},
        }
    },
}


# ---------------------------------------------------------------------------
# 集中隔离的 panelActive 构造与版本递增辅助（待主窗按真实 schema 核对）
# ---------------------------------------------------------------------------


def _make_team(*, flags: list[bool] | None = None, rev: int = 1) -> dict[str, Any]:
    return dict(kinds=['codex','agy','claude','codebuddy'],enabled=[True,True,False,False],
                roles=[[True,False,False],[False,True,False],[False]*3,[False]*3],
                catalog=[['gpt-4'],['gemini-4'],['claude'],['glm']],model=[[[0,0]]*4 for _ in range(4)],
                r=[0,1,-1],order=[1],term=0,old=0,review=-1,audits=[0]*4,flags=flags or [True]*6)

def _bump_team_rev(legion_home: Path, next_rev: int) -> None:
    """更新 panelActive 以触发分工版本 `rev` 变化。

    同时递增 `team['rev']` 并翻转最后一个 `flags`（任务.md 明确字段），
    以兼容「显式 rev 字段」和「按 panelActive 内容计算版本」两种实现；
    若产品将版本存放在其他 store 键或仅靠特定字段触发，请主窗在此对齐。
    """
    with legion.use_home(str(legion_home)):
        with legion.store() as d:
            team = copy.deepcopy(d["panelActive"])
            d["rev"] = next_rev
            team_flags = list(team["flags"])
            team_flags[-1] = not team_flags[-1]
            team["flags"] = team_flags
            d["panelActive"] = team


# ---------------------------------------------------------------------------
# 本地隔离目录、快照与网络拦截辅助
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CaseEnv:
    case_dir: Path
    fake_home: Path
    xdg_config: Path
    legion_home: Path
    cfg_dir: Path
    cfg_file: Path
    proj_dir: Path
    seeded_team: dict[str, Any] | None


def _is_strict_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _snapshot_tree(root: Path) -> dict[str, tuple[str, bytes | str]]:
    """记录目录内全部相对路径、类型与原始内容（忽略 mtime/atime）。"""
    if not root.exists() and not root.is_symlink():
        return {}
    snap: dict[str, tuple[str, bytes | str]] = {}
    for current, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        files.sort()
        cur = Path(current)
        rel_dir = cur.relative_to(root).as_posix()
        if rel_dir != ".":
            snap[rel_dir + "/"] = ("dir", b"")
        for name in dirs:
            p = cur / name
            if p.is_symlink():
                snap[p.relative_to(root).as_posix()] = ("symlink", os.readlink(p))
        for name in files:
            p = cur / name
            rel = p.relative_to(root).as_posix()
            if p.is_symlink():
                snap[rel] = ("symlink", os.readlink(p))
            else:
                snap[rel] = ("file", p.read_bytes())
    return snap


def _diff_snapshots(
    before: dict[str, tuple[str, bytes | str]],
    after: dict[str, tuple[str, bytes | str]],
) -> str:
    added = sorted(set(after) - set(before))
    removed = sorted(set(before) - set(after))
    changed = sorted(k for k in (set(before) & set(after)) if before[k] != after[k])
    parts: list[str] = []
    if added:
        parts.append(f"新增={added}")
    if removed:
        parts.append(f"删除={removed}")
    if changed:
        parts.append(f"变更={changed}")
    return "; ".join(parts) or "无差异"


def _forbid_network(*args: Any, **kwargs: Any) -> Any:
    raise AssertionError(f"接入流程禁止发起网络请求: args={args!r}, kwargs={kwargs!r}")


@contextlib.contextmanager
def _isolated_runtime(env: CaseEnv) -> Iterator[None]:
    """在单次 RPC 调用期间隔离 HOME/XDG 并阻止标准库外发网络请求。"""
    with contextlib.ExitStack() as stack:
        patched = stack.enter_context(
            mock.patch.dict(
                os.environ,
                {
                    "HOME": str(env.fake_home),
                    "XDG_CONFIG_HOME": str(env.xdg_config),
                },
                clear=False,
            )
        )
        patched.pop("OPENCODE_CONFIG", None)
        patched.pop("OPENCODE_CONFIG_DIR", None)
        stack.enter_context(mock.patch.object(socket, "create_connection", side_effect=_forbid_network))
        stack.enter_context(mock.patch.object(urllib.request, "urlopen", side_effect=_forbid_network))
        stack.enter_context(
            mock.patch.object(http.client.HTTPConnection, "connect", side_effect=_forbid_network)
        )
        stack.enter_context(
            mock.patch.object(http.client.HTTPSConnection, "connect", side_effect=_forbid_network)
        )
        yield


def _safe_prefix(label: str) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in label)
    return cleaned[:48] or "case"


class TestOnboardBlackBox(unittest.TestCase):
    def _new_env(
        self,
        label: str | None = None,
        *,
        seed_team: bool = True,
        opencode: dict[str, Any] | None = None,
    ) -> CaseEnv:
        run_dir = _RUN_ROOT / _RUN_STAMP
        run_dir.mkdir(parents=True, exist_ok=True)
        name = _safe_prefix(label or self._testMethodName)
        case_dir = Path(tempfile.mkdtemp(prefix=f"{name}-", dir=str(run_dir))).resolve()

        fake_home = case_dir / "home"
        xdg_config = fake_home / ".config"
        legion_home = fake_home / "legion_home"
        cfg_dir = fake_home / "opencode_cfg"
        proj_dir = fake_home / "project"

        for p in (fake_home, xdg_config, legion_home, cfg_dir, proj_dir):
            p.mkdir(parents=True, exist_ok=True)

        cfg_data = copy.deepcopy(BASE_OPENCODE if opencode is None else opencode)
        cfg_file = cfg_dir / "opencode.json"
        cfg_file.write_text(json.dumps(cfg_data, ensure_ascii=False, indent=2), encoding="utf-8")

        (proj_dir / "README.md").write_text(
            "# Demo\n可发：这是一条允许发送的示例内容。\n内部：请勿外发。\n",
            encoding="utf-8",
        )

        team: dict[str, Any] | None = None
        if seed_team:
            team = _make_team()
            with legion.use_home(str(legion_home)), legion.store() as d:
                d["panelActive"] = copy.deepcopy(team)

        return CaseEnv(
            case_dir=case_dir,
            fake_home=fake_home,
            xdg_config=xdg_config,
            legion_home=legion_home,
            cfg_dir=cfg_dir,
            cfg_file=cfg_file,
            proj_dir=proj_dir,
            seeded_team=team,
        )

    def _rpc(self, env: CaseEnv, op: str, **kwargs: Any) -> Any:
        with _isolated_runtime(env), legion.use_home(str(env.legion_home)):
            return panel.process(dict(op=op, **kwargs))

    def _read_panel_active(self, env: CaseEnv) -> Any:
        with legion.use_home(str(env.legion_home)), legion.store() as d:
            return copy.deepcopy(d.get("panelActive"))

    def _make_form(
        self,
        env: CaseEnv,
        *,
        rev: int,
        config: Path | str | None = None,
        projects: list[str] | None = None,
        provider: str = "local",
        members: list[dict[str, Any]] | None = None,
        calls: int = 10,
        hours: int = 1,
        scope: str = "marked",
        permission: str = "ask",
        manual: bool = True,
    ) -> dict[str, Any]:
        return {
            "rev": rev,
            "config": str(env.cfg_dir if config is None else config),
            "projects": [str(env.proj_dir)] if projects is None else list(projects),
            "provider": provider,
            "members": (
                [{"kind": "agy", "family": "gemini", "url": MEMBER_URL}]
                if members is None
                else copy.deepcopy(members)
            ),
            "calls": calls,
            "hours": hours,
            "scope": scope,
            "permission": permission,
            "manual": manual,
        }

    def _assert_tree_unchanged(
        self,
        root: Path,
        before: dict[str, tuple[str, bytes | str]],
        msg: str,
    ) -> None:
        after = _snapshot_tree(root)
        if after != before:
            self.fail(f"{msg} ({root}): {_diff_snapshots(before, after)}")

    def _assert_status_shape(self, status: Any, *, expect_installed: bool) -> None:
        self.assertIsInstance(status, dict, f"onboard/detect 回包应为 dict，实际: {type(status)}")
        required = (
            "installed",
            "available",
            "config",
            "provider",
            "lead",
            "members",
            "flags",
            "rev",
            "notice",
            "used",
            "calls",
            "expires",
        )
        for key in required:
            self.assertIn(key, status, f"回包缺少字段 {key!r}: {sorted(status.keys())}")

        self.assertIs(status["installed"], expect_installed)
        self.assertIsInstance(status["available"], bool)
        self.assertIsInstance(status["config"], str)
        self.assertIsInstance(status["provider"], str)
        self.assertIsInstance(status["lead"], str)
        self.assertIsInstance(status["notice"], str)
        self.assertTrue(_is_strict_int(status["rev"]), f"rev 应为 int，实际: {status['rev']!r}")
        self.assertTrue(_is_strict_int(status["used"]), f"used 应为 int，实际: {status['used']!r}")
        self.assertTrue(_is_strict_int(status["calls"]), f"calls 应为 int，实际: {status['calls']!r}")
        self.assertTrue(_is_strict_int(status["expires"]), f"expires 应为 int，实际: {status['expires']!r}")

        flags = status["flags"]
        self.assertIsInstance(flags, list)
        self.assertEqual(len(flags), 6, f"flags 应包含 6 个布尔值，实际: {flags!r}")
        for item in flags:
            self.assertIsInstance(item, bool)

        members = status["members"]
        self.assertIsInstance(members, list)
        for member in members:
            self.assertIsInstance(member, dict)
            for mkey in ("kind", "label", "models", "family", "url"):
                self.assertIn(mkey, member, f"member 缺少字段 {mkey!r}")
            self.assertIsInstance(member["kind"], str)
            self.assertIsInstance(member["label"], str)
            self.assertIsInstance(member["models"], list)
            for model in member["models"]:
                self.assertIsInstance(model, str)
            self.assertIsInstance(member["family"], str)
            self.assertIsInstance(member["url"], str)

    def _assert_preview_shape(self, res: Any, env: CaseEnv) -> tuple[str, str]:
        self.assertIsInstance(res, dict, f"preview 回包应为 dict，实际: {type(res)}")
        self.assertIn("summary", res)
        self.assertIn("token", res)
        summary = res["summary"]
        token = res["token"]
        self.assertIsInstance(summary, str)
        self.assertIsInstance(token, str)
        self.assertTrue(summary.strip(), "preview.summary 不能为空")
        self.assertGreaterEqual(len(summary.splitlines()), 2, f"preview.summary 应为多行纯文字: {summary!r}")
        self.assertIn("local", summary)
        self.assertIn(env.proj_dir.name, summary)
        self.assertTrue(token.strip(), "preview.token 不能为空")
        return summary, token

    def _assert_message_shape(self, res: Any, op: str) -> str:
        self.assertIsInstance(res, dict, f"{op} 回包应为 dict，实际: {type(res)}")
        self.assertIn("message", res, f"{op} 回包缺少 message")
        msg = res["message"]
        self.assertIsInstance(msg, str)
        self.assertTrue(msg.strip(), f"{op}.message 不能为空")
        return msg

    def _preview_and_connect(
        self,
        env: CaseEnv,
        **form_overrides: Any,
    ) -> tuple[dict[str, Any], str, dict[str, Any]]:
        status = self._rpc(env, "onboard")
        self.assertIs(status["available"], True)
        self.assertIs(status["installed"], False)
        form = self._make_form(env, rev=status["rev"], **form_overrides)
        preview_res = self._rpc(env, "preview", form=form)
        _, preview_tok = self._assert_preview_shape(preview_res, env)
        connect_res = self._rpc(env, "connect", form=form, token=preview_tok)
        self._assert_message_shape(connect_res, "connect")
        return form, preview_tok, connect_res

    def _read_opencode(self, env: CaseEnv) -> dict[str, Any]:
        return json.loads(env.cfg_file.read_text(encoding="utf-8"))

    # -----------------------------------------------------------------------
    # 1. 未采用与识别连接
    # -----------------------------------------------------------------------

    def test_unavailable_without_panel_active(self) -> None:
        env = self._new_env(seed_team=False)
        cfg_before = _snapshot_tree(env.cfg_dir)
        proj_before = _snapshot_tree(env.proj_dir)

        status = self._rpc(env, "onboard")
        self.assertIsInstance(status, dict)
        self.assertIs(status.get("available"), False)
        self.assertIs(status.get("installed"), False)
        if "notice" in status:
            self.assertIsInstance(status["notice"], str)

        form = self._make_form(env, rev=0)
        with self.assertRaises(ValueError):
            self._rpc(env, "preview", form=form)
        with self.assertRaises(ValueError):
            self._rpc(env, "connect", form=form, token="missing-token")

        self._assert_tree_unchanged(env.cfg_dir, cfg_before, "未采用时配置目录不得被改动")
        self._assert_tree_unchanged(env.proj_dir, proj_before, "未采用时项目目录不得被改动")

    def test_detect_reads_specified_config_without_network_or_writes(self) -> None:
        env = self._new_env()
        cfg_before = _snapshot_tree(env.cfg_dir)
        proj_before = _snapshot_tree(env.proj_dir)
        xdg_before = _snapshot_tree(env.xdg_config)
        legion_before = _snapshot_tree(env.legion_home)

        initial = self._rpc(env, "onboard")
        self._assert_status_shape(initial, expect_installed=False)
        self.assertIs(initial["available"], True)
        self.assertEqual(initial["flags"], [True] * 6)
        self.assertEqual([m["kind"] for m in initial["members"]], ["agy"])

        detected = self._rpc(env, "detect", config=str(env.cfg_dir))
        self._assert_status_shape(detected, expect_installed=False)
        self.assertIs(detected["available"], True)
        self.assertEqual(Path(detected["config"]).resolve(), env.cfg_dir.resolve())
        self.assertEqual(detected["provider"], "local")
        self.assertIn("gpt-4", detected["lead"])
        self.assertEqual(detected["flags"], [True] * 6)

        kinds = [m["kind"] for m in detected["members"]]
        self.assertEqual(kinds, ["agy"])
        self.assertIn("gemini-4", detected["members"][0]["models"])

        self._assert_tree_unchanged(env.cfg_dir, cfg_before, "onboard/detect 不得修改配置目录")
        self._assert_tree_unchanged(env.proj_dir, proj_before, "onboard/detect 不得修改项目目录")
        self._assert_tree_unchanged(env.xdg_config, xdg_before, "onboard/detect 不得写入默认配置目录")
        self._assert_tree_unchanged(env.legion_home, legion_before, "onboard/detect 不得修改 legion home")

    # -----------------------------------------------------------------------
    # 2. 预览只读与参数校验
    # -----------------------------------------------------------------------

    def test_preview_is_read_only_and_returns_summary_and_token(self) -> None:
        env = self._new_env()
        before_status = self._rpc(env, "onboard")
        self._assert_status_shape(before_status, expect_installed=False)
        self.assertIs(before_status["available"], True)

        cfg_before = _snapshot_tree(env.cfg_dir)
        proj_before = _snapshot_tree(env.proj_dir)
        xdg_before = _snapshot_tree(env.xdg_config)
        legion_before = _snapshot_tree(env.legion_home)

        form = self._make_form(env, rev=before_status["rev"])
        first = self._rpc(env, "preview", form=form)
        summary1, _ = self._assert_preview_shape(first, env)
        self.assertIn("10", summary1)

        self._assert_tree_unchanged(env.cfg_dir, cfg_before, "preview 必须只读：配置目录发生变化")
        self._assert_tree_unchanged(env.proj_dir, proj_before, "preview 必须只读：项目目录发生变化")
        self._assert_tree_unchanged(env.xdg_config, xdg_before, "preview 必须只读：默认配置目录发生变化")
        self._assert_tree_unchanged(
            env.legion_home,
            legion_before,
            "preview 必须只读：legion home 发生变化（若产品有意在 preview 持久化一次性待确认记录，请主窗复核）",
        )
        self.assertEqual(self._read_panel_active(env), env.seeded_team)

        # 重复预览同样不得产生落盘或改变已安装状态
        second = self._rpc(env, "preview", form=form)
        self._assert_preview_shape(second, env)
        self._assert_tree_unchanged(env.cfg_dir, cfg_before, "重复 preview 不得修改配置目录")
        self._assert_tree_unchanged(env.proj_dir, proj_before, "重复 preview 不得修改项目目录")

        after_status = self._rpc(env, "onboard")
        self.assertIs(after_status["installed"], False)
        self.assertEqual(after_status["rev"], before_status["rev"])

    def test_preview_rejects_invalid_form_without_writes(self) -> None:
        cases = [
            "calls_zero",
            "calls_negative",
            "hours_zero",
            "hours_negative",
            "scope_invalid",
            "permission_invalid",
            "family_non_alpha",
            "family_empty",
            "url_empty",
            "url_bad_scheme",
            "projects_empty",
            "projects_relative",
            "projects_missing",
            "member_disabled",
            "member_lead",
            "member_secret_field",
            "form_extra_field",
            "form_missing_manual",
            "config_missing",
            "config_without_json",
        ]
        for case_name in cases:
            with self.subTest(case=case_name):
                env = self._new_env(label=f"bad_form_{case_name}")
                rev = self._rpc(env, "onboard")["rev"]
                form = self._make_form(env, rev=rev)

                if case_name == "calls_zero":
                    form["calls"] = 0
                elif case_name == "calls_negative":
                    form["calls"] = -1
                elif case_name == "hours_zero":
                    form["hours"] = 0
                elif case_name == "hours_negative":
                    form["hours"] = -1
                elif case_name == "scope_invalid":
                    form["scope"] = "invalid"
                elif case_name == "permission_invalid":
                    form["permission"] = "deny"
                elif case_name == "family_non_alpha":
                    form["members"][0]["family"] = "gemini-4"
                elif case_name == "family_empty":
                    form["members"][0]["family"] = ""
                elif case_name == "url_empty":
                    form["members"][0]["url"] = ""
                elif case_name == "url_bad_scheme":
                    form["members"][0]["url"] = "javascript:alert(1)"
                elif case_name == "projects_empty":
                    form["projects"] = []
                elif case_name == "projects_relative":
                    form["projects"] = ["relative/project"]
                elif case_name == "projects_missing":
                    form["projects"] = [str(env.fake_home / "no_such_project")]
                elif case_name == "member_disabled":
                    form["members"][0]["kind"] = "claude"
                elif case_name == "member_lead":
                    form["members"][0]["kind"] = "codex"
                elif case_name == "member_secret_field":
                    form["members"][0]["apiKey"] = "sk-forbidden"
                elif case_name == "form_extra_field":
                    form["extra"] = "unexpected"
                elif case_name == "form_missing_manual":
                    del form["manual"]
                elif case_name == "config_missing":
                    form["config"] = str(env.fake_home / "no_such_cfg")
                elif case_name == "config_without_json":
                    empty_cfg = env.fake_home / "empty_cfg"
                    empty_cfg.mkdir(parents=True, exist_ok=True)
                    form["config"] = str(empty_cfg)

                cfg_before = _snapshot_tree(env.cfg_dir)
                proj_before = _snapshot_tree(env.proj_dir)
                with self.assertRaises(ValueError, msg=f"非法表单 {case_name} 应抛出 ValueError"):
                    self._rpc(env, "preview", form=form)
                self._assert_tree_unchanged(env.cfg_dir, cfg_before, f"{case_name} 失败后配置目录不得变更")
                self._assert_tree_unchanged(env.proj_dir, proj_before, f"{case_name} 失败后项目目录不得变更")

    # -----------------------------------------------------------------------
    # 3. 篡改表单、改配置、改分工版本后旧 token 失效
    # -----------------------------------------------------------------------

    def test_connect_rejects_tampered_form_and_bad_token(self) -> None:
        cases = [
            "hours",
            "calls",
            "scope",
            "permission",
            "manual",
            "projects_add",
            "projects_replace",
            "provider",
            "member_url",
            "member_family",
            "member_kind",
            "members_empty",
            "config_dir",
            "rev",
            "extra_key",
            "token_empty",
            "token_wrong",
            "token_suffix",
            "token_truncated",
        ]
        for case_name in cases:
            with self.subTest(tamper=case_name):
                env = self._new_env(label=f"tamper_{case_name}")
                rev = self._rpc(env, "onboard")["rev"]
                form = self._make_form(env, rev=rev)
                _, token = self._assert_preview_shape(self._rpc(env, "preview", form=form), env)

                tampered = copy.deepcopy(form)
                send_token = token
                alt_cfg: Path | None = None
                alt_cfg_before: dict[str, tuple[str, bytes | str]] | None = None

                if case_name == "hours":
                    tampered["hours"] = 2
                elif case_name == "calls":
                    tampered["calls"] = 5
                elif case_name == "scope":
                    tampered["scope"] = "all"
                elif case_name == "permission":
                    tampered["permission"] = "allow"
                elif case_name == "manual":
                    tampered["manual"] = False
                elif case_name in ("projects_add", "projects_replace"):
                    extra_proj = env.fake_home / "extra_project"
                    extra_proj.mkdir(parents=True, exist_ok=True)
                    if case_name == "projects_add":
                        tampered["projects"].append(str(extra_proj))
                    else:
                        tampered["projects"] = [str(extra_proj)]
                elif case_name == "provider":
                    tampered["provider"] = "other"
                elif case_name == "member_url":
                    tampered["members"][0]["url"] = "http://127.0.0.1:27392/v1/chat/completions"
                elif case_name == "member_family":
                    tampered["members"][0]["family"] = "claude"
                elif case_name == "member_kind":
                    tampered["members"][0]["kind"] = "claude"
                elif case_name == "members_empty":
                    tampered["members"] = []
                elif case_name == "config_dir":
                    alt_cfg = env.fake_home / "alt_opencode_cfg"
                    alt_cfg.mkdir(parents=True, exist_ok=True)
                    (alt_cfg / "opencode.json").write_text(
                        env.cfg_file.read_text(encoding="utf-8"),
                        encoding="utf-8",
                    )
                    alt_cfg_before = _snapshot_tree(alt_cfg)
                    tampered["config"] = str(alt_cfg)
                elif case_name == "rev":
                    tampered["rev"] = rev + 1
                elif case_name == "extra_key":
                    tampered["extra"] = "tampered"
                elif case_name == "token_empty":
                    send_token = ""
                elif case_name == "token_wrong":
                    send_token = "not-a-valid-token"
                elif case_name == "token_suffix":
                    send_token = token + "x"
                elif case_name == "token_truncated":
                    send_token = token[:-1]

                cfg_before = _snapshot_tree(env.cfg_dir)
                proj_before = _snapshot_tree(env.proj_dir)
                xdg_before = _snapshot_tree(env.xdg_config)

                with self.assertRaises(ValueError, msg=f"篡改 {case_name} 后 connect 应抛出 ValueError"):
                    self._rpc(env, "connect", form=tampered, token=send_token)

                self._assert_tree_unchanged(env.cfg_dir, cfg_before, f"篡改 {case_name} 不得写入配置目录")
                self._assert_tree_unchanged(env.proj_dir, proj_before, f"篡改 {case_name} 不得写入项目目录")
                self._assert_tree_unchanged(env.xdg_config, xdg_before, f"篡改 {case_name} 不得写入默认配置目录")
                if alt_cfg is not None and alt_cfg_before is not None:
                    self._assert_tree_unchanged(alt_cfg, alt_cfg_before, "篡改 config 不得写入目标配置目录")
                self.assertIs(self._rpc(env, "onboard")["installed"], False)

    def test_config_change_invalidates_old_token(self) -> None:
        for case_name in ("models_added", "unrelated_top_level_added"):
            with self.subTest(change=case_name):
                env = self._new_env(label=f"cfg_change_{case_name}")
                rev = self._rpc(env, "onboard")["rev"]
                form = self._make_form(env, rev=rev)
                _, tok1 = self._assert_preview_shape(self._rpc(env, "preview", form=form), env)

                updated_cfg = self._read_opencode(env)
                if case_name == "models_added":
                    updated_cfg["provider"]["local"]["models"]["gpt-4-mini"] = {}
                else:
                    updated_cfg["theme"] = "dark"
                    updated_cfg["mcp"] = {
                        "local_keep": {"type": "local", "command": ["echo", "ok"]}
                    }
                env.cfg_file.write_text(
                    json.dumps(updated_cfg, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                cfg_after_edit = _snapshot_tree(env.cfg_dir)

                with self.assertRaises(ValueError, msg=f"修改配置({case_name})后旧 token 必须失效"):
                    self._rpc(env, "connect", form=form, token=tok1)
                self._assert_tree_unchanged(env.cfg_dir, cfg_after_edit, "旧 token 被拦时不得改写配置")
                self.assertIs(self._rpc(env, "onboard")["installed"], False)

                # 重新预览应拿到新 token 并可正常确认，证明前一步拦截源于配置变更而非配置本身非法
                _, tok2 = self._assert_preview_shape(self._rpc(env, "preview", form=form), env)
                self.assertNotEqual(tok2, tok1)
                self._assert_message_shape(self._rpc(env, "connect", form=form, token=tok2), "connect")
                self.assertIs(self._rpc(env, "onboard")["installed"], True)

    def test_team_revision_change_invalidates_old_token(self) -> None:
        env = self._new_env()
        s1 = self._rpc(env, "onboard")
        rev1 = s1["rev"]
        form1 = self._make_form(env, rev=rev1)
        _, tok1 = self._assert_preview_shape(self._rpc(env, "preview", form=form1), env)

        _bump_team_rev(env.legion_home, next_rev=rev1 + 1)
        s2 = self._rpc(env, "onboard")
        self.assertIs(s2["available"], True, "更新分工版本后仍应保持 available=True")
        rev2 = s2["rev"]
        self.assertNotEqual(
            rev2,
            rev1,
            "修改 panelActive 后 onboard().rev 未变化，请核对 _bump_team_rev 是否匹配产品的版本字段",
        )

        cfg_before = _snapshot_tree(env.cfg_dir)
        # 1) 沿用旧 form.rev + 旧 token 必须失败
        with self.assertRaises(ValueError):
            self._rpc(env, "connect", form=form1, token=tok1)
        self._assert_tree_unchanged(env.cfg_dir, cfg_before, "旧 rev 确认被拦时不得改写配置")
        self.assertIs(self._rpc(env, "onboard")["installed"], False)

        # 2) 即使调用方把 form.rev 改成新版本，旧 token 仍必须失败
        form2 = self._make_form(env, rev=rev2)
        with self.assertRaises(ValueError):
            self._rpc(env, "connect", form=form2, token=tok1)
        self._assert_tree_unchanged(env.cfg_dir, cfg_before, "新 rev 配旧 token 被拦时不得改写配置")
        self.assertIs(self._rpc(env, "onboard")["installed"], False)

        # 3) 基于新 rev 重新预览并确认应成功
        _, tok2 = self._assert_preview_shape(self._rpc(env, "preview", form=form2), env)
        self.assertNotEqual(tok2, tok1)
        self._assert_message_shape(self._rpc(env, "connect", form=form2, token=tok2), "connect")
        self.assertIs(self._rpc(env, "onboard")["installed"], True)

    # -----------------------------------------------------------------------
    # 4. 确认成功与重放不可覆盖
    # -----------------------------------------------------------------------

    def test_connect_succeeds_and_updates_status(self) -> None:
        env = self._new_env()
        cfg_before = _snapshot_tree(env.cfg_dir)
        proj_before = _snapshot_tree(env.proj_dir)
        xdg_before = _snapshot_tree(env.xdg_config)

        _, preview_tok, _ = self._preview_and_connect(env)

        status = self._rpc(env, "onboard")
        self._assert_status_shape(status, expect_installed=True)
        self.assertIs(status["available"], True)
        self.assertEqual(Path(status["config"]).resolve(), env.cfg_dir.resolve())
        self.assertEqual(status["provider"], "local")
        self.assertIn("gpt-4", status["lead"])
        self.assertEqual(status["flags"], [True] * 6)
        self.assertEqual(status["calls"], 10)
        self.assertEqual(status["used"], 0)
        self.assertGreater(status["expires"], 0)

        self.assertIn("token", status, "已接入状态下 onboard 应返回用于 disconnect 的 token")
        self.assertIsInstance(status["token"], str)
        self.assertTrue(status["token"].strip(), "撤权 token 不能为空")
        self.assertNotEqual(status["token"], preview_tok, "撤权 token 不应直接复用预览 token")

        self.assertNotEqual(_snapshot_tree(env.cfg_dir), cfg_before, "connect 成功后配置目录应有接入产物")
        cfg_data = self._read_opencode(env)
        self.assertEqual(cfg_data.get("model"), "local/gpt-4")
        self.assertEqual(cfg_data.get("provider", {}).get("local"), BASE_OPENCODE["provider"]["local"])

        self._assert_tree_unchanged(env.proj_dir, proj_before, "connect 不得修改项目目录")
        self._assert_tree_unchanged(env.xdg_config, xdg_before, "connect 不得写入默认配置目录")
        self.assertEqual(self._read_panel_active(env), env.seeded_team)

    def test_replay_same_token_cannot_overwrite(self) -> None:
        env = self._new_env()
        form, preview_tok, _ = self._preview_and_connect(env)

        cfg_after_connect = _snapshot_tree(env.cfg_dir)
        status_before = self._rpc(env, "onboard")

        with self.assertRaises(ValueError):
            self._rpc(env, "connect", form=form, token=preview_tok)

        self._assert_tree_unchanged(env.cfg_dir, cfg_after_connect, "重放同一 token 不得覆盖配置目录")
        status_after = self._rpc(env, "onboard")
        self.assertIs(status_after["installed"], True)
        self.assertEqual(status_after["calls"], 10)
        self.assertEqual(status_after["used"], 0)
        self.assertEqual(status_after["token"], status_before["token"])
        self.assertGreater(status_after["expires"], 0)
        self.assertLessEqual(status_after["expires"], status_before["expires"])

    def test_second_preview_cannot_overwrite_installed(self) -> None:
        env = self._new_env()
        rev = self._rpc(env, "onboard")["rev"]

        # 先申请一份不同参数的预览（calls=5, scope=all），再申请并确认标准表单（calls=10, scope=marked），
        # 无论后端是单槽还是多槽待确认，标准表单都应能正常完成首次接入。
        conflict_form = self._make_form(env, rev=rev, calls=5, scope="all")
        _, conflict_tok = self._assert_preview_shape(self._rpc(env, "preview", form=conflict_form), env)

        active_form = self._make_form(env, rev=rev)
        _, active_tok = self._assert_preview_shape(self._rpc(env, "preview", form=active_form), env)
        self._assert_message_shape(self._rpc(env, "connect", form=active_form, token=active_tok), "connect")

        cfg_after_connect = _snapshot_tree(env.cfg_dir)
        status_before = self._rpc(env, "onboard")
        self.assertEqual(status_before["calls"], 10)

        # 接入前预取的另一份预览 token 不得覆盖已接入状态
        with self.assertRaises(ValueError):
            self._rpc(env, "connect", form=conflict_form, token=conflict_tok)
        self._assert_tree_unchanged(env.cfg_dir, cfg_after_connect, "并发旧预览 token 不得覆盖配置目录")

        # 已接入后再次尝试重新 preview + connect 同样不得覆盖
        try:
            fresh_preview = self._rpc(env, "preview", form=conflict_form)
        except ValueError:
            pass
        else:
            _, fresh_tok = self._assert_preview_shape(fresh_preview, env)
            with self.assertRaises(ValueError):
                self._rpc(env, "connect", form=conflict_form, token=fresh_tok)

        self._assert_tree_unchanged(env.cfg_dir, cfg_after_connect, "已接入状态下二次接入不得覆盖配置目录")
        status_after = self._rpc(env, "onboard")
        self.assertIs(status_after["installed"], True)
        self.assertEqual(status_after["calls"], 10)
        self.assertEqual(status_after["token"], status_before["token"])

    def test_consumed_token_cannot_replay_after_disconnect(self) -> None:
        env = self._new_env()
        form, preview_tok, _ = self._preview_and_connect(env)
        revoke_tok = self._rpc(env, "onboard")["token"]
        self._assert_message_shape(self._rpc(env, "disconnect", token=revoke_tok), "disconnect")

        cfg_after_disconnect = _snapshot_tree(env.cfg_dir)
        with self.assertRaises(ValueError):
            self._rpc(env, "connect", form=form, token=preview_tok)
        self._assert_tree_unchanged(env.cfg_dir, cfg_after_disconnect, "撤销后重放已用 token 不得重新写入")
        self.assertIs(self._rpc(env, "onboard")["installed"], False)

    # -----------------------------------------------------------------------
    # 5. 错误撤权 token 被拦、正常撤权不动已有设置
    # -----------------------------------------------------------------------

    def test_disconnect_rejects_wrong_token_and_keeps_installation(self) -> None:
        env = self._new_env()
        _, preview_tok, _ = self._preview_and_connect(env)

        status_before = self._rpc(env, "onboard")
        revoke_tok = status_before["token"]
        cfg_after_connect = _snapshot_tree(env.cfg_dir)

        bad_inputs: list[tuple[str, dict[str, Any]]] = [
            ("wrong", {"token": "wrong-revoke-token"}),
            ("suffix", {"token": revoke_tok + "x"}),
            ("truncated", {"token": revoke_tok[:-1]}),
            ("empty", {"token": ""}),
            ("none", {"token": None}),
            ("preview_token", {"token": preview_tok}),
            ("missing_key", {}),
        ]
        for label, kwargs in bad_inputs:
            with self.subTest(bad_token=label):
                with self.assertRaises(ValueError, msg=f"错误撤权 token({label}) 应抛出 ValueError"):
                    self._rpc(env, "disconnect", **kwargs)
                self._assert_tree_unchanged(env.cfg_dir, cfg_after_connect, f"错误撤权({label})不得改写配置")
                current = self._rpc(env, "onboard")
                self.assertIs(current["installed"], True)
                self.assertEqual(current["token"], revoke_tok)

        # 拦截多次错误撤权后，正确撤权 token 仍应可用
        self._assert_message_shape(self._rpc(env, "disconnect", token=revoke_tok), "disconnect")
        self.assertIs(self._rpc(env, "onboard")["installed"], False)

    def test_disconnect_when_not_installed_rejected(self) -> None:
        env = self._new_env()
        cfg_before = _snapshot_tree(env.cfg_dir)
        with self.assertRaises(ValueError):
            self._rpc(env, "disconnect", token="any-token")
        self._assert_tree_unchanged(env.cfg_dir, cfg_before, "未接入时撤权不得修改配置")
        self.assertIs(self._rpc(env, "onboard")["installed"], False)

    def test_disconnect_preserves_existing_settings_and_allows_reconnect(self) -> None:
        existing_other = {
            "npm": "@ai-sdk/openai-compatible",
            "options": {"baseURL": "http://127.0.0.1:27399/v1"},
            "models": {"keep-model": {}},
        }
        existing_mcp = {"type": "local", "command": ["echo", "keep"]}
        rich_opencode = copy.deepcopy(BASE_OPENCODE)
        rich_opencode["provider"]["existing_other"] = copy.deepcopy(existing_other)
        rich_opencode["theme"] = "paper"
        rich_opencode["mcp"] = {"existing_mcp": copy.deepcopy(existing_mcp)}
        rich_opencode["plugin"] = ["existing-plugin"]

        env = self._new_env(opencode=rich_opencode)
        extra_note = env.cfg_dir / "user_extra.txt"
        extra_note.write_text("do-not-touch\n", encoding="utf-8")
        extra_plugin_dir = env.cfg_dir / "plugins"
        extra_plugin_dir.mkdir(parents=True, exist_ok=True)
        extra_plugin = extra_plugin_dir / "keep_me.js"
        extra_plugin.write_text("export default {};\n", encoding="utf-8")
        proj_before = _snapshot_tree(env.proj_dir)

        self._preview_and_connect(env)
        post_connect_cfg = _snapshot_tree(env.cfg_dir)
        revoke_tok = self._rpc(env, "onboard")["token"]

        self._assert_message_shape(self._rpc(env, "disconnect", token=revoke_tok), "disconnect")
        self.assertIs(self._rpc(env, "onboard")["installed"], False)
        self.assertNotEqual(_snapshot_tree(env.cfg_dir), post_connect_cfg, "正常撤权应清理接入产物")

        after_cfg = self._read_opencode(env)
        self.assertEqual(after_cfg.get("model"), "local/gpt-4")
        self.assertEqual(after_cfg.get("provider", {}).get("local"), BASE_OPENCODE["provider"]["local"])
        self.assertEqual(after_cfg.get("provider", {}).get("existing_other"), existing_other)
        self.assertEqual(set(after_cfg.get("provider", {}).keys()), {"local", "existing_other"})
        self.assertEqual(after_cfg.get("theme"), "paper")
        self.assertEqual(after_cfg.get("mcp"), {"existing_mcp": existing_mcp})
        self.assertEqual(after_cfg.get("plugin"), ["existing-plugin"])

        self.assertTrue(extra_note.is_file())
        self.assertEqual(extra_note.read_text(encoding="utf-8"), "do-not-touch\n")
        self.assertTrue(extra_plugin.is_file())
        self.assertEqual(extra_plugin.read_text(encoding="utf-8"), "export default {};\n")
        self._assert_tree_unchanged(env.proj_dir, proj_before, "撤权不得修改项目目录")
        self.assertEqual(self._read_panel_active(env), env.seeded_team)

        # 撤权 token 不可重放
        with self.assertRaises(ValueError):
            self._rpc(env, "disconnect", token=revoke_tok)

        # 撤权后允许重新走 preview + connect 再次接入
        self._preview_and_connect(env)
        self.assertIs(self._rpc(env, "onboard")["installed"], True)

    def test_disconnect_preserves_post_connect_user_edits(self) -> None:
        env = self._new_env()
        self._preview_and_connect(env)
        revoke_tok = self._rpc(env, "onboard")["token"]

        # 模拟用户在接入后自行修改无关设置，验证撤权不是用旧快照整份覆盖回滚
        current_cfg = self._read_opencode(env)
        current_cfg["after_connect_theme"] = "sand"
        env.cfg_file.write_text(json.dumps(current_cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        user_file = env.cfg_dir / "after_connect.txt"
        user_file.write_text("keep-after\n", encoding="utf-8")

        self._assert_message_shape(self._rpc(env, "disconnect", token=revoke_tok), "disconnect")
        self.assertIs(self._rpc(env, "onboard")["installed"], False)

        after_cfg = self._read_opencode(env)
        self.assertEqual(after_cfg.get("after_connect_theme"), "sand")
        self.assertEqual(after_cfg.get("model"), "local/gpt-4")
        self.assertEqual(after_cfg.get("provider", {}).get("local"), BASE_OPENCODE["provider"]["local"])
        self.assertTrue(user_file.is_file())
        self.assertEqual(user_file.read_text(encoding="utf-8"), "keep-after\n")


if __name__ == "__main__":
    unittest.main()
