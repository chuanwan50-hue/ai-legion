"""Pure structural diff classifier for permission dictionaries."""

from collections import OrderedDict
import math
from typing import Any, TypeGuard

_TRACKED_KEYS: dict[str, tuple[str, str]] = {
    "beaver_team_steps": ("steps_deny", "steps_ask"),
    "beaver_team_guide": ("guide_deny", "guide_ask"),
}


def _is_dict_obj(value: object) -> bool:
    value_type = type(value)
    return value_type is dict or value_type is OrderedDict


def _is_valid_json_dict(root: object) -> TypeGuard[dict[str, Any]]:
    if not _is_dict_obj(root):
        return False

    active_ids: set[int] = set()
    validated_ids: set[int] = set()
    stack: list[tuple[bool, Any]] = [(True, root)]

    while stack:
        entering, node = stack.pop()
        if not entering:
            active_ids.remove(node)
            validated_ids.add(node)
            continue

        node_type = type(node)
        if node is None or node_type is bool or node_type is int or node_type is str:
            continue
        if node_type is float:
            if not math.isfinite(node):
                return False
            continue

        is_list = node_type is list
        is_dict = node_type is dict or node_type is OrderedDict
        if is_list or is_dict:
            node_id = id(node)
            if node_id in active_ids:
                return False
            if node_id in validated_ids:
                continue
            active_ids.add(node_id)
            stack.append((False, node_id))
            if is_list:
                stack.extend((True, item) for item in node)
            else:
                for key, val in node.items():
                    if type(key) is not str:
                        return False
                    stack.append((True, val))
            continue

        return False

    return True


def _json_equal(left: object, right: object) -> bool:
    stack: list[tuple[Any, Any]] = [(left, right)]
    seen_pairs: set[tuple[int, int]] = set()

    while stack:
        a, b = stack.pop()
        if a is b:
            continue

        type_a = type(a)
        type_b = type(b)
        is_list = type_a is list and type_b is list
        is_dict = _is_dict_obj(a) and _is_dict_obj(b)

        if is_list or is_dict:
            if len(a) != len(b):
                return False
            pair = (id(a), id(b))
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            if is_list:
                stack.extend((va, vb) for va, vb in zip(a, b) if va is not vb)
            else:
                for (ka, va), (kb, vb) in zip(a.items(), b.items()):
                    if ka != kb:
                        return False
                    if va is not vb:
                        stack.append((va, vb))
            continue

        if _is_dict_obj(a) or _is_dict_obj(b) or type_a is not type_b:
            return False

        if a != b:
            return False

    return True


def _classify_tracked(key: str, before_val: object, after_val: object) -> str | None:
    labels = _TRACKED_KEYS.get(key)
    if labels is None:
        return None
    if type(before_val) is not str or before_val != "allow":
        return None
    if type(after_val) is not str:
        return None
    if after_val == "deny":
        return labels[0]
    if after_val == "ask":
        return labels[1]
    return None


def _has_other_change(before: dict[str, Any], after: dict[str, Any]) -> bool:
    if len(before) != len(after):
        return True
    for (kb, vb), (ka, va) in zip(before.items(), after.items()):
        if kb != ka:
            return True
        if _classify_tracked(kb, vb, va) is not None:
            continue
        if not _json_equal(vb, va):
            return True
    return False


def describe(before: object, after: object) -> tuple[str, ...]:
    """Classify structural differences between two permission dictionaries."""
    if not (_is_valid_json_dict(before) and _is_valid_json_dict(after)):
        return ("invalid",)

    hits: list[str] = []
    for key in _TRACKED_KEYS:
        if key in before and key in after:
            label = _classify_tracked(key, before[key], after[key])
            if label is not None:
                hits.append(label)

    if _has_other_change(before, after):
        hits.append("other")

    return tuple(hits)
