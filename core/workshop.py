"""Shared, local-only work records. Never infer acceptance from process startup."""

import hashlib
import time
import os

import setup_flow
from setup_flow import check

OPS = {"assess", "retry_preview", "create_project", "accept_project"}
RETURNED = ("已完成", "异构未核实")


def protect_member(d, m, a):
    removing = a["op"] == "remove" or a.get("enabled") is False
    removed_roles = set(m["roles"]) - set(a.get("roles", m["roles"]))
    if not removing and not removed_roles:
        return
    if any(
        j["member"] == m["id"]
        and phase(j) in ("已请求", "已接单", "取消中", "待核查", "待返工")
        for j in d["jobs"]
    ):
        raise ValueError("该成员仍有未结任务，请先核查并收尾")
    for role, mid in zip(setup_flow.ROLES, setup_flow.active(d)):
        if mid == m["id"] and (removing or role in removed_roles):
            raise ValueError("该成员仍在当前分工中，请先调整对应岗位")
    if d.get("draft"):
        source = next(s for s in d["sources"] if s["id"] == m["source"])
        identity = setup_flow.target_id(
            source["kind"], source["endpoint"], source["id"], m["model"]
        )
        for role, key in zip(setup_flow.ROLES, d["draft"]["pick"]):
            if key == identity and (removing or role in removed_roles):
                raise ValueError("该成员在配置草稿中，请先修改或采用草稿")


def phase(job):
    status = job["status"]
    if status == "运行中":
        return "已接单" if job.get("takenAt") else "已请求"
    if status not in RETURNED:
        return status
    if job.get("resolution"):
        return "已验收" if job["resolution"]["decision"] == "approve" else "已终止"
    if job.get("retryJob"):
        return "已返工派出"
    if job.get("decision") == "accept":
        return "已验收"
    if job.get("decision") == "rework":
        return (
            "待主导处理"
            if job.get("retryOf") or job["kind"] in ("blind", "critic")
            else "待返工"
        )
    return "待验收" if job.get("receivedAt") else "历史交回"


def merge_sources(project, jobs):
    return [
        dict(job=p["job"], receipt=jobs[p["job"]].get("receipt", ""))
        for p in project["parts"]
    ]


def merge_key(sources):
    return hashlib.sha256("|".join(s["job"] + ":" + s["receipt"] for s in sources).encode()).hexdigest()


def project_status(project, jobs):
    parts = [
        dict(
            p,
            phase=phase(jobs[p["job"]])
            if p["job"] in jobs
            else "待核查"
            if p["job"]
            else "待派单",
        )
        for p in project["parts"]
    ]
    done = bool(project.get("evidence"))
    ready = not done and all(p["phase"] == "已验收" for p in parts)
    phases = {p["phase"] for p in parts}
    label = "待派单"
    if done:
        label = "已验收"
    elif ready:
        label = "待合并验收"
    elif phases & {"待主导处理", "待返工", "待核查", "已核查"}:
        label = "需处理"
    elif phases & {"已请求", "已接单", "取消中"}:
        label = "进行中"
    elif "待验收" in phases:
        label = "待验收"
    elif "已终止" in phases:
        label = "已终止" if phases == {"已终止"} else "部分终止"
    sources = merge_sources(project, jobs) if ready else []
    return dict(project, parts=parts, ready=ready, phase=label,
                mergeSources=sources, mergeKey=merge_key(sources) if ready else "")


