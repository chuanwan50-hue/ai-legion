"""Shared configuration transactions for the two native clients."""

from pathlib import Path
import hashlib
import json
import os
import re
import time

import clients
import quota

ROLES = ("lead", "work", "review")
FIELDS = ("lead", "prefer", "review")
RULES = json.loads(Path(__file__).with_name("rules.json").read_text(encoding="utf8"))
PROFILE = json.loads(
    Path(__file__).with_name("model_profiles.json").read_text(encoding="utf8")
)
PROBE = "只做文字连通测试。仅回复 LEGION_OK，不使用任何工具，不读写文件，不转派。"
OPS = {"settings", "pause", "rule", "plan", "quote", "save_plan", "apply_plan"}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def active(d):
    return [d.get(f, "") for f in FIELDS]


def settings(d):
    ids = active(d)
    names = {s["id"]: s["name"] for s in d["sources"]}
    members = {m["id"]: m["name"] + " · " + names[m["source"]] for m in d["members"]}
    groups = [
        dict(g, text=d.get("rules", {}).get(g["id"], g["default"]))
        for g in RULES["groups"]
    ]
    return dict(
        paused=d.get("paused", False),
        rev=d["rev"],
        active=ids,
        activeNames=[members.get(i, "") for i in ids],
        draft=bool(d.get("draft")),
        groups=groups,
        features=RULES["features"],
        notice=d.get("notice", ""),
    )


def instructions(d, kind):
    # Blind/critic must never inherit a lead's preferences or draft.
    if kind not in ("work", "review"):
        return ""
    keys = (
        ("work", "assign", "retry", "accept", "cost")
        if kind == "work"
        else ("review", "accept")
    )
    return "\n".join(g["text"] for g in settings(d)["groups"] if g["id"] in keys)


def invalidate(d):
    d["rev"] += 1
    d["tickets"].clear()
    d.pop("plan", None)


def platform(kind, model, name):
    prefix, sep, _ = model.removeprefix("custom-local:").partition("/")
    if sep:
        return {
            "workbuddy": "巴迪",
            "qwen": "千问",
            "dashscope": "千问",
            "bailian": "千问",
        }.get(prefix.lower(), prefix)
    if prefix.lower().startswith("qwen"):
        return "千问"
    return name


def fingerprint(kind, path):
    if kind not in clients.TOOLS:
        return ""
    files = [Path(path)]
    if kind == "codebuddy":
        files.append(Path.home() / ".codebuddy/models.json")
    elif kind == "codex":
        files.append(Path.home() / ".codex/config.toml")
    result = []
    for f in files:
        try:
            st = f.stat()
            result.append((st.st_dev, st.st_ino, st.st_mtime_ns, st.st_size))
        except OSError:
            result.append(None)
    return hashlib.sha256(str(result).encode()).hexdigest()


def closed_models():
    try:
        raw = json.loads(
            (Path.home() / ".codebuddy/models.json").read_text(encoding="utf-8-sig")
        )
        rows = raw if isinstance(raw, list) else raw["models"]
        return {
            m["id"].removeprefix("custom-local:")
            for m in rows
            if isinstance(m, dict)
            and isinstance(m.get("id"), str)
            and (m.get("enabled") is False or m.get("disabled") is True)
        }
    except (ValueError, TypeError, OSError, KeyError):
        return set()


def target_id(kind, endpoint, sid, model):
    target = str(Path(endpoint).resolve()) if kind in clients.TOOLS else sid
    canonical = model.removeprefix("custom-local:") if kind == "codebuddy" else model
    return hashlib.sha256(json.dumps([kind, target, canonical]).encode()).hexdigest()


