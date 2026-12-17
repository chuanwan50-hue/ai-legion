"""Pure state transition for merging and withdrawing managed config items."""

import copy
from typing import Any

_LIST_FIELDS = ("instructions", "plugin")
_DICT_FIELDS = ("mcp", "permission")
_MANAGED_FIELDS = frozenset((*_LIST_FIELDS, *_DICT_FIELDS))


def _values_equal(a: Any, b: Any) -> bool:
    """Deep-compare config values while distinguishing bool from int/float."""
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_values_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_values_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, tuple) and isinstance(b, tuple):
        return len(a) == len(b) and all(_values_equal(x, y) for x, y in zip(a, b))
    if isinstance(a, (dict, list, tuple)) or isinstance(b, (dict, list, tuple)):
        return False
    return a == b


def _validate_list_field(
    container: dict[str, Any],
    name: str,
    field: str,
    *,
    forbid_duplicates: bool,
) -> None:
    if field not in container:
        return
    val = container[field]
    if not isinstance(val, list) or not all(isinstance(item, str) for item in val):
        raise ValueError(f"{name}.{field} must be a list of strings")
    if forbid_duplicates and len(set(val)) != len(val):
        raise ValueError(f"{name}.{field} contains duplicate entries")


def _validate_dict_field(container: dict[str, Any], name: str, field: str) -> None:
    if field not in container:
        return
    val = container[field]
    if not isinstance(val, dict) or not all(isinstance(k, str) for k in val):
        raise ValueError(f"{name}.{field} must be a dict with string keys")


def _validate_inputs(
    live: dict[str, Any],
    base: dict[str, Any],
    old: dict[str, Any],
    new: dict[str, Any],
) -> None:
    for name, arg in (("live", live), ("base", base), ("old", old), ("new", new)):
        if not isinstance(arg, dict):
            raise ValueError(f"{name} must be a dict")

    for name, delta in (("old", old), ("new", new)):
        unknown = [k for k in delta if not isinstance(k, str) or k not in _MANAGED_FIELDS]
        if unknown:
            raise ValueError(f"{name} contains unsupported fields: {unknown!r}")

    for name, cfg, is_delta in (
        ("live", live, False),
        ("base", base, False),
        ("old", old, True),
        ("new", new, True),
    ):
        for field in _LIST_FIELDS:
            _validate_list_field(cfg, name, field, forbid_duplicates=is_delta)
        for field in _DICT_FIELDS:
            _validate_dict_field(cfg, name, field)


def _apply_list_field(
    result: dict[str, Any],
    field: str,
    live: dict[str, Any],
    base: dict[str, Any],
    old: dict[str, Any],
    new: dict[str, Any],
) -> None:
    live_list: list[str] | None = live.get(field)
    base_list: list[str] | None = base.get(field)
    old_list: list[str] | None = old.get(field)
    new_list: list[str] | None = new.get(field)

    base_set = set(base_list) if base_list is not None else set()
    live_eff = live_list if live_list is not None else []
    live_set = set(live_eff)
    old_set = set(old_list) if old_list is not None else set()
    new_set = set(new_list) if new_list is not None else set()

    for item in old_list or ():
        if item in base_set:
            raise ValueError(f"{field}: old item {item!r} preempts original base item")
        count = live_eff.count(item)
        if count == 0:
            raise ValueError(f"{field}: old item {item!r} is missing from live")
        if count > 1:
            raise ValueError(f"{field}: old item {item!r} is duplicated in live")

    to_add: list[str] = []
    for item in new_list or ():
        if item in old_set:
            continue
        if item in base_set:
            raise ValueError(f"{field}: new item {item!r} preempts original base item")
        if item in live_set:
            raise ValueError(f"{field}: new item {item!r} already exists in live")
        to_add.append(item)

    if live_list is None:
        if to_add:
            result[field] = to_add
        return

    to_remove = old_set - new_set
    updated = [item for item in live_list if item not in to_remove] + to_add
    if not updated and field not in base and old_list:
        result.pop(field, None)
    else:
        result[field] = updated


def _reject_base_dict_conflict(
    field: str,
    source: str,
    key: str,
    val: Any,
    base_dict: dict[str, Any],
) -> None:
    if key in base_dict:
        reason = (
            "preempts original base item"
            if _values_equal(base_dict[key], val)
            else "conflicts with original base item"
        )
        raise ValueError(f"{field}: {source} key {key!r} {reason}")


def _apply_dict_field(
    result: dict[str, Any],
    field: str,
    live: dict[str, Any],
    base: dict[str, Any],
    old: dict[str, Any],
    new: dict[str, Any],
) -> None:
    live_dict: dict[str, Any] | None = live.get(field)
    base_dict: dict[str, Any] | None = base.get(field)
    old_dict: dict[str, Any] | None = old.get(field)
    new_dict: dict[str, Any] | None = new.get(field)

    base_eff = base_dict if base_dict is not None else {}
    live_eff = live_dict if live_dict is not None else {}
    old_eff = old_dict if old_dict is not None else {}
    new_eff = new_dict if new_dict is not None else {}

    for key, old_val in old_eff.items():
        _reject_base_dict_conflict(field, "old", key, old_val, base_eff)
        if key not in live_eff:
            raise ValueError(f"{field}: old key {key!r} is missing from live")
        if not _values_equal(live_eff[key], old_val):
            raise ValueError(f"{field}: live key {key!r} was modified from old value")

    for key, new_val in new_eff.items():
        if key in old_eff:
            continue
        _reject_base_dict_conflict(field, "new", key, new_val, base_eff)
        if key in live_eff:
            reason = (
                "already exists in live with same value"
                if _values_equal(live_eff[key], new_val)
                else "conflicts with live item (different value)"
            )
            raise ValueError(f"{field}: new key {key!r} {reason}")

    if live_dict is None:
        if new_eff:
            result[field] = {k: copy.deepcopy(v) for k, v in new_eff.items()}
        return

    updated: dict[str, Any] = {}
    for key, live_val in live_dict.items():
        if key in old_eff:
            if key in new_eff:
                chosen = live_val if _values_equal(old_eff[key], new_eff[key]) else new_eff[key]
                updated[key] = copy.deepcopy(chosen)
        else:
            updated[key] = copy.deepcopy(live_val)

    for key, new_val in new_eff.items():
        if key not in old_eff:
            updated[key] = copy.deepcopy(new_val)

    if not updated and field not in base and old_dict:
        result.pop(field, None)
    else:
        result[field] = updated


def transition(live: dict, base: dict, old: dict, new: dict) -> dict:
    """Validate and apply managed item transition from old to new onto a deep copy of live."""
    _validate_inputs(live, base, old, new)
    result = copy.deepcopy(live)
    for field in _LIST_FIELDS:
        _apply_list_field(result, field, live, base, old, new)
    for field in _DICT_FIELDS:
        _apply_dict_field(result, field, live, base, old, new)
    return result
