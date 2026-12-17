"""独立校验 lifecycle 事件中的终端归属、答复证据、TTY 哈希、屏幕正文与顺序。"""

import hashlib


def _is_nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _is_pid(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def audit(
    events: list[dict[str, object]],
    sid: str,
    turn: str,
    answer: str,
    tty: bytes,
) -> bool:
    """校验本场 lifecycle 事件中指定 sid 与 turn 的答复证据链。

    约束：
    - 不读取文件、不修改 events、不重复解析终端转义序列（上游已验）。
    - 校验同 sid 的 terminal 进程、该 turn 唯一 answer（含 sid/terminal/ttySha/正文）、
      该 turn 唯一 screen_match（含正文及可选 sid）以及列表顺序 terminal < answer < screen_match。
    - 任一项不满足抛出 ValueError，全部通过返回 True。
    """
    if not isinstance(events, list):
        raise ValueError("events 必须是 list[dict]")
    if not _is_nonempty_str(sid):
        raise ValueError("sid 必须是非空字符串")
    if not _is_nonempty_str(turn):
        raise ValueError("turn 必须是非空字符串")
    if not _is_nonempty_str(answer):
        raise ValueError("answer 必须是非空字符串")
    if not isinstance(tty, bytes) or not tty:
        raise ValueError("tty 必须是非空 bytes")

    sid_terminals: list[tuple[int, int]] = []
    other_pids: set[int] = set()
    answers: list[tuple[int, dict[str, object]]] = []
    matches: list[tuple[int, dict[str, object]]] = []

    for idx, ev in enumerate(events):
        if not isinstance(ev, dict):
            raise ValueError(f"events[{idx}] 必须是 dict")
        kind = ev.get("event")
        if not _is_nonempty_str(kind):
            raise ValueError(f"events[{idx}] 缺少有效 event 字段")

        if kind == "terminal":
            pid = ev.get("pid")
            if ev.get("sid") == sid:
                if not _is_pid(pid):
                    raise ValueError(f"events[{idx}] 的 terminal 缺少有效 pid")
                sid_terminals.append((idx, pid))
            elif _is_pid(pid):
                other_pids.add(pid)
        elif kind == "answer" and ev.get("turn") == turn:
            answers.append((idx, ev))
        elif kind == "screen_match" and ev.get("turn") == turn:
            matches.append((idx, ev))

    if not answers:
        raise ValueError(f"缺少 turn={turn!r} 的 answer 事件")
    if len(answers) > 1:
        raise ValueError(f"turn={turn!r} 存在重复 answer 事件（{len(answers)} 条）")
    ans_idx, ans = answers[0]

    ans_sid = ans.get("sid")
    if not _is_nonempty_str(ans_sid):
        raise ValueError("answer 缺少有效 sid")
    if ans_sid != sid:
        raise ValueError(f"answer 跨窗：期望 sid={sid!r}，实际 {ans_sid!r}")

    ans_terminal = ans.get("terminal")
    if not _is_pid(ans_terminal):
        raise ValueError("answer 缺少有效 terminal 进程号")

    if ans_terminal in other_pids:
        raise ValueError(f"跨窗冲突：terminal={ans_terminal} 同时出现在其他 sid 的 terminal 事件中")
    if not sid_terminals:
        raise ValueError(f"缺少 sid={sid!r} 的 terminal 事件")

    matching_terms = [idx for idx, pid in sid_terminals if pid == ans_terminal]
    if not matching_terms:
        raise ValueError(f"跨窗或终端不匹配：terminal={ans_terminal} 不属于 sid={sid!r}")
    if not any(idx < ans_idx for idx in matching_terms):
        raise ValueError("错序：匹配的 terminal 事件晚于 answer 事件")

    latest_prior_pid = [pid for idx, pid in sid_terminals if idx < ans_idx][-1]
    if latest_prior_pid != ans_terminal:
        raise ValueError(
            f"错序或终端过期：answer 使用的 terminal={ans_terminal} 已被 {latest_prior_pid} 替换"
        )

    ans_sha = ans.get("ttySha")
    expected_sha = hashlib.sha256(tty).hexdigest()
    if not isinstance(ans_sha, str) or ans_sha != expected_sha:
        raise ValueError("ttySha 与 tty 的 SHA-256 摘要不匹配")

    ans_text = ans.get("answer")
    if not _is_nonempty_str(ans_text):
        raise ValueError("answer 事件正文为空")
    if ans_text != answer:
        raise ValueError("answer 事件正文与传入 answer 不符")

    if not matches:
        raise ValueError(f"缺少 turn={turn!r} 的 screen_match 事件")
    if len(matches) > 1:
        raise ValueError(f"turn={turn!r} 存在重复 screen_match 事件（{len(matches)} 条）")
    match_idx, match = matches[0]

    if "sid" in match and match["sid"] != sid:
        raise ValueError(f"screen_match 跨窗：期望 sid={sid!r}，实际 {match['sid']!r}")
    if match_idx <= ans_idx:
        raise ValueError("错序：screen_match 事件早于 answer 事件")

    content = match.get("content")
    if not _is_nonempty_str(content):
        raise ValueError("screen_match 缺少有效正文")

    # 终端正文.py 的 verify_display 仅收集非空行，因此兼容精确正文与去空行拼接正文。
    nonblank = "\n".join(line for line in answer.splitlines() if line.strip())
    if content != answer and content != nonblank:
        raise ValueError("screen_match 正文与 answer 不符")

    return True