def targets(L, d, online):
    notes = []
    sources = [dict(s) for s in d["sources"]]
    closed = None
    if not online:
        notes.append("只查本机名单和已有成员。在线名单需另行勾选，未读到不代表不存在。")
    for tool in clients.scan():
        k, p = tool["kind"], tool["path"]
        if not p:
            notes.append(tool["name"] + " · 未找到本机程序")
            continue
        if not any(
            s["kind"] == k and Path(s["endpoint"]).resolve() == Path(p).resolve()
            for s in sources
        ):
            sources.append(
                dict(id="", kind=k, endpoint=p, name=tool["name"], secret=False)
            )
    result = {}
    for index, s in enumerate(sources):
        k, p, sid = s["kind"], s["endpoint"], s["id"]
        local = k in clients.TOOLS
        title = s["name"]
        existing = {
            L.target(s, m["model"])[1]: m for m in d["members"] if m["source"] == sid
        }
        models = []
        valid = True
        try:
            if local:
                clients.executable(k, p)
            else:
                L.network().validate(k, p)
        except (ValueError, OSError):
            valid = False
            notes.append(title + " · 原连接无效，请重新连接")
        if k == "codebuddy" and closed is None:
            closed = closed_models()
        if valid:
            try:
                if k in ("codebuddy", "codex"):
                    models = clients.discover(k, p)
                elif online and (not local or k == "agy" and (sid or trusted_agy(p))):
                    models = (
                        clients.discover(k, p)
                        if local
                        else L.network().discover(k, p, L.read_key(s))
                    )
            except Exception:
                notes.append(title + " · 名单读取失败，请检查登录或手动添加")
        clean = list(
            dict.fromkeys(
                L.target(s, m)[1]
                for m in models
                if isinstance(m, str)
                and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_:@./+~-]{0,179}", m)
            )
        )
        if len(clean) > 1500 or len(clean) < len(models):
            notes.append(title + " · 已去重或仅显示部分有效型号")
        if k == "codebuddy" and clean:
            notes.append(
                "巴迪、千问等已配置型号可参与推荐。其他转发线路可手选，实际账号和费用以平台为准。"
            )
        if not clean and not existing:
            notes.append(
                title
                + (
                    " · 勾选联网查询可读取名单"
                    if k == "agy" and not online
                    else " · 未读到名单，可从成员管理手动添加"
                )
            )
        sig = fingerprint(k, p)
        trusted = (
            not local
            or bool(sid)
            or any(
                Path(p).resolve() == (directory / Path(p).name).resolve()
                for directory in clients.paths()
            )
        )
        for model in dict.fromkeys([*existing, *clean[:1500]]):
            old = existing.get(model, {})
            identity = target_id(k, p, sid, model)
            roles = old.get("roles", list(ROLES if local else ROLES[1:]))
            desktop = k == "codex" and not clients.WIN
            if desktop:
                roles = ["lead"] if "lead" in roles else []
            label = "Codex 桌面" if desktop else platform(k, model, title)
            opened = bool(model in clean and k == "codebuddy")
            selectable = valid and quota.remaining(s) != 0 and bool(roles)
            status = "入口已配置，待验证" if opened else "暂未确认"
            if old.get("lastProbe"):
                status = "曾验证 · " + time.strftime(
                    "%m-%d %H:%M", time.localtime(old["lastProbe"])
                )
            if old.get("fault"):
                status = "上次失败，需重新验证"
            if reusable(s, old, sig):
                status = "可调用"
            if quota.remaining(s) == 0:
                status = "额度已耗尽"
            elif not valid:
                status = "入口无效"
            elif not roles:
                status = "无已选角色"
            elif old and not old["enabled"]:
                status = "已停用，手选后才启用"
            if k == "codebuddy" and model in closed:
                selectable = False
                status = "已发现，未开放"
            supported = k in ("codebuddy", "agy", "openai", "ollama", "claude")
            if desktop and selectable and (not old or old["enabled"]):
                status = "仅桌面主导 · 不短测，实际型号未核实" if not old.get("fault") else "上次失败，请先在成员管理核查"
            elif not supported and not desktop:
                status = "仅手动管理 · 无受限短测入口"
            name = old.get("name") or model.rsplit("/", 1)[-1]
            if (
                k == "codebuddy"
                and model in PROFILE["models"]
                and name in (model, model.rsplit("/", 1)[-1])
            ):
                name = PROFILE["names"][PROFILE["models"].index(model)]
            source = f"{title} · 连接 {index + 1}"
            info = p + " · " + ("账号由客户端选择" if local else "使用已有连接")
            if old.get("lastProbe"):
                info += " · 上次短测通过 " + time.strftime(
                    "%m-%d %H:%M", time.localtime(old["lastProbe"])
                )
            # Never treat an arbitrary directory on PATH as a trusted install.
            if not trusted:
                status = "请先在成员管理确认程序位置"
                selectable = False
            recommended = (
                selectable
                and supported
                and (not old or old["enabled"])
                and not old.get("fault")
                and (
                    bool(old)
                    or k == "agy"
                    and model in clean
                    or opened
                    and (label in ("巴迪", "千问") or "/" not in model)
                )
            )
            result[identity] = dict(
                id=identity,
                name=name,
                model=model,
                platform=label,
                source=source,
                detail=info,
                status=status,
                roles=roles,
                selectable=selectable and (supported or desktop and not old.get("fault")),
                kind=k,
                endpoint=p,
                sid=sid,
                mid=old.get("id", ""),
                signature=sig,
                family=L.family(model),
                listed=opened,
                auto=recommended,
            )
    empty_reason = ""
    if not result and sources:
        empty_reason = "no_models"
        if not online and any(s["kind"] == "agy" and (s["id"] or trusted_agy(s["endpoint"])) for s in sources):
            empty_reason = "offline_agy"
        elif all(s["kind"] == "codex" for s in sources):
            empty_reason = "manual_codex"
    return result, notes, empty_reason


