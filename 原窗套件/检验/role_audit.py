"""Offline audit for lead/worker request-response logs and forwarding traffic."""

EXPECTED_COUNTS = {"lead": 7, "worker": 1}
TRAFFIC_ROLES = ("lead", "lead", "worker", "lead", "lead", "lead", "lead", "lead")


def _is_pos_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _is_nonempty_str(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _same_data(a: object, b: object) -> bool:
    # Distinguish bool from int (Python treats True == 1 and False == 0).
    if type(a) is bool or type(b) is bool:
        return type(a) is type(b) and a == b
    if isinstance(a, dict) and isinstance(b, dict):
        return len(a) == len(b) and all(k in b and _same_data(v, b[k]) for k, v in a.items())
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_same_data(x, y) for x, y in zip(a, b))
    return a == b


def _parse_role_logs(
    entries: object, role: str, expected_pairs: int, seen_ids: set[str]
) -> tuple[int, str, list[dict]]:
    if not isinstance(entries, list) or len(entries) != expected_pairs * 2:
        raise ValueError(f"{role} log must contain {expected_pairs} pairs")

    role_pid = None
    role_model = None
    pairs = []

    for i in range(0, len(entries), 2):
        rec, ret = entries[i], entries[i + 1]
        if not isinstance(rec, dict) or not isinstance(ret, dict):
            raise ValueError(f"{role} log entry must be dict")
        if rec.get("event") != "received" or ret.get("event") != "returned":
            raise ValueError(f"{role} log pair must be received then returned")
        if rec.get("role") != role or ret.get("role") != role:
            raise ValueError(f"{role} log role mismatch")

        pid, ret_pid = rec.get("pid"), ret.get("pid")
        if not _is_pos_int(pid) or not _is_pos_int(ret_pid) or pid != ret_pid:
            raise ValueError(f"{role} log invalid or mismatched pid")

        req_id, ret_id = rec.get("id"), ret.get("id")
        if not _is_nonempty_str(req_id) or req_id != ret_id:
            raise ValueError(f"{role} log invalid or mismatched id")
        if req_id in seen_ids:
            raise ValueError(f"duplicate id: {req_id}")
        seen_ids.add(req_id)

        body = rec.get("body")
        msg = ret.get("msg")
        if not isinstance(body, dict) or not isinstance(msg, dict):
            raise ValueError(f"{role} log body and msg must be dicts")
        model = body.get("model")
        if not _is_nonempty_str(model):
            raise ValueError(f"{role} log body.model must be non-empty str")

        if role_pid is None:
            role_pid = pid
            role_model = model
        elif pid != role_pid or model != role_model:
            raise ValueError(f"{role} pid and model must stay constant")

        pairs.append({"id": req_id, "body": body, "msg": msg})

    return role_pid, role_model, pairs


def audit(lead: list, worker: list, traffic: list) -> dict[str, int]:
    """Verify lead/worker logs and traffic alignment; return pair counts or raise ValueError."""
    if not isinstance(traffic, list) or len(traffic) != len(TRAFFIC_ROLES):
        raise ValueError("traffic must be a list of 8 records")

    seen_ids: set[str] = set()
    lead_pid, lead_model, lead_pairs = _parse_role_logs(
        lead, "lead", EXPECTED_COUNTS["lead"], seen_ids
    )
    worker_pid, worker_model, worker_pairs = _parse_role_logs(
        worker, "worker", EXPECTED_COUNTS["worker"], seen_ids
    )

    if lead_pid == worker_pid or lead_model == worker_model:
        raise ValueError("lead and worker must have distinct pid and model")

    role_pairs = {"lead": lead_pairs, "worker": worker_pairs}
    cursors = {"lead": 0, "worker": 0}

    for item, expected_role in zip(traffic, TRAFFIC_ROLES):
        if not isinstance(item, dict) or item.get("role") != expected_role:
            raise ValueError("traffic role order mismatch")

        idx = cursors[expected_role]
        cursors[expected_role] += 1
        expected = role_pairs[expected_role][idx]

        item_body = item.get("body")
        item_msg = item.get("msg")
        if (
            item.get("id") != expected["id"]
            or not isinstance(item_body, dict)
            or not isinstance(item_msg, dict)
            or not _same_data(item_body, expected["body"])
            or not _same_data(item_msg, expected["msg"])
        ):
            raise ValueError("traffic item does not match role log")

    return dict(EXPECTED_COUNTS)
