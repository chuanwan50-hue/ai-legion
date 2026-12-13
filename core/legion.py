"""Legion Open: JSON in, JSON out. The SQLite lock never spans inference."""

import argparse, contextlib, hashlib, json, os, re, sqlite3, sys, time, uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import clients, quota


def network():
    import providers

    return providers


def home():
    base = (
        Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local")
        if os.name == "nt"
        else Path.home() / "Library/Application Support"
    )
    return Path(os.getenv("LEGION_HOME") or base / "LegionOpen")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def uid():
    return uuid.uuid4().hex


def family(model):
    s = model.lower().split("/")[-1]
    for f, rx in [
        ("gpt", "gpt|o[134]|codex"),
        ("claude", "claude"),
        ("gemini", "gemini"),
        ("glm", "glm|zhipu"),
        ("deepseek", "deepseek"),
        ("kimi", "kimi|moonshot"),
        ("qwen", "qwen"),
        ("grok", "grok"),
        ("minimax", "minimax"),
    ]:
        if re.match(r"^(?:" + rx + r")(?:[0-9_.:-]|$)", s):
            return f
    return "unknown"


def check_text(value, label, maximum=150):
    require(
        isinstance(value, str)
        and 0 < len(value.strip()) <= maximum
        and not any(ord(c) < 32 for c in value),
        label + "为空、过长或包含控制字符",
    )
    return value.strip()


def by(d, group, key):
    for x in d[group]:
        if x["id"] == key:
            return x
    raise ValueError("没有找到该成员、来源或任务，请刷新")


def visible(d, role):
    return [m for m in d["members"] if m["enabled"] and role in m["roles"]]


def expire(d):
    if d["until"] and d["until"] <= time.time():
        d.update(prefer=d["previous"], previous="", days=0, until=0)
    for name, role in [
        ("lead", "lead"),
        ("prefer", "work"),
        ("review", "review"),
        ("previous", "work"),
    ]:
        if d[name] and d[name] not in [m["id"] for m in visible(d, role)]:
            d[name] = ""
            if name == "prefer":
                d.update(previous="", days=0, until=0)
    now = time.time()
    d["tickets"] = [t for t in d["tickets"] if t["expires"] > now]
    for job in d["jobs"]:
        if job["status"] in ("运行中", "取消中") and now > job["deadline"]:
            job.update(
                status="待核查",
                answer="未收到完成回执。请核查实际结果后再决定是否重派。",
            )
    live = {"运行中", "取消中", "待核查"}
    d["jobs"] = [j for i, j in enumerate(d["jobs"]) if i < 40 or j["status"] in live]