def trusted_agy(path):
    return any(
        Path(path).resolve()
        == (d / ("agy.exe" if os.name == "nt" else "agy")).resolve()
        for d in clients.paths()
    )


def reusable(s, m, sig):
    # A broker-controlled account cannot be pinned across separate requests.
    return bool(
        s["kind"] == "ollama"
        and m.get("lastProbe")
        and not m.get("fault")
        and 0 <= time.time() - m["lastProbe"] < 1800
        and m.get("probeSig") == sig
        and m.get("session") == os.getppid()
    )


def matches_buddy(model, served):
    requested = model.removeprefix("custom-local:")
    return served.removeprefix("custom-local:") in (requested, requested.split("/")[-1])


def profile_group(items):
    # No inference from names, family, model order or historical membership alone.
    groups = {}
    for x in items.values():
        if (
            x["kind"] != PROFILE["kind"]
            or not x.get("listed")
            or not x["auto"]
            or x["model"] not in PROFILE["models"]
        ):
            continue
        index = PROFILE["models"].index(x["model"])
        if ROLES[index] in x["roles"]:
            key = (x["sid"], x["endpoint"], x["signature"])
            groups.setdefault(key, [""] * 3)[index] = x["id"]
    complete = [ids for ids in groups.values() if all(ids)]
    return complete[0] if len(complete) == 1 else []


def policy_for(d, a):
    value = a.get("policy", d.get("policy", "tested"))
    check(value in ("tested", "member"), "请选择可用的执行偏好")
    return value


def rationale(plan):
    ids, items = plan["pick"], plan["items"]
    tested = ids == profile_group(items) and not any(plan["locked"])
    if tested:
        basis = PROFILE["scope"] + f"合计 {sum(PROFILE['scores'])}/300。"
    elif any(plan["locked"]):
        basis = "已选桌面组合，请核对型号和分工。" if plan.get("desktopPreset") else "手动分工已保留。当前选择不引用整组评分。"
    else:
        basis = "按可用成员和岗位资格推荐，当前组合不引用整组评分。"
    reasons = []
    for i, key in enumerate(ids):
        row = items.get(key)
        reason = "暂不设评审，不能自动独立复核" if i == 2 and plan["desktopLead"] else "请补选合格成员"
        if row:
            reason = (
                "手动指定"
                if plan["locked"][i]
                else f"开发样本 · {PROFILE['roles'][i]} {PROFILE['scores'][i]} 分"
                if tested
                else "按可用成员和岗位资格推荐"
            )
            if i == 1 and plan["policy"] == "member" and not plan["locked"][i]:
                if row["kind"] == "agy":
                    reason = (
                        "主力连接优先，按已验证的执行档位选择。账号和费用以客户端为准"
                    )
                else:
                    reason += " · 未匹配可确认的主力连接"
            if i == 0 and plan["desktopLead"]:
                reason = "Codex 桌面主导 · 不新开终端，型号以原聊天为准"
            reason += " · " + row["source"]
        reasons.append(reason)
    return dict(
        basis=basis,
        reasons=reasons,
        policy=plan["policy"],
        profile=PROFILE["version"] if tested else "",
    )


