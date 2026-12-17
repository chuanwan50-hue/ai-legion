"""Strict validator for allowed incremental edits to an adopted JSON config."""

from __future__ import annotations

import math
import re

_USERNAME_RE = re.compile(r"[\u4e00-\u9fffA-Za-z0-9_-]{1,32}")


def _assert_json_value(value: object, *, err_msg: str) -> None:
    if value is None or type(value) is bool or type(value) is int or type(value) is str:
        return
    if type(value) is float:
        if not math.isfinite(value):
            raise ValueError(err_msg)
        return
    if type(value) is list:
        for item in value:
            _assert_json_value(item, err_msg=err_msg)
        return
    if isinstance(value, dict):
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError(err_msg)
            _assert_json_value(item, err_msg=err_msg)
        return
    raise ValueError(err_msg)


def _check_json_equal(
    a: object,
    b: object,
    *,
    ordered_dicts: bool,
    err_msg: str,
) -> None:
    if isinstance(a, dict) and isinstance(b, dict):
        if any(type(k) is not str for k in a) or any(type(k) is not str for k in b):
            raise ValueError(err_msg)
        if ordered_dicts:
            if list(a.keys()) != list(b.keys()):
                raise ValueError(err_msg)
        elif set(a.keys()) != set(b.keys()):
            raise ValueError(err_msg)
        for key in a:
            _check_json_equal(a[key], b[key], ordered_dicts=ordered_dicts, err_msg=err_msg)
        return

    if type(a) is not type(b):
        raise ValueError(err_msg)

    if a is None or type(a) is bool or type(a) is int or type(a) is str:
        if a != b:
            raise ValueError(err_msg)
        return

    if type(a) is float:
        if not (math.isfinite(a) and math.isfinite(b)) or a != b:
            raise ValueError(err_msg)
        return

    if type(a) is list:
        if len(a) != len(b):
            raise ValueError(err_msg)
        for item_a, item_b in zip(a, b):
            _check_json_equal(item_a, item_b, ordered_dicts=ordered_dicts, err_msg=err_msg)
        return

    raise ValueError(err_msg)


def _validate_base(base: dict) -> None:
    if any(type(k) is not str for k in base):
        raise ValueError("配置键类型不合法")

    if "permission" not in base or not isinstance(base["permission"], dict):
        raise ValueError("基础配置权限字段缺失或类型不合法")
    _assert_json_value(base["permission"], err_msg="基础配置权限字段JSON类型不合法")

    for key, val in base.items():
        if key != "permission":
            _assert_json_value(val, err_msg="基础配置JSON类型不合法")

    if "instructions" not in base or type(base["instructions"]) is not list:
        raise ValueError("基础配置缺少必要字段或类型不合法")
    if any(type(item) is not str for item in base["instructions"]):
        raise ValueError("基础配置缺少必要字段或类型不合法")

    if "plugin" not in base:
        raise ValueError("基础配置缺少必要字段或类型不合法")

    mcp = base.get("mcp")
    if not isinstance(mcp, dict) or "beaver" not in mcp:
        raise ValueError("基础配置缺少必要字段或类型不合法")

    shelf = mcp.get("shelf")
    if not isinstance(shelf, dict):
        raise ValueError("基础配置缺少必要字段或类型不合法")
    if "type" not in shelf or "command" not in shelf or shelf.get("enabled") is not True:
        raise ValueError("基础配置缺少必要字段或类型不合法")


def _check_instructions(base_inst: list[str], live_inst: object, extra: str) -> None:
    if type(live_inst) is not list or any(type(item) is not str for item in live_inst):
        raise ValueError("instructions类型不合法")

    if len(live_inst) == len(base_inst):
        if live_inst != base_inst:
            raise ValueError("instructions内容或顺序不允许变更")
        return

    if len(live_inst) == len(base_inst) + 1:
        if extra in base_inst:
            raise ValueError("instructions不允许重复添加")
        idx = 0
        while idx < len(base_inst) and live_inst[idx] == base_inst[idx]:
            idx += 1
        if live_inst[idx] != extra or live_inst[idx + 1 :] != base_inst[idx:]:
            raise ValueError("instructions新增项或原有顺序不合法")
        return

    raise ValueError("instructions数量变更不合法")


def _check_shelf(base_shelf: dict, live_shelf: object) -> None:
    if not isinstance(live_shelf, dict) or any(type(k) is not str for k in live_shelf):
        raise ValueError("mcp.shelf类型不合法")

    added = set(live_shelf) - set(base_shelf)
    removed = set(base_shelf) - set(live_shelf)
    if removed or (added - {"timeout"}):
        raise ValueError("mcp.shelf字段不允许增删")

    if type(live_shelf["enabled"]) is not bool:
        raise ValueError("mcp.shelf.enabled类型不合法")

    if "timeout" in live_shelf:
        timeout = live_shelf["timeout"]
        if type(timeout) is not int or not (1000 <= timeout <= 30000):
            raise ValueError("mcp.shelf.timeout类型或范围不合法")

    for key in base_shelf:
        if key in ("enabled", "timeout"):
            continue
        _check_json_equal(
            base_shelf[key],
            live_shelf[key],
            ordered_dicts=False,
            err_msg="mcp.shelf其他字段不允许变更",
        )


def check(base: dict, live: dict, extra: str) -> None:
    """Validate that `live` only differs from `base` in allowed config fields."""
    if type(extra) is not str:
        raise ValueError("extra参数类型不合法")
    if not isinstance(base, dict) or not isinstance(live, dict):
        raise ValueError("配置根对象类型不合法")

    _validate_base(base)

    if any(type(k) is not str for k in live):
        raise ValueError("配置键类型不合法")

    if "permission" not in live:
        raise ValueError("权限字段缺失")
    if not isinstance(live["permission"], dict):
        raise ValueError("权限字段类型不合法")

    added = set(live) - set(base)
    removed = set(base) - set(live)
    if added - {"username"}:
        raise ValueError("不允许新增顶层字段")
    if removed - {"username"}:
        raise ValueError("不允许删除顶层字段")

    if "username" in live:
        username = live["username"]
        if type(username) is not str or _USERNAME_RE.fullmatch(username) is None:
            raise ValueError("用户名格式或类型不合法")

    _check_instructions(base["instructions"], live["instructions"], extra)

    live_mcp = live["mcp"]
    if not isinstance(live_mcp, dict) or any(type(k) is not str for k in live_mcp):
        raise ValueError("mcp类型不合法")
    if set(live_mcp) != set(base["mcp"]):
        raise ValueError("mcp服务键不允许增删")

    for mcp_key in base["mcp"]:
        if mcp_key == "shelf":
            _check_shelf(base["mcp"]["shelf"], live_mcp["shelf"])
        else:
            _check_json_equal(
                base["mcp"][mcp_key],
                live_mcp[mcp_key],
                ordered_dicts=False,
                err_msg="mcp其他字段不允许变更",
            )

    _check_json_equal(
        base["permission"],
        live["permission"],
        ordered_dicts=True,
        err_msg="权限字段键序、类型或内容不允许变更",
    )

    for key in base:
        if key in ("username", "instructions", "mcp", "permission"):
            continue
        _check_json_equal(
            base[key],
            live[key],
            ordered_dicts=False,
            err_msg="其他顶层字段不允许变更",
        )
