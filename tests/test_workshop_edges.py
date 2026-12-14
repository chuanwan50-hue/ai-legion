"""Boundary cases for the native clients' shared local contract."""

import json
import sqlite3
import time
from unittest import TestCase
from unittest.mock import patch

import test_setup as fixture

L, do = fixture.L, fixture.do


class WorkshopEdges(TestCase):
    setUp = fixture.Setup.setUp

    def configure(self):
        self.models[:] = L.setup_flow.PROFILE["models"]
        plan = do("plan")
        do("apply_plan", token=plan["token"])
        L.clients.call.reset_mock()
        L.clients.call.return_value = {"answer": "独立结果"}
        return do("state")

    def test_changed_profile_and_same_family_conflict(self):
        s = self.configure()
        self.assertIn("297/300", s["basis"])
        with patch.object(L.setup_flow, "fingerprint", return_value="new"):
            self.assertNotIn("297/", do("state")["basis"])
            self.assertRaises(ValueError, do, "preview", prompt="changed")
        L.clients.call.return_value = {"answer": "wrong", "served": "kimi-k3-2"}
        ticket = do("preview", prompt="给定版本")["ticket"]
        self.assertRaises(ValueError, do, "run", ticket=ticket)
        s = do("state")
        self.assertEqual(s["jobs"][0]["phase"], "待核查")
        self.assertFalse(L.by(s, "members", s["prefer"])["verified"])
        self.assertNotIn("297/", s["basis"])

    def test_missing_or_ambiguous_profile(self):
        self.models[:] = ["custom-local:" + m for m in L.setup_flow.PROFILE["models"]]
        plan = do("plan")
        self.assertIn("297/", plan["basis"])
        other = self.root / "other" / "codebuddy"
        other.parent.mkdir()
        other.touch(mode=0o700)
        self.tools.append(dict(kind="codebuddy", path=str(other), name="Other"))
        with patch.object(L.clients, "paths", return_value=[self.root, other.parent]):
            self.assertNotIn("297/", do("plan")["basis"])
            L.clients.discover.side_effect = lambda k, p: (
                self.models[:2] if p == self.path else self.models[2:]
            )
            self.assertNotIn("297/", do("plan")["basis"])

    def test_member_tier_never_changes_review(self):
        self.configure()
        with L.store() as d:
            d["policy"] = "member"
            ids = []
            for family in ["carbon", "hydrogen", "neon"]:
                with patch.object(L.clients, "executable", return_value="/fake/agy"):
                    member = L.add(d, dict(kind="agy", model="gemini-4-" + family))
                member.update(
                    enabled=True,
                    lastProbe=time.time(),
                    probeSig=L.setup_flow.fingerprint("agy", "/fake/agy"),
                )
                ids.append(member["id"])
            d["prefer"] = ids[2]
            review = d["review"]
        for i, tier in enumerate(("heavy", "light", "normal")):
            self.assertEqual(do("preview", prompt="任务", tier=tier)["member"], ids[i])
        self.assertEqual(
            do("preview", prompt="普通审阅", kind="review")["member"], review
        )
        do("select", role="prefer", id=ids[0])
        self.assertEqual(
            do("preview", prompt="点名优先", tier="light")["member"], ids[0]
        )
        L.clients.call.assert_not_called()

    def test_previews_race_and_attempt_history(self):
        self.configure()
        pid = do(
            "create_project",
            title="复核",
            parts=[dict(title="A", prompt="检查A"), dict(title="B", prompt="检查B")],
        )["id"]
        part = do("state")["projects"][0]["parts"][0]
        a, b = [do("preview", project=pid, part=part["id"])["ticket"] for _ in range(2)]
        L.clients.call.assert_not_called()
        do("run", ticket=a)
        self.assertRaises(ValueError, do, "run", ticket=b)
        self.assertEqual(do("state")["pendingCount"], 1)
        do("assess", id=a, decision="rework", evidence="补示例")
        x, y = [do("retry_preview", id=a)["ticket"] for _ in range(2)]
        do("run", ticket=x)
        self.assertRaises(ValueError, do, "run", ticket=y)
        do("assess", id=x, decision="accept", evidence="复核示例")
        self.assertEqual(do("state")["projects"][0]["parts"][0]["attempts"], [a, x])
        self.assertRaises(ValueError, do, "accept_project", id=pid, evidence="提前合并")
        self.assertEqual(L.clients.call.call_count, 2)

    def test_close_or_accept_after_second_rejection(self):
        self.configure()
        pid = do("create_project", title="核读", parts=[dict(title="甲", prompt="核查甲")])["id"]
        part = do("state")["projects"][0]["parts"][0]["id"]
        for decision in ("stop", "approve"):
            if decision == "approve":
                self.assertRaisesRegex(ValueError, "原执行者", do, "preview", project=pid, part=part)
            a = do("preview", project=pid, part=part, member=s["lead"] if decision == "approve" else "")["ticket"]
            do("run", ticket=a)
            self.assertRaises(ValueError, do, "assess", id=a, decision="stop", evidence="越过验收")
            do("assess", id=a, decision="rework", evidence="缺来源")
            b = do("retry_preview", id=a)["ticket"]
            do("run", ticket=b)
            do("assess", id=b, decision="rework", evidence="来源不全")
            for bad in (dict(evidence=" "), dict(evidence="旧窗口", leadEpoch=9999)):
                self.assertRaises(ValueError, do, "assess", id=b, decision=decision, **bad)
            do("assess", id=b, decision=decision, evidence="逐项重核")
            self.assertRaises(ValueError, do, "assess", id=b, decision=decision, evidence="重复")
            s = do("state")
            self.assertEqual((s["attentionCount"], s["pendingCount"], s["mergeCount"]), (0, 0, int(decision == "approve")))
            self.assertIn("来源不全", s["jobs"][0]["evidence"])
            self.assertIn("逐项重核", s["jobs"][0]["evidence"])
            if decision == "stop":
                self.assertEqual(s["jobs"][0]["phase"], "已终止")
                self.assertRaises(ValueError, do, "accept_project", id=pid, evidence="不可合稿")
                backup = do("backup")
                self.assertTrue(backup["id"])
        self.assertEqual(len(s["projects"][0]["parts"][0]["attempts"]), 4)
        do("accept_project", id=pid, deliverable="补核后的最终答卷", evidence="合并确认")
        self.assertEqual(do("state")["mergeCount"], 0)

    def test_full_length_retry_is_lossless_and_new_requests_stay_limited(self):
        self.configure()
        prompt = "甲" * 24000
        self.assertRaises(ValueError, do, "preview", prompt=prompt + "乙")
        L.clients.call.return_value = {"answer": "丙" * 65536}
        a = do("preview", prompt=prompt)["ticket"]
        do("run", ticket=a)
        do("assess", id=a, decision="rework", evidence="丁" * 4000)
        b = do("retry_preview", id=a)["ticket"]
        self.assertEqual(L.clients.call.call_count, 1)
        do("run", ticket=b)
        resent = do("state")["jobs"][0]["prompt"]
        for text in (prompt, "丙" * 65536, "丁" * 4000):
            self.assertIn(text, resent)

    def test_merged_authors_survive_switch(self):
        s = self.configure()
        job = do(
            "preview",
            kind="blind",
            prompt="原始资料",
            leadDraft="只留本机",
            member=s["prefer"],
            author="human",
        )["ticket"]
        do("run", ticket=job)
        self.assertNotIn("只留本机", str(L.clients.call.call_args))
        self.assertNotIn("只留本机", json.dumps(do("state"), ensure_ascii=False))
        self.assertEqual(
            do("state", localView=True)["jobs"][0]["leadDraft"], "只留本机"
        )
        import os

        with patch.dict(os.environ, LEGION_LAUNCH="host"):
            self.assertNotIn(
                "只留本机", json.dumps(do("state", localView=True), ensure_ascii=False)
            )
        do("select", role="lead", id=s["review"])
        for m in [s["prefer"], s["lead"], s["review"]]:
            self.assertRaises(
                ValueError,
                do,
                "preview",
                kind="critic",
                member=m,
                fromJobs=[job],
                prompt="合稿",
            )
        self.assertEqual(L.clients.call.call_count, 1)

    def test_late_result_cannot_resurrect(self):
        self.configure()

        def overdue(*args):
            with L.store() as d:
                d["jobs"][0]["deadline"] = 0
            self.assertEqual(do("state")["jobs"][0]["phase"], "待核查")
            return dict(answer="迟到回复")

        L.clients.call.side_effect = overdue
        t = do("preview", prompt="超时")["ticket"]
        do("run", ticket=t)
        job = do("state")["jobs"][0]
        self.assertEqual(job["phase"], "待核查")
        self.assertEqual(job["lateReply"]["answer"], "迟到回复")
        self.assertRaises(
            ValueError, do, "assess", id=t, decision="accept", evidence="不应验收"
        )

    def test_old_busy_database_must_wait(self):
        self.configure()
        with L.store() as d:
            d["jobs"] = [dict(status="待核查", id="old")]
        with sqlite3.connect(self.root / "legion.sqlite3") as db:
            db.execute("pragma user_version=2")
        self.assertRaises(ValueError, do, "state")
        with sqlite3.connect(self.root / "legion.sqlite3") as db:
            self.assertEqual(db.execute("pragma user_version").fetchone()[0], 2)

    def test_eight_parts_two_failures_only_retry_gaps(self):
        s = self.configure()
        pid = do(
            "create_project",
            title="逐份核读",
            parts=[dict(title=str(i), prompt=f"核读第{i}份") for i in range(8)],
        )["id"]
        parts = do("state")["projects"][0]["parts"]
        successes, failed = [], []
        for i, part in enumerate(parts):
            kwargs = dict(
                project=pid,
                part=part["id"],
                member=s["prefer"] if i != 7 else s["review"],
            )
            t = do("preview", **kwargs)["ticket"]
            if i < 6:
                do("run", ticket=t)
                do("assess", id=t, decision="accept", evidence=f"核完第{i}份")
                successes.append(t)
            else:
                L.clients.call.side_effect = TimeoutError()
                self.assertRaises(ValueError, do, "run", ticket=t)
                failed.append(t)
                self.assertRaises(
                    ValueError,
                    do,
                    "preview",
                    project=pid,
                    part=part["id"],
                    member=s["lead"],
                )
        self.assertEqual(do("state")["attentionCount"], 2)
        self.assertEqual(L.clients.call.call_count, 8)
        L.clients.call.side_effect = None
        for t, part in zip(failed, parts[6:]):
            do("resolve", id=t)
            ticket = do("preview", project=pid, part=part["id"], member=s["lead"])[
                "ticket"
            ]
            do("run", ticket=ticket)
            do("assess", id=ticket, decision="accept", evidence="核实补交")
        project = do("state")["projects"][0]
        self.assertTrue(project["ready"])
        self.assertEqual([p["job"] for p in project["parts"][:6]], successes)
        self.assertEqual(
            [len(p["attempts"]) for p in project["parts"]], [1] * 6 + [2, 2]
        )
        self.assertEqual(L.clients.call.call_count, 10)
        do("accept_project", id=pid, deliverable="八份材料核对结论", evidence="合并后复核八份")
        self.assertFalse(do("state")["projects"][0]["ready"])

    def test_member_in_use_and_local_only_draft(self):
        s = self.configure()
        self.assertRaises(ValueError, do, "edit", id=s["lead"], enabled=False)
        self.assertRaises(ValueError, do, "remove", id=s["prefer"])
        self.assertRaises(
            ValueError,
            do,
            "preview",
            kind="blind",
            prompt="需求及本地主导稿",
            leadDraft="本地主导稿",
            author="human",
        )
        self.assertRaises(
            ValueError, do, "preview", kind="work", prompt="test", writeAccess=True
        )
        L.clients.call.assert_not_called()

    def test_worker_and_stale_lead_cannot_self_approve(self):
        self.configure()
        import os

        t = do("preview", prompt="交接前任务")["ticket"]
        do("run", ticket=t)
        with patch.dict(os.environ, LEGION_WORKER="1"):
            self.assertRaises(
                ValueError, do, "assess", id=t, decision="accept", evidence="自批"
            )
            self.assertRaises(ValueError, do, "preview", prompt="转派")
        old = do("state")
        do("select", role="lead", id=old["review"])
        self.assertRaises(
            ValueError,
            do,
            "assess",
            id=t,
            decision="accept",
            evidence="过期主导",
            leadEpoch=old["leadEpoch"],
        )
        do(
            "assess",
            id=t,
            decision="accept",
            evidence="新主导复验",
            leadEpoch=do("state")["leadEpoch"],
        )
        self.assertEqual(do("state")["pendingCount"], 0)

    def test_author_selector_keeps_sources(self):
        s = self.configure()
        t = do("preview", prompt="初稿")["ticket"]
        do("run", ticket=t)
        a = dict(prompt="合稿", kind="critic", author="__from_jobs__", fromJobs=[t])
        self.assertEqual(do("preview", **a)["member"], s["review"])
        self.assertRaises(ValueError, do, "preview", **a, member=s["prefer"])
        self.assertRaises(
            ValueError,
            do,
            "preview",
            prompt="未关联",
            kind="critic",
            author="__from_jobs__",
        )