def present(d, payload):
    metadata = d.get("selectionMeta", {})
    current = metadata.get("ids") == setup_flow.active(d)
    if current and metadata.get("profile"):
        sources = {s["id"]: s for s in d["sources"]}
        selected = [m for m in d["members"] if m["id"] in metadata["ids"]]
        current = (
            metadata["profile"] == setup_flow.PROFILE["version"]
            and len(selected) == 3
            and all(
                not m.get("fault")
                and m.get("probeSig")
                == setup_flow.fingerprint(
                    sources[m["source"]]["kind"], sources[m["source"]]["endpoint"]
                )
                for m in selected
            )
        )
    payload.pop("selectionMeta", None)
    payload["basis"] = (
        metadata["basis"]
        if current
        else (
            "当前分工未引用整组评分"
            if d["lead"]
            else "先查看推荐，再决定是否采用。扫描不会发送模型测试。"
        )
    )
    payload["reasons"] = (
        metadata["reasons"]
        if current
        else [
            "手动指定" if lock and mid else "按当前设置" if mid else "尚未选择"
            for lock, mid in zip(d.get("locks", [True] * 3), setup_flow.active(d))
        ]
    )
    payload["policy"] = d.get("policy", "tested")
    payload["leadEpoch"] = d.get("leadEpoch", 0)
    jobs = {j["id"]: j for j in d["jobs"]}
    payload["projects"] = [project_status(p, jobs) for p in d.get("projects", [])]
    payload["jobs"] = [
        dict(
            {k: v for k, v in j.items() if k not in ("input", "leadDraft")},
            phase=phase(j),
        )
        for j in payload["jobs"]
    ]
    for j in payload["jobs"]:
        for key in ("project", "part", "retryOf", "evidence", "reason"):
            j.setdefault(key, "")
        j.setdefault("tier", "normal")
        if j.get("resolution"):
            result = j["resolution"]
            label = "补核通过" if result["decision"] == "approve" else "终止依据"
            j["evidence"] = f"原缺口　{j['evidence']}\n{label}　{result['evidence']}"
        j["prompt"] = jobs[j["id"]].get("input", "")
        j["hasLeadDraft"] = bool(jobs[j["id"]].get("leadDraft"))
        if (
            j["hasLeadDraft"]
            and j["status"] in RETURNED
            and not os.getenv("LEGION_LAUNCH")
            and payload.get("localView")
        ):
            # Keep the sealed draft outside provider requests and the host dispatch API.
            j["leadDraft"] = jobs[j["id"]]["leadDraft"]
        if j.get("lateReply"):
            j["answer"] += "\n另收到迟到回执，需单独核查。\n" + j["lateReply"]["answer"]
    payload.pop("localView", None)
    payload["pendingCount"] = sum(phase(j) == "待验收" for j in jobs.values())
    payload["mergeCount"] = sum(p["ready"] for p in payload["projects"])
    payload["attentionCount"] = sum(
        phase(j) in ("待核查", "待返工", "待主导处理") for j in jobs.values()
    )
    return payload


def text(value, limit, label):
    check(
        isinstance(value, str) and 0 < len(value.strip()) <= limit,
        f"请填写{label}，最多 {limit} 字",
    )
    return value.strip()


def linked_authors(L, d, a):
    links = a.get("fromJobs", [])
    check(isinstance(links, list) and len(links) <= 100, "请核对合稿来源")
    if not links:
        return a.get("author") or "unknown"
    check(a.get("kind") == "critic", "合稿来源只用于挑刺")
    names = [a["author"]] if a.get("author") and a["author"] != "__from_jobs__" else []
    for jid in links:
        job = L.by(d, "jobs", jid)
        check(job["status"] in RETURNED and job.get("answer"), "来源工单尚未交回")
        names.extend([job["model"], job["leadModel"]])
        if job.get("served"):
            names.append(job["served"])
        if job["kind"] in ("blind", "critic") or job.get("author") not in (
            None,
            "",
            "unknown",
        ):
            names.append(job["author"])
    return ",".join(dict.fromkeys(names))


def part_for(L, d, a):
    project = L.by(d, "projects", a.get("project"))
    check(
        not project["evidence"] and a.get("kind", "work") == "work",
        "当前计划不可派此单",
    )
    return L.by(project, "parts", a.get("part"))


def check_attempt(L, d, a):
    if a.get("retryOf"):
        old = L.by(d, "jobs", a["retryOf"])
        check(
            phase(old) == "待返工" and old["member"] == a["member"], "原单不可重复返工"
        )
    if a.get("project") or a.get("part"):
        part = part_for(L, d, a)
        if a.get("retryOf"):
            check(part["job"] == a["retryOf"], "计划已经变化，请重新核对")
        else:
            check(part["prompt"] == a.get("prompt"), "请按原计划内容预览")
            if "replaces" in a:
                check(a["replaces"] == part["job"], "上次工单已变更，请重新预览另派")
            check(
                not part["job"] or phase(L.by(d, "jobs", part["job"])) in ("已核查", "已终止"),
                "本项已有工单，请先核查交回或验收结果",
            )


def register(L, d, t, job):
    check_attempt(L, d, t)
    for key in ("project", "part", "retryOf", "tier", "reason", "leadDraft"):
        job[key] = t.get(key, "")
    job.update(
        input=t["prompt"],
        inputVersion=L.digest(t["prompt"]),
        evidence="",
        requestedAt=job["start"],
        configRev=d["rev"],
        requestedMember=t["member"],
    )
    if job["project"]:
        part = part_for(L, d, t)
        part["job"] = job["id"]
        part["attempts"].append(job["id"])
    if job["retryOf"]:
        L.by(d, "jobs", job["retryOf"])["retryJob"] = job["id"]