@contextlib.contextmanager
def store():
    root = home()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(root / "legion.sqlite3", timeout=6, isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        require(
            db.execute("PRAGMA user_version").fetchone()[0] in (0, 1),
            "数据来自更新的版本，请升级程序",
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS team(id INTEGER PRIMARY KEY, body TEXT NOT NULL)"
        )
        row = db.execute("SELECT body FROM team WHERE id=1").fetchone()
        if row:
            d = json.loads(row[0])
        else:
            db.execute("PRAGMA user_version=1")
            d = dict(
                members=[],
                sources=[],
                lead="",
                prefer="",
                review="",
                previous="",
                days=0,
                until=0,
                jobs=[],
                tickets=[],
                rev=0,
            )
        expire(d)
        yield d
        body = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
        if not row or body != row[0]:
            db.execute("REPLACE INTO team VALUES (1,?)", (body,))
        db.commit()
    finally:
        db.close()


def endpoint(a):
    k = a.get("kind")
    if k in clients.TOOLS:
        return clients.executable(k, a.get("endpoint") or clients.search(k))
    require(k in ("openai", "ollama"), "不支持该来源")
    return network().validate(k, a.get("endpoint", "").strip())


def read_key(s):
    return network().vault_get(s["id"]) if s.get("secret") else ""


def discover(a):
    if a.get("source"):
        with store() as d:
            s = by(d, "sources", a["source"])
        k, p, key = s["kind"], s["endpoint"], read_key(s)
    else:
        k, p, key = a["kind"], endpoint(a), a.get("key", "")
    models = (
        clients.discover(k, p) if k in clients.TOOLS else network().discover(k, p, key)
    )
    return dict(
        models=sorted(
            set(m for m in models if isinstance(m, str) and 0 < len(m) < 181)
        )[:1500]
    )


def add(d, a):
    model = check_text(a.get("model"), "模型原名", 180)
    name = check_text((a.get("name") or "").strip() or model, "成员名", 180)
    key = a.get("key", "")
    if a.get("source"):
        s = by(d, "sources", a["source"])
        require(not key, "不能覆盖已有连接的密钥")
    else:
        p = endpoint(a)
        k = a["kind"]
        s = next(
            (s for s in d["sources"] if s["kind"] == k and s["endpoint"] == p), None
        )
        require(not (s and key), "该地址已有连接，请选已有来源，不重复存入密钥")
        if not s:
            title = (
                clients.TOOLS[k][0]
                if k in clients.TOOLS
                else ("Ollama" if k == "ollama" else "API")
                + " · "
                + p.split("://")[-1].split("/")[0]
            )
            s = dict(
                id=str(uuid.uuid4()),
                name=title,
                kind=k,
                endpoint=p,
                limit=limit(a.get("limit", 3)),
                quota="未知",
                secret=bool(key),
            )
            require(not key or k == "openai", "只有兼容接口需要填写密钥")
            d["sources"].append(s)
            if key:
                network().vault_put(s["id"], key)
    require(
        not any(x["model"] == model and x["source"] == s["id"] for x in d["members"]),
        "同一来源已经添加过这个模型",
    )
    caps = ["work", "review"]
    if s["kind"] in clients.TOOLS:
        caps.insert(0, "lead")
    m = dict(
        id=uid(),
        name=name,
        model=model,
        source=s["id"],
        roles=caps.copy(),
        family=family(model),
        caps=caps,
        verified=False,
        enabled=False,
    )
    d["members"].append(m)
    return m


def limit(n):
    require(type(n) == int and 1 <= n <= 32, "并发上限应为 1 到 32")
    return n


def select(d, a):
    field = a["role"]
    id = a.get("id", "")
    role = {"lead": "lead", "prefer": "work", "review": "review"}.get(field)
    require(role, "未知角色")
    if id:
        require(id in [m["id"] for m in visible(d, role)], "请先勾选角色并启用成员")
    if field == "prefer":
        n = a.get("days", 0) if id else 0
        require(n in (0, 1, 3, 7), "期限只能是长期、1、3 或 7 天")
        if n and not d["until"]:
            d["previous"] = d["prefer"] if d["prefer"] != id else ""
        if not n:
            d["previous"] = ""
        d.update(days=n, until=time.time() + n * 86400 if n else 0)
    d[field] = id
    return {}


def cleanup(d):
    used = {m["source"] for m in d["members"]} | {
        j["source"] for j in d["jobs"] if j["status"] in ("运行中", "取消中", "待核查")
    }
    for s in d["sources"][:]:
        if s["id"] in used:
            continue
        if s["secret"]:
            network().vault_delete(s["id"])
        d["sources"].remove(s)


def update(d, a):
    op = a["op"]
    if op == "add":
        res = add(d, a)
    elif op == "select":
        res = select(d, a)
    elif op == "limit":
        res = by(d, "sources", a["id"])
        res["limit"] = limit(a["limit"])
    elif op in ("edit", "remove"):
        m = by(d, "members", a["id"])
        res = {}
        if op == "remove":
            d["members"].remove(m)
            cleanup(d)
        else:
            if "name" in a:
                m["name"] = check_text(a["name"], "成员名", 180)
            if "roles" in a:
                require(
                    isinstance(a["roles"], list) and set(a["roles"]) <= set(m["caps"]),
                    "该来源不支持所选角色",
                )
                m["roles"] = list(dict.fromkeys(a["roles"]))
            if "enabled" in a:
                require(type(a["enabled"]) == bool, "启用状态错误")
                m["enabled"] = a["enabled"]
            res = m
    else:
        raise ValueError("未知操作")
    d["rev"] += 1
    d["tickets"].clear()
    expire(d)
    return res


def busy(j):
    return j["status"] in ("运行中", "取消中", "待核查")


def choose(d, a):
    require(d["lead"], "请在悬浮窗选定一位主导后再派单")
    leader = by(d, "members", d["lead"])
    kind = a.get("kind", "work")
    require(kind in ("work", "review", "critic", "blind"), "任务类型无效")
    requested = a.get("member") or (d["review"] if kind != "work" else "")
    pool = visible(d, "work" if kind == "work" else "review")
    if requested:
        pool = [m for m in pool if m["id"] == requested]
    require(pool, "没有符合所选角色的已启用成员")
    if kind in ("blind", "critic"):
        author = a.get("author", "unknown").strip().lower()
        if author != "human":
            author = family(author)
        require(
            "unknown" not in (author, leader["family"]),
            "无法确认主导或作者家族，请补充来源或改为普通审稿",
        )
        pool = [
            m for m in pool if m["family"] not in (author, leader["family"], "unknown")
        ]
        require(pool, "排除同家及未知模型后，没有独立审稿人")
    active = [j for j in d["jobs"] if busy(j)]

    def count(m, key="member"):
        return sum(j[key] == m["id" if key == "member" else "source"] for j in active)

    pool = [
        m for m in pool if count(m, "source") < by(d, "sources", m["source"])["limit"]
    ]
    require(pool, "来源并发已满或有待核查任务，请稍后重试")
    left = {s["id"]: quota.remaining(s) for s in d["sources"]}
    pool = [m for m in pool if left[m["source"]] != 0]
    require(pool, "可用成员的已知额度已耗尽。未自动切换其他渠道")
    # Honour a named worker or saved preference before applying load balancing.
    tier = a.get("tier", "normal")
    require(tier in ("normal", "light", "heavy"), "任务档位无效")

    def tier_cost(m):
        model = m["model"].lower()
        if tier == "normal" or "gemini-4-" not in model:
            return 1
        expected = "carbon" if tier == "heavy" else "hydrogen"
        return 0 if expected in model else 2

    return min(
        pool,
        key=lambda m: (
            kind == "work" and m["id"] != d["prefer"],
            tier_cost(m),
            count(m),
            left[m["source"]] is not None and left[m["source"]] <= 5,
            not m["verified"],
            count(m, "source"),
        ),
    )


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def preview(d, a):
    prompt = a.get("prompt", "")
    require(
        isinstance(prompt, str) and 0 < len(prompt.strip()) <= 24000,
        "请输入任务，最多 24000 字",
    )
    m = choose(d, a)
    s = by(d, "sources", m["source"])
    k = a.get("kind", "work")
    lead = by(d, "members", d["lead"])
    summary = (
        f"主导 {lead['name']} → {m['name']}（{s['name']}）\n请求 {m['model']} · 仅此一单，有效期 5 分钟\n"
        f"连接 {s['endpoint']}\n仅发送输入的文字，在独立临时目录运行，不自动修改项目。"
        "\n会使用该工具的登录、套餐或余额，费用未知，不承诺免费。不自动换渠道。\n"
        + prompt[:180]
    )
    output = ""
    if a.get("output"):
        folder = Path(a.get("folder", "")).expanduser()
        require(
            folder.is_absolute() and folder.is_dir(), "保存文件需要指定已存在的绝对目录"
        )
        name = check_text(a["output"], "文件名")
        require(
            re.fullmatch(r"[\w .-]+\.(?:txt|md|csv|json)", name, re.I)
            and not name.startswith("."),
            "仅可保存为本目录内的新文本文件",
        )
        dest = folder.resolve() / name
        require(not dest.exists() and not dest.is_symlink(), "目标已存在，未覆盖")
        output = str(dest)
        summary += "\n另存新文件 " + output
    t = dict(
        output=output,
        id=uid(),
        expires=time.time() + 300,
        member=m["id"],
        prompt=prompt,
        kind=k,
        author=a.get("author", "unknown"),
        lead=d["lead"],
        summary=summary,
    )
    d["tickets"] = d["tickets"][-31:] + [t]
    return dict(ticket=t["id"], summary=summary, member=m["id"])


INSTRUCTIONS = {
    "work": "完成下面这项独立文字任务，直接交回结果。",
    "review": "独立审阅材料，列出可核对的问题和建议。",
    "critic": "仅审查给定目标和方案，按风险分级指出具体触发条件、后果和验证方法。没有依据的疑点标明推测。",
    "blind": "根据以下原始背景独立提出方案，列出依据、主要代价、验收方式。不要寻求其他评审意见。",
}


def run(ticket):
    with store() as d:
        t = next((x for x in d["tickets"] if x["id"] == ticket), None)
        require(t, "请重新预览，确认已用过、过期或成员设置有变化")
        m = choose(d, t)
        s = by(d, "sources", m["source"])
        sig = digest(t["kind"] + "\n" + t["prompt"].strip())
        require(
            not any(j["sig"] == sig and busy(j) for j in d["jobs"]),
            "相同工单正在执行或待核查",
        )
        output = t.get("output", "")
        require(
            not output
            or not any(
                busy(j) and j.get("output", "").casefold() == output.casefold()
                for j in d["jobs"]
            ),
            "另一工单正在输出到该位置",
        )
        d["tickets"].remove(t)
        job = dict(
            output=output,
            id=uid(),
            name=m["name"],
            member=m["id"],
            lead=t["lead"],
            model=m["model"],
            source=s["id"],
            sig=sig,
            status="运行中",
            answer="",
            kind=t["kind"],
            start=time.time(),
            deadline=time.time() + 540,
            served="",
        )
        d["jobs"].insert(0, job)

    def stopping():
        with store() as team:
            return by(team, "jobs", job["id"])["status"] != "运行中"

    msg = (
        "只处理给定文字，不调用工具，不读写文件，不转派任务。"
        + INSTRUCTIONS[t["kind"]]
        + "\n"
        + t["prompt"]
    )
    served = ""
    try:
        if s["kind"] in clients.TOOLS:
            result = clients.call(s["kind"], s["endpoint"], m["model"], msg, stopping)
        else:
            result = network().complete(
                s["kind"], s["endpoint"], read_key(s), m["model"], msg
            )
        answer = result["answer"]
        require(isinstance(answer, str) and answer.strip(), "没有文字回执")
        served = result.get("served") or ""
        status = "已完成"
        if (
            served
            and family(served) != m["family"]
            and job["kind"] in ("blind", "critic")
        ):
            status = "待核查"
            answer = "服务返回的模型家族与预期不符，不能确认异构。\n" + answer
    except Exception as e:
        status = "待核查"
        answer = (
            str(e)[:240] if type(e) == ValueError else "连接中断或超时"
        ) + "。请核查服务端记录，不会自动重派。"
    with store() as d:
        j = by(d, "jobs", job["id"])
        if j["status"] == "取消中":
            status = "待核查"
            answer = "已停止接收结果，服务端可能已执行或计费。请核查后结单。"
        if status == "已完成" and output:
            try:
                dest = Path(output)
                require(dest.parent.resolve() == dest.parent, "工作目录已被替换")
                with dest.open("x", encoding="utf8") as f:
                    f.write(answer)
            except (OSError, ValueError):
                status = "待核查"
                answer = "未写入指定文件。请检查路径或同名文件。\n" + answer
        j.update(answer=answer[:100000], status=status, end=time.time(), served=served)
        if status == "已完成":
            for x in d["members"]:
                if x["id"] == m["id"]:
                    x["verified"] = True
        cleanup(d)
    require(status == "已完成", answer[:260])
    return dict(id=job["id"], answer=answer, served=served)


def action(a):
    require(a.get("v") == 1, "界面版本不匹配")
    op = a.get("op")
    if op == "run":
        return run(a["ticket"])
    if op == "discover":
        return discover(a)
    if op == "refresh":
        with store() as d:
            active = {x["source"] for x in d["members"] if x["enabled"]}
            sources = [
                s["id"]
                for s in d["sources"]
                if s["kind"] == "agy"
                and s["id"] in active
                and time.time() - s.get("checked", 0)
                > (900 if any(busy(j) for j in d["jobs"]) else 7200)
            ]
            for sid in sources:
                by(d, "sources", sid)["checked"] = time.time()
                by(d, "sources", sid).update(remaining=None, quota="更新中")
        for sid in sources:
            action(dict(v=1, op="quota", id=sid))
        return {}
    if op == "quota":
        with store() as d:
            s = by(d, "sources", a["id"])
        if s["kind"] == "agy":
            value, remaining = quota.read_agy(clients.executable("agy", s["endpoint"]))
            with store() as d:
                by(d, "sources", a["id"]).update(
                    quota=value, remaining=remaining, checked=time.time()
                )
        return action({"v": 1, "op": "state"})
    if op == "dispatch":
        with store() as d:
            m = by(d, "members", d["lead"])
            k = by(d, "sources", m["source"])["kind"]
            origin = {
                "codex": "CODEX_THREAD_ID",
                "claude": "CLAUDE_CODE_SESSION_ID",
                "codebuddy": "CODEBUDDY_SESSION_ID",
                "agy": "ANTIGRAVITY_AGENT",
            }
            require(
                os.getenv(origin.get(k, "_UNBOUND_")),
                "未识别到当前主导客户端。请使用面板确认派单",
            )
            require(
                a.get("kind") not in ("critic", "blind"),
                "客户端实际模型未确认，请通过面板核对家族并审稿",
            )
            info = preview(d, a)
        require(clients.confirm(info["summary"]), "没有授权，本单未发送")
        return run(info["ticket"])
    if op == "restore":
        token = a.get("id", "")
        require(re.fullmatch("[0-9a-f]{32}", token or ""), "需要指定本版备份编号")
        backup = home() / ("team-" + token + ".backup")
        require(backup.is_file() and not backup.is_symlink(), "找不到本版备份")
        with contextlib.closing(
            sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)
        ) as r:
            require(
                r.execute("pragma integrity_check").fetchone()[0] == "ok"
                and r.execute("pragma user_version").fetchone()[0] == 1,
                "备份损坏或版本不兼容",
            )
            saved = json.loads(
                r.execute("SELECT body FROM team WHERE id=1").fetchone()[0]
            )
        require(not any(busy(j) for j in saved["jobs"]), "备份里有未结清的工单")
        with store() as d:
            require(not any(busy(j) for j in d["jobs"]), "请先核查未完成的任务")
            require(
                {x["id"] for x in d["sources"] if x["secret"]}
                == {x["id"] for x in saved["sources"] if x["secret"]},
                "密钥来源已变更，请手动重新连接",
            )
            saved.update(tickets=[], lead="", jobs=d["jobs"], rev=d["rev"] + 1)
            d.clear()
            d.update(saved)
        return {}
    if op == "backup":
        with store() as d:
            require(not any(busy(j) for j in d["jobs"]), "有进行中或待核查工单")
        target = home() / ("team-" + uid() + ".backup")
        with (
            contextlib.closing(sqlite3.connect(home() / "legion.sqlite3")) as db,
            contextlib.closing(sqlite3.connect(target)) as out,
        ):
            db.backup(out)
            require(
                out.execute("pragma integrity_check").fetchone()[0] == "ok",
                "备份校验未通过",
            )
        return dict(path=str(target), id=target.stem[5:])
    if op == "select" and a.get("role") == "lead" and a.get("id"):
        with store() as d:
            m = by(d, "members", a["id"])
            require(m in visible(d, "lead"), "该成员不能主导")
            s = by(d, "sources", m["source"])
            rev = d["rev"]
        try:
            clients.activate(s["kind"], s["endpoint"])
        except Exception:
            raise ValueError("打开客户端失败，已保留原主导")
        with store() as d:
            require(rev == d["rev"], "设置刚被修改，请重选")
            return update(d, a)
    if op == "state":
        tools = clients.scan()
        with store() as d:
            payload = {**{k: v for k, v in d.items() if k != "tickets"}, "tools": tools}
        payload["sources"] = [
            dict(
                s,
                quota=quota.display(
                    s, [m for m in d["members"] if m["source"] == s["id"]]
                ),
            )
            for s in d["sources"]
        ]
        return payload
    with store() as d:
        if op == "preview":
            return preview(d, a)
        if op in ("cancel", "resolve"):
            j = by(d, "jobs", a["id"])
            if op == "cancel":
                require(j["status"] == "运行中", "工单已经结束或正在取消")
                j["status"] = "取消中"
            else:
                require(j["status"] == "待核查", "仅可结清待核查任务")
                j["status"] = "已核查"
                cleanup(d)
            return {}
        return update(d, a)