def recommend(d, items, a):
    by_member = {x["mid"]: x for x in items.values() if x["mid"]}
    if a.get("mode") == "draft" and d.get("draft"):
        draft = d["draft"]
        return [
            key if key in items and items[key]["selectable"] and role in items[key]["roles"] else ""
            for key, role in zip(draft["pick"], ROLES)
        ], draft["locked"]
    locks = [False] * 3
    selected = [""] * 3
    for i, mid in enumerate(active(d)):
        if not mid or a.get("reset"):
            continue
        locked = d.get("locks", [True] * 3)[i]
        row = by_member.get(mid)
        if locked and not row:
            locks[i] = True
            continue
        if row and locked and ROLES[i] not in row["roles"]:
            locks[i] = True
            continue
        if row and (locked or a.get("mode") == "manual") and ROLES[i] in row["roles"]:
            selected[i] = row["id"]
            locks[i] = locked
    # A dedicated preview never changes the saved team until adoption.
    if a.get("mode") == "desktop" and not clients.WIN:
        for i, kind in enumerate(("codex", "agy")):
            rows = [x for x in items.values() if x["kind"] == kind and x["selectable"]
                    and ROLES[i] in x["roles"] and not x["status"].startswith("已停用")
                    and (i == 0 or x["family"] == "gemini" and x["auto"])]
            current = by_member.get(active(d)[i])
            if current in rows:
                selected[i] = current["id"]
            elif len({x["endpoint"] for x in rows}) == 1:
                # Preserve local list order within a single connection.
                selected[i] = min(rows, key=lambda x: (not x["mid"], i == 1 and "gemini-4-neon" not in x["model"]))["id"]
            else:
                selected[i] = ""
            locks[i] = bool(selected[i])
        if not selected[0]:
            selected[2] = ""
        return selected, locks
    group = profile_group(items)
    if group and not any(selected) and not any(locks):
        selected = group.copy()
    for i in (0, 2, 1):
        if i == 2 and not selected[i] and items.get(selected[0], {}).get("kind") == "codex":
            continue
        if selected[i] or locks[i]:
            continue
        candidates = [x for x in items.values() if x["auto"] and ROLES[i] in x["roles"]]
        if not candidates:
            continue

        def score(x):
            families = {items[v]["family"] for v in selected if v}
            other = x["family"] not in families and x["family"] != "unknown"
            self_review = (
                i == 1 and selected[2] and x["family"] == items[selected[2]]["family"]
            )
            return (
                bool(self_review),
                not other,
                x["id"] in selected,
                x["status"] != "可调用",
                not x["mid"],
                x["family"] == "unknown",
                x["source"],
                x["model"],
            )

        selected[i] = min(candidates, key=score)["id"]
    if policy_for(d, a) == "member" and not locks[1] and a.get("mode") != "manual":
        members = [
            x
            for x in items.values()
            if x["auto"]
            and x["kind"] == "agy"
            and "work" in x["roles"]
            and x["family"] == "gemini"
        ]
        # Do not pick an arbitrary account when several connectors exist.
        if members and len({x["endpoint"] for x in members}) == 1:
            selected[1] = min(
                members, key=lambda x: ("gemini-4-neon" not in x["model"], x["model"])
            )["id"]
    return selected, locks