def action(L, d, a):
    op = a["op"]
    if op == "create_project":
        parts = a.get("parts")
        check(
            isinstance(parts, list) and 1 <= len(parts) <= 100, "请填写 1 到 100 张子单"
        )
        rows = []
        for part in parts:
            check(isinstance(part, dict), "子单格式不符")
            rows.append(
                dict(
                    id=L.uid(),
                    title=text(part.get("title"), 150, "子单名"),
                    prompt=text(part.get("prompt"), 24000, "交付要求与验法"),
                    job="",
                    attempts=[],
                )
            )
        project = dict(
            id=L.uid(),
            title=text(a.get("title"), 150, "计划名称"),
            parts=rows,
            evidence="",
            createdAt=time.time(),
        )
        d.setdefault("projects", []).insert(0, project)
        return {"id": project["id"]}
    if op == "accept_project":
        project = L.by(d, "projects", a.get("id"))
        check(
            project_status(project, {j["id"]: j for j in d["jobs"]})["ready"],
            "请先逐项验收，再核对合稿。已验收的计划不能重复提交",
        )
        final = text(a.get("deliverable"), 65536, "合稿正文")
        evidence = text(a.get("evidence"), 4000, "合并验收依据")
        check(final != evidence, "请分开填写合稿正文和核对依据")
        jobs = {j["id"]: j for j in d["jobs"]}
        sources = merge_sources(project, jobs)
        check(all(s["receipt"] and L.digest(jobs[s["job"]]["answer"]) == s["receipt"]
                  for s in sources), "子单回复已变化，请重新核对")
        if "mergeKey" in a:
            check(a["mergeKey"] == merge_key(sources), "子单已改变，请重新核对合稿")
        if os.getenv("LEGION_LAUNCH"):
            check(a.get("sources") == sources, "请核对全部子单的当前编号与回复版本")
        project.update(
            deliverable=final, deliverableHash=L.digest(final), acceptedSources=sources,
            evidence=evidence,
            assessedAt=time.time(),
            assessedBy=d["lead"],
        )
        return {"id": project["id"]}
    job = L.by(d, "jobs", a.get("id"))
    if op == "assess":
        if os.getenv("LEGION_LAUNCH") or "receipt" in a:
            check(job.get("receipt") and a.get("receipt") == job["receipt"] == L.digest(job["answer"]),
                  "请先核对当前工单正文和回复版本")
        decision = a.get("decision")
        if decision in ("approve", "stop"):
            check(phase(job) in ("待主导处理", "待返工"), "当前工单无需主导补核")
            check(decision == "stop" or phase(job) == "待主导处理", "请先完成原人返工")
            job["resolution"] = dict(
                decision=decision,
                evidence=text(a.get("evidence"), 4000, "主导处理依据"),
                assessedAt=time.time(),
                assessedBy=d["lead"],
            )
            if decision == "approve":
                job["acceptedAt"] = job["resolution"]["assessedAt"]
            return dict(id=job["id"], phase=phase(job))
        check(
            phase(job) == "待验收" and job.get("answer"),
            "只有已交回且待验收的工单才能验收",
        )
        check(decision in ("accept", "rework"), "请选择验收结论")
        job.update(
            decision=decision,
            evidence=text(a.get("evidence"), 4000, "核对依据或缺口"),
            assessedAt=time.time(),
            assessedBy=d["lead"],
        )
        if decision == "accept":
            job["acceptedAt"] = job["assessedAt"]
        return dict(id=job["id"], phase=phase(job))
    check(phase(job) == "待返工", "只允许退回原执行者一轮，请主导核对后处理")
    prompt = (
        "只补以下缺口，保留已确认内容。\n"
        + job["evidence"]
        + "\n原要求\n"
        + job["input"]
        + "\n上一轮交回\n"
        + job["answer"]
    )
    return L.preview(
        d,
        dict(
            prompt=prompt,
            kind=job["kind"],
            member=job["member"],
            tier=job["tier"],
            author=job["author"],
            project=job["project"],
            part=job["part"],
            retryOf=job["id"],
            leadDraft=job["leadDraft"],
        ),
        retry=True,
    )
