"""Mac desktop-lead contract tests.

Isolated via temporary HOME/LEGION_HOME and mocked scan/discover/activate/call.
Never launches real clients, invokes models, contacts networks, or touches real settings.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

CORE_DIR = str(Path(__file__).resolve().parents[1] / "core")
if CORE_DIR not in sys.path:
    sys.path.insert(0, CORE_DIR)

import legion as L


def do(op, **kwargs):
    return L.action(dict(v=1, op=op, **kwargs))


class DesktopLeadBase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="desktop-lead-")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.bin = self.home / "bin"
        self.bin.mkdir()
        self.legion_home = self.home / "team"
        self.tools = []
        self.agy_models = []

        real_discover = L.clients.discover

        def fake_discover(kind, path):
            if kind == "agy":
                L.clients.executable(kind, path)
                return list(self.agy_models)
            return real_discover(kind, path)

        env_patch = patch.dict(
            os.environ,
            HOME=str(self.home),
            LEGION_HOME=str(self.legion_home),
            LEGION_LAUNCH="",
            LEGION_WORKER="",
            LEGION_PANEL_SESSION="",
            CODEX_HOME="",
            CODEX_THREAD_ID="",
            ANTIGRAVITY_AGENT="",
            CODEBUDDY_SESSION_ID="",
            CLAUDE_CODE_SESSION_ID="",
        )
        win_patch = patch.object(L.clients, "WIN", False)
        paths_patch = patch.object(L.clients, "paths", return_value=[self.bin])
        scan_patch = patch.object(L.clients, "scan", return_value=self.tools)
        discover_patch = patch.object(
            L.clients, "discover", side_effect=fake_discover
        )
        activate_patch = patch.object(L.clients, "activate")
        call_patch = patch.object(
            L.clients,
            "call",
            return_value={"answer": "LEGION_OK", "served": ""},
        )
        confirm_patch = patch.object(
            L.clients,
            "confirm",
            side_effect=AssertionError("unexpected confirm dialog"),
        )

        for ctx in (
            env_patch,
            win_patch,
            paths_patch,
            scan_patch,
            discover_patch,
            activate_patch,
            call_patch,
            confirm_patch,
        ):
            started = ctx.start()
            self.addCleanup(ctx.stop)
            if ctx is discover_patch:
                self.discover = started
            elif ctx is activate_patch:
                self.activate = started
            elif ctx is call_patch:
                self.call = started

    def add_tool(self, kind, name=None):
        path = self.bin / kind
        path.touch(mode=0o700)
        path_str = str(path)
        label = name or L.clients.TOOLS[kind][0]
        if not any(t["kind"] == kind and t["path"] == path_str for t in self.tools):
            self.tools.append(dict(kind=kind, path=path_str, name=label))
        return path

    def write_codex_cache(self, slugs):
        cache = self.home / ".codex" / "models_cache.json"
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(
            json.dumps({"models": [{"slug": slug} for slug in slugs]}),
            encoding="utf-8",
        )
        return cache

    def write_codebuddy_models(self, models):
        cfg = self.home / ".codebuddy" / "models.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(
            json.dumps({"models": [{"id": m, "enabled": True} for m in models]}),
            encoding="utf-8",
        )
        return cfg

    def add_enabled_member(self, kind, model, path=None):
        target_path = path or self.add_tool(kind)
        member = do("add", kind=kind, model=model, endpoint=str(target_path))
        do("edit", id=member["id"], enabled=True)
        return member["id"]

    def find_item(self, plan, model):
        matches = [x for x in plan["items"] if x["model"] == model]
        self.assertEqual(len(matches), 1, f"expected unique model {model} in plan")
        return matches[0]

    def try_adopt(self, plan, pick, locked):
        quoted = do("quote", token=plan["token"], pick=pick, locked=locked)
        return do("apply_plan", token=quoted["token"])

    def setup_codex_and_agy(self):
        self.add_tool("codex")
        self.write_codex_cache(["gpt-test"])
        self.add_tool("agy")
        self.agy_models = ["gemini-4-neon-xhigh"]

    def adopt_codex_desktop_and_agy(self):
        plan = do("plan", online=True)
        codex_item = self.find_item(plan, "gpt-test")
        gemini_item = self.find_item(plan, "gemini-4-neon-xhigh")
        quoted = do(
            "quote",
            token=plan["token"],
            pick=[codex_item["id"], gemini_item["id"], ""],
            locked=[True, True, True],
        )
        do("apply_plan", token=quoted["token"])
        return plan, quoted, codex_item, gemini_item

    def adopt_codebuddy_three_roles(self):
        cb_models = [
            "workbuddy/deepseek-v4",
            "workbuddy/glm-5",
            "workbuddy/kimi-k3",
        ]
        self.add_tool("codebuddy")
        self.write_codebuddy_models(cb_models)
        plan = do("plan")
        cb_pick = [self.find_item(plan, m)["id"] for m in cb_models]
        quoted = do(
            "quote",
            token=plan["token"],
            pick=cb_pick,
            locked=[True, True, True],
        )
        do("apply_plan", token=quoted["token"])
        with L.store() as d:
            launch = d.get("leadLaunch")
        self.assertTrue(launch)
        with patch.dict(
            os.environ,
            LEGION_LAUNCH=launch,
            CODEBUDDY_SESSION_ID="cb-cli-session-1",
        ):
            do("guidance")
        return cb_models, launch


class DesktopLeadSelectTests(DesktopLeadBase):
    """Requirement 1: select role=lead with leadMode=desktop vs leadMode=cli."""

    def test_codex_select_desktop_skips_activate_and_clears_old_binding(self):
        codex_path = self.add_tool("codex")
        codex_id = self.add_enabled_member("codex", "gpt-test", codex_path)

        # First bind Codex in CLI mode so leadLaunch and leadRead exist.
        do("select", role="lead", id=codex_id, leadMode="cli")
        self.assertEqual(self.activate.call_count, 1)
        self.assertEqual(self.activate.call_args.args[0], "codex")
        self.assertEqual(self.activate.call_args.args[2], "gpt-test")
        self.call.assert_not_called()

        with L.store() as d:
            old_launch = d.get("leadLaunch")
        self.assertTrue(old_launch)

        with patch.dict(
            os.environ,
            LEGION_LAUNCH=old_launch,
            CODEX_THREAD_ID="codex-cli-thread-1",
        ):
            do("guidance")

        with L.store() as d:
            self.assertTrue(d.get("leadRead"))
        epoch_before = do("state")["leadEpoch"]

        # Switch to desktop mode: must not activate or call, must clear old bindings and bump epoch.
        self.activate.reset_mock()
        self.call.reset_mock()
        do("select", role="lead", id=codex_id, leadMode="desktop")
        self.activate.assert_not_called()
        self.call.assert_not_called()

        state = do("state")
        self.assertEqual(state["lead"], codex_id)
        self.assertGreater(state["leadEpoch"], epoch_before)
        with L.store() as d:
            self.assertFalse(d.get("leadLaunch"))
            self.assertFalse(d.get("leadRead"))

        with patch.dict(
            os.environ,
            LEGION_LAUNCH=old_launch,
            CODEX_THREAD_ID="codex-cli-thread-1",
        ):
            self.assertRaises(ValueError, do, "guidance")

        # Switching back to CLI mode must still activate and issue a fresh binding.
        epoch_desktop = state["leadEpoch"]
        do("select", role="lead", id=codex_id, leadMode="cli")
        self.assertEqual(self.activate.call_count, 1)
        self.assertEqual(self.activate.call_args.args[0], "codex")
        self.assertEqual(self.activate.call_args.args[2], "gpt-test")
        self.call.assert_not_called()

        state_cli = do("state")
        self.assertEqual(state_cli["lead"], codex_id)
        self.assertGreater(state_cli["leadEpoch"], epoch_desktop)
        with L.store() as d:
            new_launch = d.get("leadLaunch")
            self.assertTrue(new_launch)
            self.assertNotEqual(new_launch, old_launch)
            self.assertFalse(d.get("leadRead"))

        with patch.dict(
            os.environ,
            LEGION_LAUNCH=new_launch,
            CODEX_THREAD_ID="codex-cli-thread-2",
        ):
            guide = do("guidance")
            self.assertEqual(guide["leadEpoch"], state_cli["leadEpoch"])

    def test_switch_from_other_cli_lead_to_codex_desktop(self):
        cb_path = self.add_tool("codebuddy")
        codex_path = self.add_tool("codex")
        cb_id = self.add_enabled_member("codebuddy", "workbuddy/deepseek-v4", cb_path)
        codex_id = self.add_enabled_member("codex", "gpt-test", codex_path)

        do("select", role="lead", id=cb_id)
        self.assertEqual(self.activate.call_count, 1)
        with L.store() as d:
            old_launch = d.get("leadLaunch")
        self.assertTrue(old_launch)

        with patch.dict(
            os.environ,
            LEGION_LAUNCH=old_launch,
            CODEBUDDY_SESSION_ID="cb-cli-session-1",
        ):
            do("guidance")
        with L.store() as d:
            self.assertTrue(d.get("leadRead"))
        epoch_before = do("state")["leadEpoch"]

        self.activate.reset_mock()
        self.call.reset_mock()
        do("select", role="lead", id=codex_id, leadMode="desktop")
        self.activate.assert_not_called()
        self.call.assert_not_called()

        state = do("state")
        self.assertEqual(state["lead"], codex_id)
        self.assertGreater(state["leadEpoch"], epoch_before)
        with L.store() as d:
            self.assertFalse(d.get("leadLaunch"))
            self.assertFalse(d.get("leadRead"))
        with patch.dict(
            os.environ,
            LEGION_LAUNCH=old_launch,
            CODEBUDDY_SESSION_ID="cb-cli-session-1",
        ):
            self.assertRaises(ValueError, do, "guidance")

    def test_select_desktop_boundaries_paused_disabled_and_cli_failure(self):
        codex_path = self.add_tool("codex")
        codex_id = self.add_enabled_member("codex", "gpt-test", codex_path)
        disabled_id = do(
            "add", kind="codex", model="gpt-disabled", endpoint=str(codex_path)
        )["id"]
        no_lead_id = self.add_enabled_member("codex", "gpt-worker-only", codex_path)
        do("edit", id=no_lead_id, roles=[])

        do("select", role="lead", id=codex_id, leadMode="desktop")
        self.activate.assert_not_called()
        self.call.assert_not_called()
        epoch_after = do("state")["leadEpoch"]

        # Disabled member or member without lead role cannot be selected in desktop mode.
        self.assertRaises(
            ValueError, do, "select", role="lead", id=disabled_id, leadMode="desktop"
        )
        self.assertRaises(
            ValueError, do, "select", role="lead", id=no_lead_id, leadMode="desktop"
        )
        self.assertEqual(do("state")["lead"], codex_id)
        self.assertEqual(do("state")["leadEpoch"], epoch_after)
        self.activate.assert_not_called()
        self.call.assert_not_called()

        # Paused state rejects desktop lead selection.
        do("pause", paused=True)
        self.assertRaises(
            ValueError, do, "select", role="lead", id=codex_id, leadMode="desktop"
        )
        self.assertEqual(do("state")["leadEpoch"], epoch_after)
        self.activate.assert_not_called()
        self.call.assert_not_called()
        do("pause", paused=False)

        # CLI activation failure preserves existing desktop lead and epoch.
        self.activate.side_effect = OSError("terminal unavailable")
        self.assertRaises(
            ValueError, do, "select", role="lead", id=codex_id, leadMode="cli"
        )
        self.assertEqual(self.activate.call_count, 1)
        self.assertEqual(do("state")["lead"], codex_id)
        self.assertEqual(do("state")["leadEpoch"], epoch_after)
        with L.store() as d:
            self.assertFalse(d.get("leadLaunch"))
        self.call.assert_not_called()


class DesktopLeadSetupFlowTests(DesktopLeadBase):
    """Requirement 2: Mac plan -> quote -> apply_plan with Codex desktop lead + agy work."""

    def test_codex_desktop_lead_with_agy_work_and_empty_review(self):
        self.setup_codex_and_agy()

        # Offline plan reads Codex local cache without calling agy online discover.
        offline = do("plan")
        offline_models = [x["model"] for x in offline["items"]]
        self.assertIn("gpt-test", offline_models)
        self.assertNotIn("gemini-4-neon-xhigh", offline_models)
        self.assertFalse(
            [c for c in self.discover.call_args_list if c.args[0] == "agy"]
        )

        plan = do("plan", online=True)
        self.assertEqual(
            len([c for c in self.discover.call_args_list if c.args[0] == "agy"]), 1
        )
        codex_item = self.find_item(plan, "gpt-test")
        gemini_item = self.find_item(plan, "gemini-4-neon-xhigh")

        quoted = do(
            "quote",
            token=plan["token"],
            pick=[codex_item["id"], gemini_item["id"], ""],
            locked=[True, True, True],
        )
        self.assertEqual(quoted["pick"], [codex_item["id"], gemini_item["id"], ""])
        self.assertEqual(quoted["locked"], [True, True, True])
        self.call.assert_not_called()
        self.activate.assert_not_called()

        do("apply_plan", token=quoted["token"])

        # Only agy is short-probed once; activate is never called.
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.call.call_args.args[0], "agy")
        self.assertEqual(self.call.call_args.args[2], "gemini-4-neon-xhigh")
        self.assertIs(self.call.call_args.kwargs.get("probe"), True)
        self.activate.assert_not_called()

        state = do("state")
        st = do("settings")
        lead_id = state["lead"]
        work_id = state["prefer"]
        self.assertTrue(lead_id)
        self.assertTrue(work_id)
        self.assertEqual(state["review"], "")
        self.assertEqual(st["active"], [lead_id, work_id, ""])

        # Codex lead must never receive a forged lastProbe or CLI leadLaunch.
        with L.store() as d:
            lead_m = L.by(d, "members", lead_id)
            work_m = L.by(d, "members", work_id)
            self.assertEqual(lead_m["model"], "gpt-test")
            self.assertEqual(L.by(d, "sources", lead_m["source"])["kind"], "codex")
            self.assertEqual(work_m["model"], "gemini-4-neon-xhigh")
            self.assertEqual(L.by(d, "sources", work_m["source"])["kind"], "agy")
            self.assertFalse(lead_m.get("lastProbe"))
            self.assertFalse(lead_m.get("verified"))
            self.assertTrue(work_m.get("lastProbe"))
            self.assertFalse(d.get("leadLaunch"))

        # Ordinary work preview works and targets agy without extra calls.
        preview = do("preview", prompt="整理今天的会议要点")
        self.assertTrue(preview["ticket"])
        self.assertEqual(preview["member"], work_id)
        self.assertTrue(preview["configured"])
        self.assertEqual(self.call.call_count, 1)
        self.activate.assert_not_called()

        # Missing reviewer must never auto-dispatch any review/critic/blind task.
        self.assertRaises(ValueError, do, "preview", kind="review", prompt="普通审稿")
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="critic",
            author="human",
            prompt="独立挑刺",
        )
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="blind",
            author="human",
            prompt="双盲独立出稿",
        )
        self.assertEqual(self.call.call_count, 1)
        self.activate.assert_not_called()

        # Pause blocks running old tickets and creating previews; manual resume restores work preview.
        do("pause", paused=True)
        self.assertTrue(do("state")["paused"])
        self.assertTrue(do("settings")["paused"])
        self.assertRaises(ValueError, do, "run", ticket=preview["ticket"])
        self.assertRaises(ValueError, do, "preview", prompt="暂停期间不可预览")

        do("pause", paused=False)
        self.assertFalse(do("state")["paused"])
        self.assertFalse(do("settings")["paused"])
        self.assertEqual(do("settings")["active"], [lead_id, work_id, ""])
        self.assertRaises(ValueError, do, "run", ticket=preview["ticket"])

        resumed = do("preview", prompt="手动恢复后的普通单")
        self.assertTrue(resumed["ticket"])
        self.assertEqual(resumed["member"], work_id)
        self.assertRaises(ValueError, do, "preview", kind="review", prompt="恢复后仍缺评审")
        self.assertEqual(self.call.call_count, 1)
        self.activate.assert_not_called()

    def test_adopted_desktop_lead_work_runs_via_agy_and_blocks_unprobed_codex_override(self):
        self.setup_codex_and_agy()
        self.adopt_codex_desktop_and_agy()

        state = do("state")
        lead_id = state["lead"]
        work_id = state["prefer"]
        self.call.reset_mock()
        self.call.return_value = {"answer": "已整理完成", "served": ""}

        ticket = do("preview", prompt="整理交付清单")
        self.assertEqual(ticket["member"], work_id)
        result = do("run", ticket=ticket["ticket"])
        self.assertEqual(result["status"], "已完成")
        self.assertEqual(result["answer"], "已整理完成")
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.call.call_args.args[0], "agy")
        self.assertEqual(self.call.call_args.args[2], "gemini-4-neon-xhigh")
        self.activate.assert_not_called()

        # Unprobed Codex desktop lead must not be usable as an ad-hoc work/review override under lockedRoles.
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="work",
            member=lead_id,
            prompt="禁止点名未短测主导执行",
        )
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="review",
            member=lead_id,
            prompt="禁止点名未短测主导评审",
        )
        self.assertEqual(self.call.call_count, 1)

    def test_apply_plan_switching_from_cli_lead_to_codex_desktop_clears_old_binding(self):
        _, old_launch = self.adopt_codebuddy_three_roles()
        old_epoch = do("state")["leadEpoch"]

        self.setup_codex_and_agy()
        self.call.reset_mock()
        self.activate.reset_mock()

        self.adopt_codex_desktop_and_agy()

        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.call.call_args.args[0], "agy")
        self.assertEqual(self.call.call_args.args[2], "gemini-4-neon-xhigh")
        self.assertIs(self.call.call_args.kwargs.get("probe"), True)
        self.activate.assert_not_called()

        state = do("state")
        self.assertGreater(state["leadEpoch"], old_epoch)
        self.assertEqual(state["review"], "")
        with L.store() as d:
            lead_m = L.by(d, "members", state["lead"])
            work_m = L.by(d, "members", state["prefer"])
            self.assertEqual(lead_m["model"], "gpt-test")
            self.assertEqual(work_m["model"], "gemini-4-neon-xhigh")
            self.assertFalse(lead_m.get("lastProbe"))
            self.assertTrue(work_m.get("lastProbe"))
            self.assertFalse(d.get("leadLaunch"))
            self.assertFalse(d.get("leadRead"))

        with patch.dict(
            os.environ,
            LEGION_LAUNCH=old_launch,
            CODEBUDDY_SESSION_ID="cb-cli-session-1",
        ):
            self.assertRaises(ValueError, do, "guidance")

    def test_draft_roundtrip_and_agy_probe_failure_preserves_old_division(self):
        self.setup_codex_and_agy()

        # Draft saves [Codex, agy, ""] without calling or activating anything, then adopts cleanly.
        plan = do("plan", online=True)
        codex_id = self.find_item(plan, "gpt-test")["id"]
        gemini_id = self.find_item(plan, "gemini-4-neon-xhigh")["id"]
        quoted = do(
            "quote",
            token=plan["token"],
            pick=[codex_id, gemini_id, ""],
            locked=[True, True, True],
        )
        do("save_plan", token=quoted["token"])
        self.assertTrue(do("settings")["draft"])
        self.call.assert_not_called()
        self.activate.assert_not_called()

        draft = do("plan", mode="draft", online=True)
        self.assertEqual(draft["pick"], [codex_id, gemini_id, ""])
        self.assertEqual(draft["locked"], [True, True, True])
        do("apply_plan", token=draft["token"])
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.call.call_args.args[0], "agy")
        self.activate.assert_not_called()

        # Probe failure on agy preserves previous division and never probes Codex or activates.
        old_active = do("settings")["active"]
        old_state = do("state")
        self.call.reset_mock()
        self.call.side_effect = TimeoutError("agy probe timeout")

        plan2 = do("plan", online=True)
        quoted2 = do(
            "quote",
            token=plan2["token"],
            pick=[
                self.find_item(plan2, "gpt-test")["id"],
                self.find_item(plan2, "gemini-4-neon-xhigh")["id"],
                "",
            ],
            locked=[True, True, True],
        )
        self.assertRaises(ValueError, do, "apply_plan", token=quoted2["token"])
        self.assertEqual(self.call.call_count, 1)
        self.assertEqual(self.call.call_args.args[0], "agy")
        self.activate.assert_not_called()

        self.assertEqual(do("settings")["active"], old_active)
        after = do("state")
        self.assertEqual(after["lead"], old_state["lead"])
        self.assertEqual(after["prefer"], old_state["prefer"])
        self.assertEqual(after["review"], old_state["review"])
        self.assertEqual(after["leadEpoch"], old_state["leadEpoch"])


class DesktopLeadRejectCodexRolesTests(DesktopLeadBase):
    """Requirement 3: Codex cannot be used for one-click work/review; failure keeps old division."""

    def test_codex_rejected_for_one_click_work_and_review_preserves_two_role_team(self):
        self.setup_codex_and_agy()
        self.adopt_codex_desktop_and_agy()

        old_active = do("settings")["active"]
        old_state = do("state")
        old_roles = (old_state["lead"], old_state["prefer"], old_state["review"])
        old_epoch = old_state["leadEpoch"]
        self.call.reset_mock()
        self.activate.reset_mock()

        cases = [
            ("codex-as-work", lambda c, g: [c, c, ""]),
            ("codex-as-work-gemini-lead", lambda c, g: [g, c, ""]),
            ("codex-as-review", lambda c, g: [c, g, c]),
            ("codex-as-review-gemini-lead", lambda c, g: [g, g, c]),
            ("codex-as-work-and-review", lambda c, g: [c, c, c]),
        ]
        for label, build_pick in cases:
            with self.subTest(case=label):
                plan = do("plan", online=True)
                codex_id = self.find_item(plan, "gpt-test")["id"]
                gemini_id = self.find_item(plan, "gemini-4-neon-xhigh")["id"]
                self.assertRaises(
                    ValueError,
                    self.try_adopt,
                    plan,
                    build_pick(codex_id, gemini_id),
                    [True, True, True],
                )
                self.call.assert_not_called()
                self.activate.assert_not_called()
                self.assertEqual(do("settings")["active"], old_active)
                after = do("state")
                self.assertEqual(
                    (after["lead"], after["prefer"], after["review"]), old_roles
                )
                self.assertEqual(after["leadEpoch"], old_epoch)

    def test_codex_rejected_for_work_and_review_preserves_three_role_cli_team_and_binding(
        self,
    ):
        cb_models, old_launch = self.adopt_codebuddy_three_roles()
        self.setup_codex_and_agy()

        old_active = do("settings")["active"]
        old_state = do("state")
        old_roles = (old_state["lead"], old_state["prefer"], old_state["review"])
        old_epoch = old_state["leadEpoch"]
        with L.store() as d:
            old_read = d.get("leadRead")
        self.assertTrue(old_read)
        self.call.reset_mock()
        self.activate.reset_mock()

        cases = [
            ("codex-lead-and-work", lambda c, g, cb: [c, c, cb[2]]),
            ("codex-lead-and-review", lambda c, g, cb: [c, g, c]),
            ("cb-lead-codex-work", lambda c, g, cb: [cb[0], c, cb[2]]),
            ("cb-lead-codex-review", lambda c, g, cb: [cb[0], cb[1], c]),
        ]
        for label, build_pick in cases:
            with self.subTest(case=label):
                plan = do("plan", online=True)
                codex_id = self.find_item(plan, "gpt-test")["id"]
                gemini_id = self.find_item(plan, "gemini-4-neon-xhigh")["id"]
                cb_ids = [self.find_item(plan, m)["id"] for m in cb_models]
                self.assertRaises(
                    ValueError,
                    self.try_adopt,
                    plan,
                    build_pick(codex_id, gemini_id, cb_ids),
                    [True, True, True],
                )
                self.call.assert_not_called()
                self.activate.assert_not_called()
                self.assertEqual(do("settings")["active"], old_active)
                after = do("state")
                self.assertEqual(
                    (after["lead"], after["prefer"], after["review"]), old_roles
                )
                self.assertEqual(after["leadEpoch"], old_epoch)
                with L.store() as d:
                    self.assertEqual(d.get("leadLaunch"), old_launch)
                    self.assertEqual(d.get("leadRead"), old_read)

    def test_codex_only_and_missing_required_roles_cannot_adopt(self):
        # Codex-only machine cannot auto-fill or adopt work/review.
        self.add_tool("codex")
        self.write_codex_cache(["gpt-test"])
        plan = do("plan")
        codex_id = self.find_item(plan, "gpt-test")["id"]
        self.assertEqual(plan["pick"][1], "")
        self.assertEqual(plan["pick"][2], "")
        self.assertRaises(ValueError, do, "apply_plan", token=plan["token"])

        for label, build_pick in (
            ("codex-only-empty-work", lambda c: [c, "", ""]),
            ("codex-only-as-work", lambda c: [c, c, ""]),
            ("codex-only-as-review", lambda c: [c, "", c]),
            ("codex-only-as-work-and-review", lambda c: [c, c, c]),
        ):
            with self.subTest(case=label):
                fresh = do("plan")
                cid = self.find_item(fresh, "gpt-test")["id"]
                self.assertRaises(
                    ValueError,
                    self.try_adopt,
                    fresh,
                    build_pick(cid),
                    [True, True, True],
                )
        self.assertEqual(do("state")["members"], [])
        self.call.assert_not_called()
        self.activate.assert_not_called()

        # Even with agy available, missing lead or missing work cannot adopt and keeps old division.
        self.add_tool("agy")
        self.agy_models = ["gemini-4-neon-xhigh"]
        self.adopt_codex_desktop_and_agy()
        old_active = do("settings")["active"]
        old_epoch = do("state")["leadEpoch"]
        self.call.reset_mock()
        self.activate.reset_mock()

        for label, build_pick in (
            ("missing-lead", lambda c, g: ["", g, ""]),
            ("missing-work", lambda c, g: [c, "", ""]),
            ("missing-work-with-review", lambda c, g: [c, "", g]),
        ):
            with self.subTest(case=label):
                fresh = do("plan", online=True)
                cid = self.find_item(fresh, "gpt-test")["id"]
                gid = self.find_item(fresh, "gemini-4-neon-xhigh")["id"]
                self.assertRaises(
                    ValueError,
                    self.try_adopt,
                    fresh,
                    build_pick(cid, gid),
                    [True, True, True],
                )
                self.call.assert_not_called()
                self.activate.assert_not_called()
                self.assertEqual(do("settings")["active"], old_active)
                self.assertEqual(do("state")["leadEpoch"], old_epoch)


class DesktopPresetTests(DesktopLeadBase):
    def test_new_profile_keeps_other_recommendations_and_requires_consent(self):
        self.setup_codex_and_agy()
        self.add_tool("codebuddy")
        self.write_codebuddy_models(L.setup_flow.PROFILE["models"])
        self.assertTrue(do("plan")["profile"])
        offline = do("plan", mode="desktop")
        self.assertTrue(offline["desktopLead"])
        self.assertFalse(offline["pick"][1])
        self.assertIn("同时查询在线名单", offline["summary"])
        self.assertRaises(ValueError, do, "apply_plan", token=offline["token"])
        plan = do("plan", mode="desktop", online=True)
        self.assertEqual(plan["pick"], [self.find_item(plan, x)["id"]
                         for x in ["gpt-test", "gemini-4-neon-xhigh"]] + [""])
        self.assertIn("1 次短测", plan["summary"])
        self.assertIn("没有独立评审", plan["summary"])
        self.assertFalse(plan["profile"])
        self.call.assert_not_called()
        do("apply_plan", token=plan["token"])
        self.assertEqual(self.call.call_count, 1)
        self.activate.assert_not_called()
        self.assertEqual(do("plan")["pick"], plan["pick"])
        lead, worker, _ = do("settings")["active"]
        do("select", role="lead", id=lead, leadMode="cli")
        self.assertEqual(do("preview", prompt="命令行交接")["member"], worker)
        do("select", role="lead", id=lead)
        self.assertEqual(self.activate.call_count, 1)
        self.assertTrue(do("preview", prompt="桌面交接")["configured"])
        (self.bin / "codex").write_text("changed")
        self.assertRaises(ValueError, do, "preview", prompt="旧入口")
        self.assertEqual(self.call.call_count, 1)

    def test_existing_manual_team_offline_preserves_policy_and_temporary_term(self):
        lead = self.add_enabled_member("codex", "gpt-existing")
        worker = self.add_enabled_member("agy", "gemini-existing")
        do("select", role="lead", id=lead)
        do("select", role="prefer", id=worker, days=3)
        with L.store() as d:
            d["policy"] = "member"
            until = d["until"]
        for mode in ("auto", "manual", "desktop"):
            plan = do("plan", mode=mode)
            self.assertEqual(plan["policy"], "member")
            self.assertEqual(plan["pick"], [self.find_item(plan, x)["id"]
                             for x in ["gpt-existing", "gemini-existing"]] + [""])
        do("apply_plan", token=plan["token"])
        self.assertEqual(do("state")["until"], until)
        self.assertEqual(do("settings")["active"], [lead, worker, ""])
        self.assertEqual(self.call.call_count, 1)
        self.activate.assert_not_called()

    def test_windows_does_not_offer_desktop_mode(self):
        self.setup_codex_and_agy()
        with patch.object(L.clients, "WIN", True), patch.object(L.clients, "executable"):
            plan = do("plan", mode="desktop")
            self.assertFalse(plan["desktopLead"])
            self.assertFalse(self.find_item(plan, "gpt-test")["selectable"])
        self.activate.assert_not_called()
        self.call.assert_not_called()


if __name__ == "__main__":
    unittest.main()