def describe(d, plan):
    items, ids = plan["items"], plan["pick"]
    selected = [items[i] for i in dict.fromkeys(ids) if i in items]
    names = "、".join(
        dict.fromkeys(
            x["platform"] + "（" + x["source"] + "）"
            if not x["source"].startswith(x["platform"] + " ·")
            else x["source"]
            for x in selected
        )
    )
    plan["desktopLead"] = desktop = bool(not clients.WIN and ids[0] and items[ids[0]]["kind"] == "codex")
    plan["agyLead"] = bool(ids[0] and items[ids[0]]["kind"] == "agy")
    changed = plan["agyLead"] and plan["routineOps"] != d.get("routineOps", False)
    plan["launch"] = bool(
        ids[0] and not desktop and (items[ids[0]]["mid"] != d["lead"] or not d.get("leadLaunch") or changed)
    )
    plan["tests"] = [x["id"] for x in selected if x["status"] != "可调用" and x["kind"] != "codex"]
    if plan.get("desktopPreset") and not ids[0]:
        summary = "请选择可用的 Codex 桌面主导。若没有型号，请先登录 Codex，或在成员管理添加本机型号后再试。"
    elif desktop and not ids[1]:
        summary = "已选 Codex 桌面主导。请补选执行成员。首次使用 Gemini，请登录反重力，勾选「同时查询在线名单」后再选桌面组合，也可在成员管理手动添加。"
    elif not all(ids[:2] if desktop else ids):
        if not items and plan.get("emptyReason") == "offline_agy":
            summary = "发现反重力，尚未读取型号。登录后勾选「同时查询在线名单」再重新扫描，也可在成员管理手动添加。"
        elif not items and plan.get("emptyReason") == "manual_codex":
            summary = "已发现 Codex，但未读到本机型号。请先登录 Codex，再到成员管理手动添加型号并启用。"
        elif not items and plan.get("emptyReason") == "no_models":
            summary = "未读到可用型号。请在原工具确认登录，检查补充说明中的来源后重新扫描，也可在成员管理手动添加。"
        elif not items:
            summary = "未找到可用工具。安装并登录本机工具后重新扫描，或在成员管理手动添加已有工具。"
        elif all(x["kind"] == "codex" for x in items.values()):
            summary = "已发现 Codex。可在成员管理手动添加执行成员，再选择主导。"
        elif not any(x["selectable"] for x in items.values()):
            summary = "当前名单没有可选型号。请在下方查看型号状态，恢复可用连接后重新扫描。"
        else:
            summary = "请为缺少或已失效的岗位重新选择模型，或从成员管理添加工具。"
    elif not all(x["selectable"] for x in selected):
        summary = "原选择当前无法验证，请调整配置或改用成员管理。"
    else:
        warning = ""
        fam = [items[i]["family"] for i in ids if i]
        if not ids[2]:
            warning = "暂不设评审，仅配置主导和执行。没有独立评审，不能自动复核。\n"
        elif fam[2] == "unknown" or fam[2] in fam[:2] or "unknown" in fam[:2]:
            warning = (
                "一个模型兼任三职。" if len(selected) == 1 else ""
            ) + "可用，但不推荐。普通自查缺少独立复核，容易漏掉同一种错误。\n"
        launch = (
            "另启动 1 次主导会话，原聊天保留。" if plan["launch"] else "沿用当前主导。"
        )
        if desktop:
            launch = "Codex 桌面主导不短测、不开终端，不切换原聊天型号。请另行接入项目并核对校验码，授权这条聊天。"
        summary = f"{warning}{names}。河狸工坊最多发起 {len(plan['tests'])} 次短测试。{launch}使用现有账号，可能消耗额度或产生费用，客户端内部用量另计。"
        if any(x["kind"] in clients.TOOLS for x in selected):
            summary += " 账号由客户端选择，换号后请重扫。"
        if any(x["status"].startswith("已停用") for x in selected):
            summary += " 确认采用将重新启用所选停用成员。"
        if d.get("paused"):
            summary += "当前已停用，请先恢复使用。"
        if not clients.WIN:
            summary += " 采用后，已配置的日常文字单和同渠道返工直接执行。新增按量费用、换人或超范围仍逐单确认。"
        if plan["agyLead"]:
            summary += (" 新主导会话将允许工坊日常管理。"
                        if plan["routineOps"] else " 日常命令按反重力原有权限确认。")
    plan.update(rationale(plan))
    plan["summary"] = summary
    return {
        **{
            k: plan[k]
            for k in (
                "token",
                "pick",
                "locked",
                "notes",
                "summary",
                "basis",
                "reasons",
                "policy",
                "desktopLead",
                "agyLead",
                "routineOps",
                "profile",
            )
        },
        "items": [
            {
                k: x[k]
                for k in (
                    "id",
                    "name",
                    "model",
                    "platform",
                    "source",
                    "detail",
                    "status",
                    "roles",
                    "selectable",
                )
            }
            for x in sorted(
                items.values(), key=lambda r: (r["platform"], r["model"], r["source"])
            )
        ],
    }


def valid_choice(plan):
    for i, key in enumerate(plan["pick"]):
        if i == 2 and not key and plan["desktopLead"]:
            continue
        row = plan["items"].get(key)
        check(
            row and row["selectable"] and ROLES[i] in row["roles"],
            "请为每个角色选择可验证且符合资格的模型",
        )


