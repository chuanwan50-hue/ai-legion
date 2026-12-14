"""Workshop V8 contract regression tests.

Strictly isolated via temporary LEGION_HOME / HOME and mocked client/provider
boundaries. Never calls external tools, networks, models, or real accounts.
"""

import json
import os
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
import legion as L
import providers

EXACT_WORKBUDDY = [
    "workbuddy/deepseek-v4.1-flash",
    "workbuddy/kimi-k3-1",
    "workbuddy/glm-5.3-flash",
]


def do(op, **kwargs):
    return L.action(dict(v=1, op=op, **kwargs))


def _call_prompt(call_args):
    if len(call_args.args) > 3:
        return call_args.args[3]
    return call_args.kwargs.get("prompt", "")


def _call_model(call_args):
    if len(call_args.args) > 2:
        return call_args.args[2]
    return call_args.kwargs.get("model", "")


def _is_timestamp(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0


class Workshop(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(prefix="workshop_")
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        suffix = ".exe" if os.name == "nt" else ""
        self.path = str(self.root / ("codebuddy" + suffix))
        Path(self.path).touch()
        Path(self.path).chmod(0o700)
        self.tools = [dict(kind="codebuddy", path=self.path, name="CodeBuddy")]
        self.models = list(EXACT_WORKBUDDY)
        self.discovered = {}

        def fake_discover(kind, path):
            if (kind, path) in self.discovered:
                return list(self.discovered[(kind, path)])
            if kind in self.discovered:
                return list(self.discovered[kind])
            return list(self.models) if kind == "codebuddy" else []

        env_overrides = dict(
            LEGION_HOME=t.name,
            HOME=t.name,
            USERPROFILE=t.name,
            LOCALAPPDATA=t.name,
            TMPDIR=t.name,
        )
        for ctx in [
            patch.dict(os.environ, env_overrides),
            patch.object(Path, "home", return_value=self.root),
            patch.object(L.clients, "paths", return_value=[self.root]),
            patch.object(L.clients, "scan", side_effect=lambda: list(self.tools)),
            patch.object(L.clients, "discover", side_effect=fake_discover),
            patch.object(L.clients, "activate"),
            patch.object(L.clients, "confirm", return_value=False),
            patch.object(
                L.clients, "call", return_value={"answer": "LEGION_OK", "served": ""}
            ),
            patch.object(L.quota, "cached", return_value="未知"),
            patch.object(L.quota, "read_agy", return_value=("未知", None)),
            patch.object(providers, "vault_put"),
            patch.object(providers, "vault_get", return_value="synthetic-key"),
            patch.object(providers, "vault_delete"),
            patch.object(providers, "discover", return_value=[]),
            patch.object(
                providers,
                "complete",
                return_value={"answer": "LEGION_OK", "served": ""},
            ),
        ]:
            ctx.start()
            self.addCleanup(ctx.stop)

    # --- helpers ---

    def _picked_models(self, plan):
        by_id = {x["id"]: x for x in plan["items"]}
        return [by_id[i]["model"] if i else "" for i in plan["pick"]]

    def _item_id(self, plan, model):
        for item in plan["items"]:
            if item["model"] == model:
                return item["id"]
        self.fail(f"model {model!r} not found in plan items")

    def _member_id(self, model):
        for member in do("state")["members"]:
            if member["model"] == model:
                return member["id"]
        self.fail(f"member {model!r} not found in state")

    def _job(self, job_id):
        for job in do("state")["jobs"]:
            if job["id"] == job_id:
                return job
        self.fail(f"job {job_id!r} not found in state")

    def _project(self, project_id):
        for project in do("state")["projects"]:
            if project["id"] == project_id:
                return project
        self.fail(f"project {project_id!r} not found in state")

    def _assert_plan_contract(self, plan):
        self.assertIn(plan["policy"], ("tested", "member"))
        self.assertIsInstance(plan["basis"], str)
        self.assertTrue(plan["basis"].strip())
        self.assertIsInstance(plan["reasons"], list)
        self.assertEqual(len(plan["reasons"]), 3)
        self.assertTrue(
            all(isinstance(r, str) and r.strip() for r in plan["reasons"]),
            plan["reasons"],
        )

    def _assert_job_contract_fields(self, job):
        for key in (
            "status",
            "phase",
            "evidence",
            "project",
            "part",
            "retryOf",
            "reason",
            "tier",
        ):
            self.assertIn(key, job)
            self.assertIsInstance(job[key], str)

    def _apply_exact_team(self, extra_probe_models=()):
        """Apply exact 3 WorkBuddy models; optionally probe extra models first so
        they remain enabled and ready under lockedRoles."""
        self.models[:] = list(EXACT_WORKBUDDY) + [
            m for m in extra_probe_models if m not in EXACT_WORKBUDDY
        ]
        L.clients.call.side_effect = None
        L.clients.call.return_value = {"answer": "LEGION_OK", "served": ""}
        for extra in extra_probe_models:
            p = do("plan")
            ids = [
                self._item_id(p, EXACT_WORKBUDDY[0]),
                self._item_id(p, extra),
                self._item_id(p, EXACT_WORKBUDDY[2]),
            ]
            q = do("quote", token=p["token"], pick=ids, locked=[False, False, False])
            do("apply_plan", token=q["token"])
        p = do("plan")
        ids = [self._item_id(p, m) for m in EXACT_WORKBUDDY]
        if p["pick"] != ids:
            p = do("quote", token=p["token"], pick=ids, locked=[False, False, False])
        do("apply_plan", token=p["token"])
        L.clients.call.reset_mock()
        return dict(
            lead=self._member_id(EXACT_WORKBUDDY[0]),
            work=self._member_id(EXACT_WORKBUDDY[1]),
            review=self._member_id(EXACT_WORKBUDDY[2]),
            extras={m: self._member_id(m) for m in extra_probe_models},
        )

    # --- 1. 精确巴迪三岗 ---

    def test_workbuddy_exact_three_roles(self):
        # Include alphabetically earlier eligible models on the same connection so
        # generic alphabetical tie-breaking cannot accidentally match the preset.
        self.models[:] = [
            "workbuddy/claude-4",
            "workbuddy/gemini-4",
            *EXACT_WORKBUDDY,
        ]
        p = do("plan")
        self._assert_plan_contract(p)
        self.assertEqual(p["policy"], "tested")
        self.assertEqual(self._picked_models(p), EXACT_WORKBUDDY)

        do("apply_plan", token=p["token"])
        s = do("state")
        self.assertEqual(s["policy"], "tested")
        self.assertIsInstance(s["basis"], str)
        self.assertTrue(s["basis"].strip())
        self.assertIsInstance(s["reasons"], list)
        self.assertEqual(len(s["reasons"]), 3)
        self.assertTrue(all(isinstance(r, str) and r.strip() for r in s["reasons"]))
        self.assertEqual(s["pendingCount"], 0)
        self.assertEqual(s["attentionCount"], 0)
        self.assertEqual(s["projects"], [])

        active_models = [
            L.by(s, "members", s[role])["model"]
            for role in ("lead", "prefer", "review")
        ]
        self.assertEqual(active_models, EXACT_WORKBUDDY)

    # --- 2. 缺项与前缀 ---

    def test_workbuddy_prefix_matches_and_missing_falls_back(self):
        self.models[:] = ["workbuddy/claude-4", *EXACT_WORKBUDDY]
        exact = do("plan")
        self._assert_plan_contract(exact)
        self.assertEqual(self._picked_models(exact), EXACT_WORKBUDDY)

        # custom-local: prefix + duplicate unprefixed entry must normalize and match.
        self.models[:] = [
            "workbuddy/claude-4",
            "custom-local:" + EXACT_WORKBUDDY[0],
            EXACT_WORKBUDDY[0],
            "custom-local:" + EXACT_WORKBUDDY[1],
            "custom-local:" + EXACT_WORKBUDDY[2],
        ]
        prefixed = do("plan")
        self._assert_plan_contract(prefixed)
        self.assertEqual(self._picked_models(prefixed), EXACT_WORKBUDDY)
        self.assertEqual(prefixed["basis"], exact["basis"])
        self.assertEqual(prefixed["reasons"], exact["reasons"])

        # Missing exact 3rd model (similar name glm-5 instead of glm-5.3-flash)
        # must NOT claim the exact 3-role basis, even when only 3 models exist.
        self.models[:] = [
            EXACT_WORKBUDDY[0],
            EXACT_WORKBUDDY[1],
            "workbuddy/glm-5",
        ]
        missing_only_three = do("plan")
        self._assert_plan_contract(missing_only_three)
        self.assertNotEqual(missing_only_three["basis"], exact["basis"])

        # With an earlier eligible model present, missing 1 exact model falls back
        # to generic recommendation instead of locking onto the incomplete trio.
        self.models[:] = [
            "workbuddy/claude-4",
            EXACT_WORKBUDDY[0],
            EXACT_WORKBUDDY[1],
            "workbuddy/glm-5",
        ]
        missing_with_extra = do("plan")
        self._assert_plan_contract(missing_with_extra)
        self.assertNotEqual(missing_with_extra["basis"], exact["basis"])
        self.assertNotEqual(
            self._picked_models(missing_with_extra),
            [EXACT_WORKBUDDY[0], EXACT_WORKBUDDY[1], "workbuddy/glm-5"],
        )

    def test_workbuddy_closed_model_loses_exact_preset(self):
        self.models[:] = ["workbuddy/claude-4", *EXACT_WORKBUDDY]
        exact = do("plan")
        self.assertEqual(self._picked_models(exact), EXACT_WORKBUDDY)

        cfg = self.root / ".codebuddy/models.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(
            json.dumps(
                dict(
                    models=[
                        dict(id=m, enabled=(m != EXACT_WORKBUDDY[2]))
                        for m in self.models
                    ]
                )
            ),
            encoding="utf-8",
        )
        p = do("plan")
        self._assert_plan_contract(p)
        self.assertNotIn(EXACT_WORKBUDDY[2], self._picked_models(p))
        self.assertNotEqual(p["basis"], exact["basis"])

    def test_workbuddy_cross_connection_loses_exact_preset(self):
        self.models[:] = list(EXACT_WORKBUDDY)
        exact = do("plan")
        self.assertEqual(self._picked_models(exact), EXACT_WORKBUDDY)

        # Put the 3rd exact model on a separate source instead of the same codebuddy connection.
        self.models[:] = EXACT_WORKBUDDY[:2]
        other = do(
            "add",
            kind="ollama",
            endpoint="http://127.0.0.1:11434",
            model=EXACT_WORKBUDDY[2],
        )
        do("edit", id=other["id"], enabled=True)

        cross = do("plan")
        self._assert_plan_contract(cross)
        self.assertNotEqual(cross["basis"], exact["basis"])

    # --- 3. 手调失去整组依据 & policy 偏好保存 ---

    def test_manual_quote_loses_preset_basis_and_preserves_lock(self):
        self.models[:] = ["workbuddy/claude-4", *EXACT_WORKBUDDY]
        p = do("plan")
        self._assert_plan_contract(p)
        self.assertEqual(self._picked_models(p), EXACT_WORKBUDDY)
        exact_basis = p["basis"]

        # Reordering the exact same 3 models into different roles must lose the preset basis.
        swapped = [p["pick"][0], p["pick"][2], p["pick"][1]]
        q_swap = do("quote", token=p["token"], pick=swapped, locked=[False, True, True])
        self._assert_plan_contract(q_swap)
        self.assertNotEqual(q_swap["basis"], exact_basis)
        self.assertRaises(ValueError, do, "apply_plan", token=p["token"])

        # Replacing a role with another model also loses the preset basis and updates that reason.
        alt = self._item_id(p, "workbuddy/claude-4")
        tweaked = p["pick"][:]
        tweaked[1] = alt
        q = do(
            "quote", token=q_swap["token"], pick=tweaked, locked=[False, True, False]
        )
        self._assert_plan_contract(q)
        self.assertEqual(q["pick"][1], alt)
        self.assertNotEqual(q["basis"], exact_basis)
        self.assertNotEqual(q["reasons"][1], p["reasons"][1])
        self.assertRaises(ValueError, do, "apply_plan", token=q_swap["token"])

        do("apply_plan", token=q["token"])
        s = do("state")
        self.assertNotEqual(s["basis"], exact_basis)
        self.assertEqual(L.by(s, "members", s["prefer"])["model"], "workbuddy/claude-4")

        # Re-scanning keeps the manual lock and still does not restore the preset basis.
        rescan = do("plan")
        self._assert_plan_contract(rescan)
        self.assertEqual(self._picked_models(rescan)[1], "workbuddy/claude-4")
        self.assertNotEqual(rescan["basis"], exact_basis)

    def test_policy_roundtrip_and_review_change_preserves_policy(self):
        self.models[:] = ["workbuddy/claude-4", *EXACT_WORKBUDDY]
        self.assertRaises(ValueError, do, "plan", policy="invalid")

        p = do("plan", policy="member")
        self._assert_plan_contract(p)
        self.assertEqual(p["policy"], "member")

        self.assertRaises(
            ValueError,
            do,
            "quote",
            token=p["token"],
            pick=p["pick"],
            locked=p["locked"],
            policy="invalid",
        )
        q_tested = do(
            "quote",
            token=p["token"],
            pick=p["pick"],
            locked=p["locked"],
            policy="tested",
        )
        self.assertEqual(q_tested["policy"], "tested")

        q_member = do(
            "quote",
            token=q_tested["token"],
            pick=q_tested["pick"],
            locked=q_tested["locked"],
            policy="member",
        )
        self.assertEqual(q_member["policy"], "member")
        self.assertEqual(q_member["pick"][0], q_tested["pick"][0])
        self.assertEqual(q_member["pick"][2], q_tested["pick"][2])

        # Draft roundtrip must preserve policy without issuing any model call.
        do("save_plan", token=q_member["token"])
        L.clients.call.assert_not_called()
        draft = do("plan", mode="draft")
        self.assertEqual(draft["policy"], "member")

        do("apply_plan", token=draft["token"])
        self.assertEqual(do("state")["policy"], "member")

        # Changing review selection must not clear the saved execution policy.
        do("select", role="review", id="")
        self.assertEqual(do("state")["policy"], "member")

    # --- 4. 同家及未知多作者排除 & 合稿挑刺 fromJobs & 独立评审不夹带规则 ---

    def test_multi_author_same_family_and_unknown_exclusion(self):
        team = self._apply_exact_team(
            extra_probe_models=(
                "qwen/qwen-3",
                "other/deepseek-r1",
                "custom/mystery-x",
            )
        )
        qwen = team["extras"]["qwen/qwen-3"]
        same_lead = team["extras"]["other/deepseek-r1"]
        mystery = team["extras"]["custom/mystery-x"]

        # Positive control: unknown-family member is ready and allowed for plain work.
        ok_work = do("preview", kind="work", member=mystery, prompt="普通文字整理")
        self.assertEqual(ok_work["member"], mystery)

        # Comma-separated multi-author: exclude lead (deepseek) + authors (kimi, glm) + unknown.
        for author in (
            "kimi,glm",
            "custom-local:workbuddy/kimi-k3-1,workbuddy/glm-5.3-flash",
        ):
            for forbidden in (
                team["lead"],
                same_lead,
                team["work"],
                team["review"],
                mystery,
            ):
                with self.subTest(author=author, forbidden=forbidden):
                    self.assertRaises(
                        ValueError,
                        do,
                        "preview",
                        kind="critic",
                        author=author,
                        member=forbidden,
                        prompt="合稿待审",
                    )
            allowed = do(
                "preview",
                kind="critic",
                author=author,
                member=qwen,
                prompt="合稿待审",
            )
            self.assertEqual(allowed["member"], qwen)

        # Any unknown author in a multi-author list must block independent review even for qwen.
        for bad_author in ("unknown", "kimi,unknown", "kimi,mystery-x"):
            for kind in ("critic", "blind"):
                with self.subTest(kind=kind, author=bad_author):
                    self.assertRaises(
                        ValueError,
                        do,
                        "preview",
                        kind=kind,
                        author=bad_author,
                        member=qwen,
                        prompt="含未知作者材料",
                    )

        # Human author still excludes lead family and unknown-family reviewer.
        for forbidden in (team["lead"], same_lead, mystery):
            self.assertRaises(
                ValueError,
                do,
                "preview",
                kind="critic",
                author="human",
                member=forbidden,
                prompt="人工初稿",
            )
        self.assertEqual(
            do("preview", kind="critic", author="human", prompt="人工初稿")["member"],
            team["review"],
        )

        # When no eligible independent family remains, auto critic must stop rather than self-review.
        do("select", role="review", id="")
        do("edit", id=qwen, enabled=False)
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="critic",
            author="kimi,glm",
            prompt="无独立挑刺方",
        )
        L.clients.call.assert_not_called()

    def test_critic_from_jobs_preserves_authors_and_no_rules_leak(self):
        team = self._apply_exact_team(
            extra_probe_models=("qwen/qwen-3", "custom/mystery-x")
        )
        qwen = team["extras"]["qwen/qwen-3"]
        mystery = team["extras"]["custom/mystery-x"]

        # Inject distinctive custom rules and verify positive control on plain work.
        s0 = do("settings")
        work_sentinel = "WORK_RULE_SENTINEL_914"
        review_sentinel = "REVIEW_RULE_SENTINEL_914"
        do("rule", id="work", text=work_sentinel, rev=s0["rev"])
        do("rule", id="review", text=review_sentinel, rev=do("settings")["rev"])

        L.clients.call.return_value = {"answer": "子稿一内容", "served": "kimi-k3-1"}
        j1 = do(
            "run",
            ticket=do("preview", kind="work", member=team["work"], prompt="写第一部分")[
                "ticket"
            ],
        )
        self.assertIn(work_sentinel, _call_prompt(L.clients.call.call_args))

        L.clients.call.return_value = {
            "answer": "子稿二内容",
            "served": "glm-5.3-flash",
        }
        j2 = do(
            "run",
            ticket=do(
                "preview", kind="work", member=team["review"], prompt="写第二部分"
            )["ticket"],
        )

        # fromJobs=[j1, j2] carries authors kimi + glm; lead is deepseek.
        for forbidden in (team["lead"], team["work"], team["review"]):
            self.assertRaises(
                ValueError,
                do,
                "preview",
                kind="critic",
                fromJobs=[j1["id"], j2["id"]],
                member=forbidden,
                prompt="合稿挑刺",
            )
            # Passing author="human" must not erase authors inherited from fromJobs.
            self.assertRaises(
                ValueError,
                do,
                "preview",
                kind="critic",
                author="human",
                fromJobs=[j1["id"], j2["id"]],
                member=forbidden,
                prompt="合稿挑刺",
            )

        # Unknown job ID in fromJobs must be rejected.
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="critic",
            fromJobs=["missing-job-id"],
            member=qwen,
            prompt="无效来源单",
        )

        # Source job produced by an unknown-family model blocks independent critic.
        L.clients.call.return_value = {"answer": "未知家族产稿", "served": ""}
        j_unknown = do(
            "run",
            ticket=do("preview", kind="work", member=mystery, prompt="未知家族稿")[
                "ticket"
            ],
        )
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="critic",
            fromJobs=[j_unknown["id"]],
            member=qwen,
            prompt="含未知家族来源",
        )

        # Independent 4th family (qwen) is allowed; smart review selects it too.
        do("select", role="review", id="")
        critic_preview = do(
            "preview",
            kind="critic",
            fromJobs=[j1["id"], j2["id"]],
            prompt="合稿最终内容",
        )
        self.assertEqual(critic_preview["member"], qwen)

        L.clients.call.return_value = {"answer": "独立挑刺意见", "served": "qwen-3"}
        do("run", ticket=critic_preview["ticket"])
        sent = _call_prompt(L.clients.call.call_args)
        self.assertIn("合稿最终内容", sent)
        self.assertNotIn(work_sentinel, sent)
        self.assertNotIn(review_sentinel, sent)

        # Removing the only independent reviewer must block fromJobs critic.
        do("edit", id=qwen, enabled=False)
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="critic",
            fromJobs=[j1["id"], j2["id"]],
            prompt="合稿无独立评审",
        )

    # --- 5. 空白验收拒绝 & 无证据不表演接单 ---

    def test_job_lifecycle_no_fake_accept_and_blank_evidence_rejected(self):
        self._apply_exact_team()
        entered = threading.Event()
        release = threading.Event()

        def hold_call(*args, **kwargs):
            entered.set()
            release.wait(3)
            return {"answer": "初版交付文字", "served": "kimi-k3-1"}

        L.clients.call.side_effect = hold_call
        t = do("preview", kind="work", prompt="准备执行单")
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do, "run", ticket=t["ticket"])
            self.assertTrue(entered.wait(3))
            try:
                s_mid = do("state")
                self.assertEqual(s_mid["pendingCount"], 0)
                j_mid = s_mid["jobs"][0]
                self._assert_job_contract_fields(j_mid)
                self.assertEqual(j_mid["status"], "运行中")
                # Without receipt/acceptance evidence, core must not fake "已接单" or completion.
                self.assertEqual(j_mid["phase"], "已请求")
                self.assertNotIn(j_mid["phase"], ("已接单", "待验收", "已验收"))
                self.assertFalse(j_mid.get("receivedAt"))
                self.assertFalse(j_mid.get("acceptedAt"))
                self.assertRaises(
                    ValueError,
                    do,
                    "assess",
                    id=j_mid["id"],
                    decision="accept",
                    evidence="运行中不得验收",
                )
            finally:
                release.set()
            res = fut.result(timeout=3)

        # Reply received -> 待验收 (never auto-accepted).
        s_wait = do("state")
        self.assertEqual(s_wait["pendingCount"], 1)
        j_wait = self._job(res["id"])
        self._assert_job_contract_fields(j_wait)
        self.assertEqual(j_wait["status"], "已完成")
        self.assertEqual(j_wait["phase"], "待验收")
        self.assertEqual(j_wait["evidence"], "")
        self.assertEqual(j_wait["project"], "")
        self.assertEqual(j_wait["part"], "")
        self.assertEqual(j_wait["retryOf"], "")
        self.assertTrue(_is_timestamp(j_wait.get("receivedAt")))
        self.assertFalse(j_wait.get("acceptedAt"))

        # Blank/whitespace/missing evidence and invalid decision must all be rejected.
        for decision in ("accept", "rework"):
            self.assertRaises(ValueError, do, "assess", id=res["id"], decision=decision)
            for blank in ("", "   ", "\t\n  "):
                with self.subTest(decision=decision, evidence=blank):
                    self.assertRaises(
                        ValueError,
                        do,
                        "assess",
                        id=res["id"],
                        decision=decision,
                        evidence=blank,
                    )
        self.assertRaises(
            ValueError,
            do,
            "assess",
            id=res["id"],
            decision="approved",
            evidence="非法结论字段",
        )

        # State remains untouched after rejected assessments.
        self.assertEqual(do("state")["pendingCount"], 1)
        j_still = self._job(res["id"])
        self.assertEqual(j_still["phase"], "待验收")
        self.assertEqual(j_still["evidence"], "")
        self.assertFalse(j_still.get("acceptedAt"))

        # Valid acceptance transitions phase, stamps acceptedAt, and decrements pendingCount.
        do("assess", id=res["id"], decision="accept", evidence="已逐条核对交付文字")
        s_done = do("state")
        self.assertEqual(s_done["pendingCount"], 0)
        self.assertEqual(s_done["attentionCount"], 0)
        j_done = self._job(res["id"])
        self.assertEqual(j_done["phase"], "已验收")
        self.assertEqual(j_done["evidence"], "已逐条核对交付文字")
        self.assertTrue(_is_timestamp(j_done.get("acceptedAt")))

        # Already-accepted job cannot be re-assessed.
        self.assertRaises(
            ValueError,
            do,
            "assess",
            id=res["id"],
            decision="rework",
            evidence="重复验收应拒绝",
        )

    def test_empty_reply_enters_pending_check_not_pending_accept(self):
        self._apply_exact_team()
        L.clients.call.return_value = {"answer": "   ", "served": "kimi-k3-1"}
        t = do("preview", kind="work", prompt="空回执校验")
        self.assertRaises(ValueError, do, "run", ticket=t["ticket"])
        s = do("state")
        self.assertEqual(s["pendingCount"], 0)
        self.assertGreaterEqual(s["attentionCount"], 1)
        j = s["jobs"][0]
        self.assertEqual(j["status"], "待核查")
        self.assertEqual(j["phase"], "待核查")
        self.assertRaises(
            ValueError,
            do,
            "assess",
            id=j["id"],
            decision="accept",
            evidence="空回复不能验收",
        )

    # --- 6. 一次返工原单保留 ---

    def test_single_rework_preserves_original_and_blocks_second_retry(self):
        self._apply_exact_team()
        L.clients.call.return_value = {
            "answer": "初稿缺少数据表",
            "served": "kimi-k3-1",
        }
        orig = do(
            "run",
            ticket=do("preview", kind="work", prompt="整理露营清单")["ticket"],
        )
        orig_job = self._job(orig["id"])

        # Cannot retry before the job is assessed as 待返工.
        self.assertRaises(ValueError, do, "retry_preview", id=orig["id"])

        rework_note = "缺少装备清单和预算核对表"
        do("assess", id=orig["id"], decision="rework", evidence=rework_note)
        s_rework = do("state")
        self.assertEqual(s_rework["pendingCount"], 0)
        self.assertGreaterEqual(s_rework["attentionCount"], 1)
        self.assertEqual(self._job(orig["id"])["phase"], "待返工")
        self.assertEqual(self._job(orig["id"])["evidence"], rework_note)
        self.assertFalse(self._job(orig["id"]).get("acceptedAt"))

        # retry_preview returns ticket+summary and does NOT call the model yet.
        calls_before = L.clients.call.call_count
        rp = do("retry_preview", id=orig["id"])
        self.assertIsInstance(rp["ticket"], str)
        self.assertTrue(rp["ticket"])
        self.assertIsInstance(rp["summary"], str)
        self.assertTrue(rp["summary"].strip())
        self.assertEqual(L.clients.call.call_count, calls_before)

        # Confirming retry runs against the same worker and preserves the original job.
        L.clients.call.return_value = {
            "answer": "返工版已补齐数据表",
            "served": "kimi-k3-1",
        }
        retried = do("run", ticket=rp["ticket"])
        self.assertEqual(L.clients.call.call_count, calls_before + 1)
        self.assertEqual(_call_model(L.clients.call.call_args), orig_job["model"])
        self.assertIn(rework_note, _call_prompt(L.clients.call.call_args))

        self.assertNotEqual(retried["id"], orig["id"])
        s_after = do("state")
        self.assertEqual(s_after["pendingCount"], 1)

        # Original job record and content must remain intact.
        kept_orig = self._job(orig["id"])
        self.assertEqual(kept_orig["answer"], "初稿缺少数据表")
        self.assertEqual(kept_orig["evidence"], rework_note)

        retry_job = self._job(retried["id"])
        self._assert_job_contract_fields(retry_job)
        self.assertEqual(retry_job["retryOf"], orig["id"])
        self.assertEqual(retry_job["member"], orig_job["member"])
        self.assertEqual(retry_job["answer"], "返工版已补齐数据表")
        self.assertEqual(retry_job["phase"], "待验收")

        # Only one retry is allowed: neither the original job nor the retried job
        # may spawn a second retry.
        self.assertRaises(ValueError, do, "retry_preview", id=orig["id"])
        do("assess", id=retried["id"], decision="rework", evidence="复查仍不满足要求")
        self.assertRaises(ValueError, do, "retry_preview", id=retried["id"])
        self.assertEqual(L.clients.call.call_count, calls_before + 1)

    def test_rework_retry_can_be_accepted_keeping_original(self):
        self._apply_exact_team()
        L.clients.call.return_value = {"answer": "第一稿", "served": "kimi-k3-1"}
        orig = do(
            "run", ticket=do("preview", kind="work", prompt="撰写短片文案")["ticket"]
        )
        do("assess", id=orig["id"], decision="rework", evidence="结尾钩子太弱")
        rp = do("retry_preview", id=orig["id"])
        L.clients.call.return_value = {"answer": "第二稿强结尾", "served": "kimi-k3-1"}
        retried = do("run", ticket=rp["ticket"])
        do("assess", id=retried["id"], decision="accept", evidence="结尾已达标")

        self.assertEqual(do("state")["pendingCount"], 0)
        self.assertEqual(self._job(orig["id"])["answer"], "第一稿")
        self.assertEqual(self._job(retried["id"])["phase"], "已验收")
        self.assertEqual(self._job(retried["id"])["retryOf"], orig["id"])

    # --- 7. 双盲主导稿不外发 ---

    def test_blind_lead_draft_and_rules_never_sent_externally(self):
        team = self._apply_exact_team()
        s0 = do("settings")
        work_rule = "BLIND_FORBIDDEN_WORK_RULE_772"
        review_rule = "BLIND_FORBIDDEN_REVIEW_RULE_772"
        do("rule", id="work", text=work_rule, rev=s0["rev"])
        do("rule", id="review", text=review_rule, rev=do("settings")["rev"])

        secret_lead_draft = "LEAD_LOCAL_DRAFT_SECRET_8419_仅本地保留绝不外发"
        original_prompt = "原始需求：为露营短片规划双版本发布方案"

        p = do(
            "preview",
            kind="blind",
            author="human",
            prompt=original_prompt,
            leadDraft=secret_lead_draft,
        )
        L.clients.call.assert_not_called()
        self.assertNotEqual(p["member"], team["lead"])

        L.clients.call.return_value = {
            "answer": "独立盲审方案",
            "served": "glm-5.3-flash",
        }
        res = do("run", ticket=p["ticket"])

        sent_prompt = _call_prompt(L.clients.call.call_args)
        all_call_repr = repr(L.clients.call.call_args)
        self.assertIn(original_prompt, sent_prompt)
        self.assertNotIn(secret_lead_draft, sent_prompt)
        self.assertNotIn("LEAD_LOCAL_DRAFT_SECRET_8419", all_call_repr)
        self.assertNotIn(work_rule, sent_prompt)
        self.assertNotIn(review_rule, sent_prompt)

        j = self._job(res["id"])
        self._assert_job_contract_fields(j)
        self.assertEqual(j["kind"], "blind")
        self.assertEqual(j["status"], "异构未核实")
        self.assertEqual(j["phase"], "待验收")

        # Same-family / unknown author must still be rejected on blind with leadDraft.
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="blind",
            author="glm",
            member=team["review"],
            prompt=original_prompt,
            leadDraft=secret_lead_draft,
        )

    # --- 8. 手动创建两子任务无请求 ---

    def test_create_project_two_parts_makes_no_requests(self):
        self._apply_exact_team()

        # Invalid project definitions must be rejected without side effects.
        self.assertRaises(
            ValueError,
            do,
            "create_project",
            title="   ",
            parts=[
                dict(title="甲", prompt="内容甲"),
                dict(title="乙", prompt="内容乙"),
            ],
        )
        self.assertRaises(ValueError, do, "create_project", title="空计划", parts=[])
        self.assertRaises(
            ValueError,
            do,
            "create_project",
            title="缺正文",
            parts=[
                dict(title="子项一", prompt="  "),
                dict(title="子项二", prompt="正常内容"),
            ],
        )

        created = do(
            "create_project",
            title="露营短片发布稿",
            parts=[
                dict(title="备选标题", prompt="写 3 条露营短片标题"),
                dict(title="开场脚本", prompt="写一段 15 秒露营开场口播"),
            ],
        )
        self.assertIsInstance(created["id"], str)
        self.assertTrue(created["id"])
        L.clients.call.assert_not_called()

        s = do("state")
        self.assertEqual(s["jobs"], [])
        self.assertEqual(s["pendingCount"], 0)
        self.assertEqual(len(s["projects"]), 1)

        proj = s["projects"][0]
        self.assertEqual(proj["id"], created["id"])
        self.assertEqual(proj["title"], "露营短片发布稿")
        self.assertIs(proj["ready"], False)
        self.assertIsInstance(proj["phase"], str)
        self.assertEqual(proj["evidence"], "")
        self.assertEqual(len(proj["parts"]), 2)
        self.assertEqual(len({part["id"] for part in proj["parts"]}), 2)
        for part, expected in zip(
            proj["parts"],
            [
                ("备选标题", "写 3 条露营短片标题"),
                ("开场脚本", "写一段 15 秒露营开场口播"),
            ],
        ):
            self.assertIsInstance(part["id"], str)
            self.assertTrue(part["id"])
            self.assertEqual(part["title"], expected[0])
            self.assertEqual(part["prompt"], expected[1])
            self.assertIsInstance(part["phase"], str)
            self.assertEqual(part["job"], "")

    # --- 9. 未验不得合并 ---

    def test_project_cannot_merge_until_all_parts_accepted(self):
        self._apply_exact_team()
        pid = do(
            "create_project",
            title="未验阻断测试",
            parts=[
                dict(title="子任务一", prompt="产出子任务一"),
                dict(title="子任务二", prompt="产出子任务二"),
            ],
        )["id"]
        part1, part2 = self._project(pid)["parts"]

        # 1) Fresh project: not ready, merge rejected.
        self.assertIs(self._project(pid)["ready"], False)
        self.assertRaises(
            ValueError, do, "accept_project", id=pid, evidence="未开始不得合并"
        )

        # 2) Part 1 executed (待验收), not yet accepted -> still blocked.
        L.clients.call.return_value = {"answer": "子任务一成品", "served": "kimi-k3-1"}
        t1 = do(
            "preview",
            kind="work",
            project=pid,
            part=part1["id"],
            prompt=part1["prompt"],
        )
        j1 = do("run", ticket=t1["ticket"])
        self.assertIs(self._project(pid)["ready"], False)
        self.assertRaises(
            ValueError, do, "accept_project", id=pid, evidence="子项一未验收"
        )

        # 3) Part 1 accepted, part 2 not executed -> still blocked.
        do("assess", id=j1["id"], decision="accept", evidence="子任务一核对通过")
        self.assertIs(self._project(pid)["ready"], False)
        self.assertRaises(
            ValueError, do, "accept_project", id=pid, evidence="子项二未完成"
        )

        # 4) Part 2 executed (待验收) -> still blocked until accepted.
        L.clients.call.return_value = {"answer": "子任务二成品", "served": "kimi-k3-1"}
        t2 = do(
            "preview",
            kind="work",
            project=pid,
            part=part2["id"],
            prompt=part2["prompt"],
        )
        j2 = do("run", ticket=t2["ticket"])
        self.assertIs(self._project(pid)["ready"], False)
        self.assertRaises(
            ValueError, do, "accept_project", id=pid, evidence="子项二未验收"
        )

        # 5) Part 2 marked rework -> part 1 stays accepted, project still blocked.
        do("assess", id=j2["id"], decision="rework", evidence="子任务二需返工")
        proj = self._project(pid)
        self.assertIs(proj["ready"], False)
        self.assertEqual(proj["parts"][0]["phase"], "已验收")
        self.assertEqual(proj["parts"][1]["phase"], "待返工")
        self.assertRaises(
            ValueError, do, "accept_project", id=pid, evidence="存在待返工项"
        )

    def test_project_part_failure_preserves_accepted_sibling(self):
        self._apply_exact_team()
        pid = do(
            "create_project",
            title="失败隔离测试",
            parts=[
                dict(title="先成项", prompt="先完成这项"),
                dict(title="超时项", prompt="这项会超时"),
            ],
        )["id"]
        part1, part2 = self._project(pid)["parts"]

        L.clients.call.return_value = {"answer": "先成项成品", "served": "kimi-k3-1"}
        j1 = do(
            "run",
            ticket=do(
                "preview",
                kind="work",
                project=pid,
                part=part1["id"],
                prompt=part1["prompt"],
            )["ticket"],
        )
        do("assess", id=j1["id"], decision="accept", evidence="先成项已核验")

        t2 = do(
            "preview",
            kind="work",
            project=pid,
            part=part2["id"],
            prompt=part2["prompt"],
        )
        L.clients.call.side_effect = TimeoutError("part2 timeout")
        self.assertRaises(ValueError, do, "run", ticket=t2["ticket"])

        proj = self._project(pid)
        self.assertIs(proj["ready"], False)
        self.assertEqual(proj["parts"][0]["phase"], "已验收")
        self.assertEqual(self._job(j1["id"])["phase"], "已验收")
        self.assertEqual(proj["parts"][1]["phase"], "待核查")
        self.assertRaises(
            ValueError, do, "accept_project", id=pid, evidence="有待核查项"
        )

    # --- 10. 逐项验收与合并 ---

    def test_project_part_by_part_accept_and_merge(self):
        self._apply_exact_team()
        pid = do(
            "create_project",
            title="完整合稿计划",
            parts=[
                dict(title="标题", prompt="写三条露营短片标题"),
                dict(title="开场", prompt="写一段露营短片开场"),
            ],
        )["id"]
        part1, part2 = self._project(pid)["parts"]

        # Invalid project/part IDs on preview must be rejected.
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="work",
            project="no-such-project",
            part=part1["id"],
            prompt=part1["prompt"],
        )
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="work",
            project=pid,
            part="no-such-part",
            prompt=part1["prompt"],
        )

        # Preview and run both parts.
        t1 = do(
            "preview",
            kind="work",
            project=pid,
            part=part1["id"],
            prompt=part1["prompt"],
        )
        t2 = do(
            "preview",
            kind="work",
            project=pid,
            part=part2["id"],
            prompt=part2["prompt"],
        )
        L.clients.call.assert_not_called()

        L.clients.call.return_value = {
            "answer": "标题候选一二三",
            "served": "kimi-k3-1",
        }
        j1 = do("run", ticket=t1["ticket"])
        L.clients.call.return_value = {"answer": "开场黄金三秒", "served": "kimi-k3-1"}
        j2 = do("run", ticket=t2["ticket"])

        self.assertEqual(self._job(j1["id"])["project"], pid)
        self.assertEqual(self._job(j1["id"])["part"], part1["id"])
        self.assertEqual(self._job(j2["id"])["project"], pid)
        self.assertEqual(self._job(j2["id"])["part"], part2["id"])
        self.assertEqual(do("state")["pendingCount"], 2)

        proj_mid = self._project(pid)
        self.assertIs(proj_mid["ready"], False)
        self.assertEqual(proj_mid["parts"][0]["job"], j1["id"])
        self.assertEqual(proj_mid["parts"][0]["phase"], "待验收")
        self.assertEqual(proj_mid["parts"][1]["job"], j2["id"])
        self.assertEqual(proj_mid["parts"][1]["phase"], "待验收")

        # Accept part 1 -> still not ready.
        do("assess", id=j1["id"], decision="accept", evidence="标题有记忆点")
        self.assertEqual(do("state")["pendingCount"], 1)
        self.assertIs(self._project(pid)["ready"], False)

        # Accept part 2 -> now ready.
        do("assess", id=j2["id"], decision="accept", evidence="开场节奏流畅")
        self.assertEqual(do("state")["pendingCount"], 0)
        self.assertIs(self._project(pid)["ready"], True)

        # Blank merge evidence must still be rejected.
        for blank in ("", "   \n "):
            self.assertRaises(ValueError, do, "accept_project", id=pid, deliverable="正文", evidence=blank)
        self.assertRaises(ValueError, do, "accept_project", id=pid)

        merge_note = "已核对标题与开场口径一致并合并最终发布稿"
        self.assertRaises(ValueError, do, "accept_project", id=pid, evidence=merge_note)
        self.assertRaises(ValueError, do, "accept_project", id=pid, evidence=merge_note, deliverable=merge_note)
        do("accept_project", id=pid, evidence=merge_note, deliverable="合并后的最终发布稿")
        proj_done = self._project(pid)
        self.assertEqual(proj_done["phase"], "已验收")
        self.assertEqual(proj_done["evidence"], merge_note)
        self.assertEqual(proj_done["deliverable"], "合并后的最终发布稿")
        self.assertEqual([r["job"] for r in proj_done["acceptedSources"]], [j1["id"], j2["id"]])

    # --- 11. 取消超时待核 ---

    def test_cancel_enters_pending_check_and_resolves(self):
        self._apply_exact_team()
        stopped_seen = []

        def cancel_inflight(*args, **kwargs):
            j = do("state")["jobs"][0]
            do("cancel", id=j["id"])
            cancel_cb = args[4] if len(args) > 4 else kwargs.get("cancel")
            if callable(cancel_cb):
                stopped_seen.append(cancel_cb())
            raise TimeoutError("cancelled")

        L.clients.call.side_effect = cancel_inflight
        t = do("preview", kind="work", prompt="中途取消任务")
        self.assertRaises(ValueError, do, "run", ticket=t["ticket"])
        self.assertEqual(stopped_seen, [True])

        s = do("state")
        self.assertEqual(s["pendingCount"], 0)
        self.assertGreaterEqual(s["attentionCount"], 1)
        j = s["jobs"][0]
        self._assert_job_contract_fields(j)
        self.assertEqual(j["status"], "待核查")
        self.assertEqual(j["phase"], "待核查")

        # Pending-check job cannot be accepted; must be resolved first.
        self.assertRaises(
            ValueError,
            do,
            "assess",
            id=j["id"],
            decision="accept",
            evidence="不可直接验收",
        )
        do("resolve", id=j["id"])
        s_resolved = do("state")
        self.assertEqual(s_resolved["attentionCount"], 0)
        self.assertEqual(self._job(j["id"])["status"], "已核查")
        self.assertNotEqual(self._job(j["id"])["phase"], "待核查")

    def test_timeout_enters_pending_check_without_auto_retry_or_swap(self):
        self._apply_exact_team()
        old_active = do("settings")["active"]
        t = do("preview", kind="work", prompt="会超时的任务")
        L.clients.call.side_effect = TimeoutError("upstream timeout")
        self.assertRaises(ValueError, do, "run", ticket=t["ticket"])
        self.assertEqual(L.clients.call.call_count, 1)

        s = do("state")
        self.assertEqual(s["pendingCount"], 0)
        self.assertGreaterEqual(s["attentionCount"], 1)
        j = s["jobs"][0]
        self.assertEqual(j["status"], "待核查")
        self.assertEqual(j["phase"], "待核查")

        # No silent auto-swap; default preview fails while worker is faulted/pending check.
        self.assertRaises(
            ValueError, do, "preview", kind="work", prompt="超时后默认重发"
        )
        self.assertEqual(do("settings")["active"], old_active)

        do("resolve", id=j["id"])
        self.assertEqual(do("state")["attentionCount"], 0)
        self.assertEqual(self._job(j["id"])["status"], "已核查")

    def test_deadline_expiry_marks_running_job_pending_check(self):
        self._apply_exact_team()
        entered = threading.Event()
        release = threading.Event()
        saw_stop = []

        def slow_call(*args, **kwargs):
            entered.set()
            release.wait(3)
            cancel_cb = args[4] if len(args) > 4 else kwargs.get("cancel")
            if callable(cancel_cb):
                saw_stop.append(cancel_cb())
            raise TimeoutError("deadline expired")

        L.clients.call.side_effect = slow_call
        t = do("preview", kind="work", prompt="超期未回执任务")
        with ThreadPoolExecutor(max_workers=1) as pool:
            fut = pool.submit(do, "run", ticket=t["ticket"])
            self.assertTrue(entered.wait(3))
            try:
                future_now = time.time() + 1000
                with patch("time.time", return_value=future_now):
                    s_expired = do("state")
                    self.assertEqual(s_expired["jobs"][0]["status"], "待核查")
                    self.assertEqual(s_expired["jobs"][0]["phase"], "待核查")
                    self.assertGreaterEqual(s_expired["attentionCount"], 1)
            finally:
                release.set()
            self.assertRaises(ValueError, fut.result, 3)
        self.assertEqual(saw_stop, [True])
        s_final = do("state")
        self.assertEqual(s_final["jobs"][0]["status"], "待核查")
        self.assertEqual(s_final["jobs"][0]["phase"], "待核查")

    # --- 12. 暂停和旧确认 ---

    def test_pause_and_stale_confirmations_rejected(self):
        team = self._apply_exact_team()
        old_active = do("settings")["active"]

        # Create a regular preview ticket, a retry ticket, and a project-part ticket.
        L.clients.call.return_value = {"answer": "需返工稿", "served": "kimi-k3-1"}
        orig = do(
            "run", ticket=do("preview", kind="work", prompt="待返工原单")["ticket"]
        )
        do("assess", id=orig["id"], decision="rework", evidence="补全结论")
        retry_ticket = do("retry_preview", id=orig["id"])["ticket"]

        pid = do(
            "create_project",
            title="暂停测试项目",
            parts=[
                dict(title="子项一", prompt="执行子项一"),
                dict(title="子项二", prompt="执行子项二"),
            ],
        )["id"]
        part_id = self._project(pid)["parts"][0]["id"]
        part_ticket = do(
            "preview", kind="work", project=pid, part=part_id, prompt="执行子项一"
        )["ticket"]
        plain_ticket = do("preview", kind="work", prompt="暂停前旧单")["ticket"]
        pending_plan = do("plan")

        calls_before = L.clients.call.call_count
        do("pause", paused=True)
        self.assertTrue(do("state")["paused"])

        # While paused, all dispatches, new previews, lead switch, and apply_plan are blocked.
        for ticket in (plain_ticket, retry_ticket, part_ticket):
            self.assertRaises(ValueError, do, "run", ticket=ticket)
        self.assertRaises(ValueError, do, "preview", kind="work", prompt="暂停中新单")
        self.assertRaises(ValueError, do, "select", role="lead", id=team["lead"])
        self.assertRaises(ValueError, do, "apply_plan", token=pending_plan["token"])
        self.assertEqual(L.clients.call.call_count, calls_before)

        # After resuming, active roles are preserved, yet ALL old confirmations stay invalid.
        do("pause", paused=False)
        self.assertFalse(do("state")["paused"])
        self.assertEqual(do("settings")["active"], old_active)
        for ticket in (plain_ticket, retry_ticket, part_ticket):
            self.assertRaises(ValueError, do, "run", ticket=ticket)
        self.assertRaises(ValueError, do, "apply_plan", token=pending_plan["token"])

        # Rule edit invalidates both plan token and preview ticket.
        t_before_rule = do("preview", kind="work", prompt="改规则前旧单")
        p_before_rule = do("plan")
        do("rule", id="work", text="新增交付检查要求", rev=do("settings")["rev"])
        self.assertRaises(ValueError, do, "run", ticket=t_before_rule["ticket"])
        self.assertRaises(ValueError, do, "apply_plan", token=p_before_rule["token"])

        # Role selection invalidates an earlier preview ticket.
        t_before_select = do("preview", kind="work", prompt="改分工前旧单")
        do("select", role="review", id="")
        self.assertRaises(ValueError, do, "run", ticket=t_before_select["ticket"])

        # Expired preview ticket and plan token (> 5 min) are rejected.
        t_expire = do("preview", kind="work", prompt="会过期的确认")
        p_expire = do("plan")
        with patch("time.time", return_value=time.time() + 301):
            self.assertRaises(ValueError, do, "run", ticket=t_expire["ticket"])
            self.assertRaises(ValueError, do, "apply_plan", token=p_expire["token"])
        self.assertEqual(L.clients.call.call_count, calls_before)

        # One-shot confirmation cannot be replayed after running once.
        t_once = do("preview", kind="work", prompt="仅执行一次")
        L.clients.call.return_value = {"answer": "一次完成", "served": "kimi-k3-1"}
        do("run", ticket=t_once["ticket"])
        self.assertRaises(ValueError, do, "run", ticket=t_once["ticket"])
        self.assertEqual(L.clients.call.call_count, calls_before + 1)

    # --- 13. 档位与旧版缺字段兼容 ---

    def test_tier_and_legacy_contract_compatibility(self):
        self._apply_exact_team()
        self.assertRaises(
            ValueError, do, "preview", kind="work", tier="extreme", prompt="非法档位"
        )
        for tier in ("light", "normal", "heavy"):
            L.clients.call.return_value = {
                "answer": f"{tier}-ok",
                "served": "kimi-k3-1",
            }
            t = do("preview", kind="work", tier=tier, prompt=f"测试档位-{tier}")
            res = do("run", ticket=t["ticket"])
            j = self._job(res["id"])
            self._assert_job_contract_fields(j)
            self.assertEqual(j["tier"], tier)

        # Old-style blind/critic calls without leadDraft / fromJobs remain supported.
        L.clients.call.return_value = {
            "answer": "旧版双盲回复",
            "served": "glm-5.3-flash",
        }
        t_old_blind = do("preview", kind="blind", author="human", prompt="旧接口双盲")
        self.assertEqual(
            do("run", ticket=t_old_blind["ticket"])["status"], "异构未核实"
        )

        # Legacy 0.1.3 persisted state lacking new V8 keys must load cleanly in state.
        db_path = self.root / "legion.sqlite3"
        with sqlite3.connect(db_path) as db:
            body = json.loads(
                db.execute("SELECT body FROM team WHERE id=1").fetchone()[0]
            )
            for key in ("policy", "basis", "reasons", "projects"):
                body.pop(key, None)
            body["jobs"] = [
                dict(
                    id="legacy-job-013",
                    name="kimi-k3-1",
                    member=body["prefer"],
                    lead=body["lead"],
                    leadModel=EXACT_WORKBUDDY[0],
                    author="unknown",
                    model=EXACT_WORKBUDDY[1],
                    source=body["sources"][0]["id"],
                    sig="legacy-sig",
                    status="已完成",
                    answer="0.1.3历史回执",
                    kind="work",
                    start=1700000000.0,
                    end=1700000005.0,
                    deadline=1700000540.0,
                    served="",
                    output="",
                )
            ]
            db.execute("UPDATE team SET body=? WHERE id=1", (json.dumps(body),))

        s = do("state")
        self.assertIn(s["policy"], ("tested", "member"))
        self.assertIsInstance(s["basis"], str)
        self.assertIsInstance(s["reasons"], list)
        self.assertEqual(len(s["reasons"]), 3)
        self.assertIsInstance(s["pendingCount"], int)
        self.assertIsInstance(s["attentionCount"], int)
        self.assertEqual(s["projects"], [])
        legacy = self._job("legacy-job-013")
        self._assert_job_contract_fields(legacy)
        self.assertTrue(legacy["phase"])


if __name__ == "__main__":
    unittest.main()
