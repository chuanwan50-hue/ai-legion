"""Validate tool-call history and an optional candidate call for one turn."""

from __future__ import annotations

import json
from typing import Any

_GUIDE_TOOL = "beaver_team_guide"
_STEPS_TOOL = "beaver_team_steps"
_STEPS_KEYS = frozenset({"action", "plan", "rev", "step", "receipt", "evidence"})
_STEPS_ACTIONS = frozenset({"run", "read", "accept", "deliver", "summary"})


class _DupKey(Exception):
    pass


def _reject_constant(_: str) -> Any:
    raise ValueError("调用参数无效")


def _no_dup_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise _DupKey
        out[key] = value
    return out


def _parse_args(raw: object) -> dict[str, Any]:
    if not isinstance(raw, str):
        raise ValueError("工具调用无效")
    try:
        parsed = json.loads(
            raw,
            object_pairs_hook=_no_dup_pairs,
            parse_constant=_reject_constant,
        )
    except _DupKey:
        raise ValueError("参数存在重复键") from None
    except (ValueError, RecursionError):
        raise ValueError("调用参数无效") from None
    if not isinstance(parsed, dict):
        raise ValueError("调用参数无效")
    return parsed


def _parse_call(msg: object) -> tuple[str, str, tuple[str, ...]]:
    if not isinstance(msg, dict):
        raise ValueError("工具消息无效")
    if "role" in msg and msg["role"] != "assistant":
        raise ValueError("工具消息角色无效")
    calls = msg.get("tool_calls")
    if not isinstance(calls, (list, tuple)) or len(calls) != 1:
        raise ValueError("工具调用数量或结构无效")
    call = calls[0]
    if not isinstance(call, dict):
        raise ValueError("工具调用无效")
    if "type" in call and call["type"] != "function":
        raise ValueError("工具调用无效")
    cid = call.get("id")
    fn = call.get("function")
    if not isinstance(cid, str) or not cid.strip() or not isinstance(fn, dict):
        raise ValueError("工具调用无效")
    name = fn.get("name")
    if not isinstance(name, str):
        raise ValueError("工具调用无效")
    args = _parse_args(fn.get("arguments"))
    if name == _GUIDE_TOOL:
        if args:
            raise ValueError("调用参数无效")
        return cid, "guide", ("guide",)
    if name != _STEPS_TOOL:
        raise ValueError("工具名不受支持")
    if args.keys() != _STEPS_KEYS or not all(isinstance(args[k], str) for k in _STEPS_KEYS):
        raise ValueError("调用参数无效")
    action = args["action"]
    plan = args["plan"]
    if action not in _STEPS_ACTIONS or not plan.strip():
        raise ValueError("调用参数无效")
    return cid, action, (plan, action, args["step"])


def _check_unique(
    cid: str,
    action: str,
    key: tuple[str, ...],
    seen_ids: set[str],
    seen_keys: set[tuple[str, ...]],
) -> None:
    if cid in seen_ids:
        raise ValueError("调用标识重复")
    if key in seen_keys:
        raise ValueError("每轮仅允许一次引导" if action == "guide" else "重复的步骤动作")


def checked(history: Any, candidate: Any = None) -> set[str]:
    """Validate history [(msg, result), ...] and optional next tool msg.

    Returns the set of action names already present in history.
    """
    if not isinstance(history, (list, tuple)):
        raise ValueError("历史记录无效")
    seen_ids: set[str] = set()
    seen_keys: set[tuple[str, ...]] = set()
    actions: set[str] = set()
    for item in history:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("历史记录无效")
        msg, result = item
        cid, action, key = _parse_call(msg)
        if not isinstance(result, dict):
            raise ValueError("历史回执无效")
        res_action = result.get("action")
        if not isinstance(res_action, str) or res_action != action:
            raise ValueError("历史回执动作不匹配")
        _check_unique(cid, action, key, seen_ids, seen_keys)
        seen_ids.add(cid)
        seen_keys.add(key)
        actions.add(action)
    if candidate is not None:
        cid, action, key = _parse_call(candidate)
        _check_unique(cid, action, key, seen_ids, seen_keys)
    return actions