def source_for(L, d, row):
    if row["sid"]:
        s = L.by(d, "sources", row["sid"])
        check(
            s["kind"] == row["kind"] and s["endpoint"] == row["endpoint"],
            "连接已改变，重新预览",
        )
        check(quota.remaining(s) != 0, "额度已耗尽")
        check(
            sum(1 for j in d["jobs"] if j["source"] == s["id"] and L.busy(j))
            < s["limit"],
            "连接忙，请稍后再试",
        )
        return s
    return dict(kind=row["kind"], endpoint=row["endpoint"], secret=False)


def check_binding(d, row):
    k, p = row["kind"], row["endpoint"]
    if k in clients.TOOLS:
        clients.model_option(k, p, row["model"])
        if k == "codebuddy":
            check(row["model"] not in closed_models(), "该模型未开放，请重新预览")
        check(fingerprint(k, p) == row["signature"], "工具或配置已变化，请重新预览")


def ensure_current(d, plan):
    check(not d.get("paused"), "已停用，未继续派发")
    check(
        d["rev"] == plan["rev"] and d.get("batch", {}).get("token") == plan["token"],
        "配置已改变，本次采用已取消",
    )


def apply(L, plan):
    chosen = [plan["items"][i] for i in plan["pick"] if i]
    unique = {r["id"]: r for r in chosen}
    lead = chosen[0]
    launch = L.uid() if plan["launch"] else None
    uncertain = False
    try:
        with L.store() as d:
            ensure_current(d, plan)
            for row in unique.values():
                check_binding(d, row)
                source_for(L, d, row)
        for key in plan["tests"]:
            row = unique[key]
            with L.store() as d:
                ensure_current(d, plan)
                check_binding(d, row)
                source = source_for(L, d, row)
                d["batch"].update(
                    stage="验证中", target=key, sid=row["sid"], name=row["name"]
                )
            k, p, m = row["kind"], row["endpoint"], row["model"]
            uncertain = True
            if k in clients.TOOLS:
                result = clients.call(k, p, m, PROBE, timeout=82, probe=True)
            else:
                result = L.network().complete(
                    k, p, L.read_key(source), m, PROBE, probe=True
                )
            answer = result.get("answer", "").strip()
            check(answer == "LEGION_OK", "没有收到指定的验证回执")
            served = result.get("served", "")
            if served and row["family"] != "unknown":
                check(L.family(served) == row["family"], "回执型号与请求不符")
                if row["kind"] == "codebuddy" and m in PROFILE["models"]:
                    check(matches_buddy(m, served), "巴迪回执与请求的精确型号不符")
            uncertain = False
            with L.store() as d:
                ensure_current(d, plan)
                d["batch"]["passed"].append(key)
                row["probeServed"] = served
                d["batch"].update(stage="检查中", sid="")
        if launch:
            with L.store() as d:
                ensure_current(d, plan)
                check_binding(d, lead)
                d["batch"]["stage"] = "启动中"
            try:
                clients.activate(lead["kind"], lead["endpoint"], lead["model"], launch, L.home(),
                                 plan["agyLead"] and plan["routineOps"])
            except Exception:
                raise ValueError(
                    "新主导未能启动，原设置保留。若出现新窗口，请关闭该未生效窗口。"
                ) from None
        with L.store() as d:
            ensure_current(d, plan)
            ids = {}
            for key, row in unique.items():
                check_binding(d, row)
                source_for(L, d, row)
                if row["mid"]:
                    m = L.by(d, "members", row["mid"])
                else:
                    m = L.add(
                        d,
                        dict(
                            kind=row["kind"],
                            endpoint=row["endpoint"],
                            model=row["model"],
                            source=row["sid"],
                            name=row["name"],
                        ),
                    )
                m["enabled"] = True
                m.pop("fault", None)
                if key in plan["tests"]:
                    m.update(
                        lastProbe=time.time(),
                        probeSig=row["signature"],
                        probeServed=row.get("probeServed", ""),
                        session=os.getppid(),
                    )
                ids[key] = m["id"]
            if plan["desktopLead"] or launch:
                L.bind_lead(d, launch, lead["signature"] if plan["desktopLead"] else "")
            if plan["agyLead"]:
                d["routineOps"] = plan["routineOps"]
            lead_id, work_id, review_id = [ids[k] if k else "" for k in plan["pick"]]
            if work_id != d["prefer"]:
                d.update(previous="", until=0, days=0)
            d.update(
                lead=lead_id,
                prefer=work_id,
                review=review_id,
                selectionMeta=dict(
                    **rationale(plan),
                    ids=[lead_id, work_id, review_id],
                    locked=plan["locked"],
                    adoptedAt=time.time(),
                ),
                policy=plan["policy"],
                lockedRoles=True,
                smartRoles={},
                locks=plan["locked"],
                notice="",
            )
            d.pop("draft", None)
            d.pop("batch", None)
            invalidate(d)
        message = f"分工已启用。通过 {len(plan['tests'])} 次短测，实际服务型号以客户端为准。"
        if plan["desktopLead"]:
            message += "Codex 桌面主导未短测。请在聊天接入处查码并单独授权。"
        return {"message": message}
    except Exception as e:
        reason = str(e)[:180] if type(e) == ValueError else "连接中断或验证超时"
        with L.store() as d:
            b = d.get("batch", {})
            if b.get("token") == plan["token"]:
                if uncertain:
                    d["unresolved"] = dict(
                        id=L.uid(), name=b.get("name", ""), source=b.get("sid", "")
                    )
                reason = f"{reason}。已通过 {len(b['passed'])} 项，原分工保留。"
                if uncertain:
                    reason += "待核查，请检查客户端记录后在任务区结单。"
                if b.get("stage") == "启动中" and "窗口" not in reason:
                    reason += "新打开的窗口未生效。"
                if b["passed"]:
                    reason += (
                        " 已通过短测的目标为"
                        + "、".join(unique[k]["name"] for k in b["passed"])
                        + "。"
                    )
                d["notice"] = reason
                d.pop("batch", None)
        raise ValueError(reason) from None