def cli():
    ap = argparse.ArgumentParser(
        description="AI 军团开源版 · 无参数时从标准输入读取一条 JSON"
    )
    ap.add_argument(
        "op",
        choices=[
            "state",
            "preview",
            "run",
            "cancel",
            "resolve",
            "backup",
            "dispatch",
            "quota",
            "restore",
        ],
    )
    ap.add_argument("--kind", default="work", choices=INSTRUCTIONS)
    ap.add_argument("--output", default="")
    ap.add_argument("--folder", default="")
    ap.add_argument("--author", default="unknown")
    ap.add_argument("--tier", choices=["normal", "light", "heavy"], default="normal")
    ap.add_argument("--member", default="")
    ap.add_argument("--ticket")
    ap.add_argument("--id")
    args = vars(ap.parse_args())
    if args["op"] in ("preview", "dispatch"):
        args["prompt"] = sys.stdin.read(24001)
    return dict(v=1, **args)


def main():
    if os.name != "nt":
        os.umask(0o077)
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stdin.reconfigure(encoding="utf-8-sig")
    try:
        q = cli() if len(sys.argv) > 1 else json.loads(sys.stdin.read(256000))
        data = action(q)
        print(json.dumps(dict(ok=True, data=data), ensure_ascii=False))
    except Exception as exc:
        reason = (
            str(exc)
            if type(exc) == ValueError
            else "请求失败，请核对工具、文件权限或连接配置"
        )
        print(json.dumps(dict(ok=False, error=reason[:480]), ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