def recover(L, d):
    batch = d.get("batch")
    if batch and batch["until"] <= time.time():
        if batch["stage"] in ("验证中", "启动中"):
            d["unresolved"] = dict(
                id=L.uid(), name=batch.get("name", "主导"), source=batch.get("sid", "")
            )
        d["notice"] = "上次验证中断，原配置保留。请核查已发请求，不会自动重试。"
        d.pop("batch", None)
    if d.get("unresolved"):
        item = d.pop("unresolved")
        d["jobs"].insert(
            0,
            dict(
                id=item["id"],
                name=item["name"] + " · 配置验证",
                member="",
                lead="",
                leadModel="",
                author="",
                model=item["name"],
                source=item["source"],
                sig=item["id"],
                status="待核查",
                answer=d["notice"],
                kind="work",
                start=time.time(),
                end=time.time(),
                deadline=time.time(),
                served="",
                output="",
                probe=True,
            ),
        )
    if d.get("plan", {}).get("until", 0) < time.time():
        d.pop("plan", None)


def action(L, a):
    op = a["op"]
    if op == "plan":
        with L.store() as d:
            check(not d.get("batch"), "正在验证，请等待结果")
            stamp = L.uid()
            d.pop("plan", None)
            d["scan"] = stamp
            rev = d["rev"]
        items, notes, empty_reason = targets(L, d, a.get("online") is True)
        picks, locks = recommend(d, items, a)
        with L.store() as d:
            check(
                d.get("scan") == stamp and d["rev"] == rev and not d.get("batch"),
                "设置或扫描已更新，请重试",
            )
            d["plan"] = dict(
                token=L.uid(),
                until=time.time() + 300,
                rev=rev,
                items=items,
                routineOps=(d.get("draft", {}) if a.get("mode") == "draft" else {}).get(
                    "routineOps", d.get("routineOps", True)
                ),
                policy=policy_for(
                    d.get("draft", {}) if a.get("mode") == "draft" else d, a
                ),
                pick=picks,
                locked=locks,
                notes=notes,
                emptyReason=empty_reason,
                desktopPreset=a.get("mode") == "desktop" and not clients.WIN,
            )
            return describe(d, d["plan"])
    with L.store() as d:
        if op == "settings":
            return settings(d)
        if op == "pause":
            value = a.get("paused")
            check(type(value) == bool, "启停设置错误")
            if not value and d.get("lockedRoles"):
                # Keep recovery reachable even if a paused member has been removed.
                required = active(d)
                if d.get("codexLeadSig") and not d["review"]:
                    required = required[:2]
                if not all(required):
                    d["notice"] = "分工已不完整，请重新配置后派单。"
                    d["paused"] = False
                    invalidate(d)
                    return {}
                for i, mid in enumerate(required):
                    check(
                        mid and any(m["id"] == mid for m in L.visible(d, ROLES[i])),
                        "原角色已失效，请先在成员管理修复",
                    )
                    member = L.by(d, "members", mid)
                    s = L.by(d, "sources", member["source"])
                    if i == 0 and d.get("codexLeadSig"):
                        if not L.codex_lead_ready(d, member):
                            d["notice"] = "Codex 主导入口已变化，请重新选择主导。"
                        continue
                    if (
                        quota.remaining(s) == 0
                        or member.get("fault")
                        or member.get("probeSig")
                        != fingerprint(s["kind"], s["endpoint"])
                    ):
                        d["notice"] = "原模型需要重新验证，失效目标将暂停接单。"
            d["paused"] = value
            invalidate(d)
            return {}
        if op == "rule":
            check(not d.get("batch"), "验证中，请稍后再保存规则")
            check(a.get("rev") == d["rev"], "规则或设置已更改，请刷新")
            key = a.get("id")
            if key == "*" and a.get("reset") is True:
                d["rules"] = {}
            else:
                check(key in {g["id"] for g in RULES["groups"]}, "规则分组无效")
                text = a.get("text")
                check(
                    isinstance(text, str)
                    and 0 < len(text.strip()) <= 3000
                    and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", text),
                    "规则不能为空或超过 3000 字",
                )
                d.setdefault("rules", {})[key] = text.strip()
            invalidate(d)
            return {}
        plan = d.get("plan")
        check(
            plan and "desktopLead" in plan and plan["token"] == a.get("token") and plan["rev"] == d["rev"],
            "配置已过期或已使用，请重新预览",
        )
        if op == "quote":
            ids, locks = a.get("pick"), a.get("locked")
            check(
                isinstance(ids, list)
                and len(ids) == 3
                and all(
                    isinstance(x, str) and (not x or x in plan["items"]) for x in ids
                ),
                "选项不在本次名单中",
            )
            check(
                isinstance(locks, list)
                and len(locks) == 3
                and all(type(x) == bool for x in locks),
                "手动标记错误",
            )
            policy = policy_for(plan, a)
            routine = a.get("routineOps", plan["routineOps"])
            check(type(routine) is bool, "日常管理权限选项无效")
            plan["routineOps"] = routine
            if policy != plan["policy"] and not locks[1]:
                fresh, _ = recommend(
                    d, plan["items"], {"policy": policy, "reset": True}
                )
                ids = [ids[0], fresh[1], ids[2]]
            plan.update(pick=ids, locked=locks, policy=policy, token=L.uid())
            return describe(d, plan)
        d.pop("plan")
        if op == "save_plan":
            d["draft"] = dict(
                pick=plan["pick"], locked=plan["locked"], policy=plan["policy"],
                routineOps=plan["routineOps"],
            )
            return {"message": "已保存草稿，未发出测试，原分工不变。"}
        valid_choice(plan)
        for key in set(plan["pick"]) - set(plan["tests"]) - {""}:
            if plan["desktopLead"] and key == plan["pick"][0]:
                continue
            row = plan["items"][key]
            check(
                reusable(
                    L.by(d, "sources", row["sid"]),
                    L.by(d, "members", row["mid"]),
                    row["signature"],
                ),
                "验证已过期，请重新预览",
            )
        check(not d.get("paused"), "当前已停用，请恢复后重新配置")
        check(
            not any(j.get("probe") and L.busy(j) for j in d["jobs"]),
            "有上一次验证待核查，请先在任务区核对并结单",
        )
        check(not d.get("batch"), "另一次验证仍在进行")
        d.pop("scan", None)
        d["batch"] = dict(
            token=plan["token"], until=time.time() + 360, stage="准备中", passed=[]
        )
    return apply(L, plan)
