"""Read-only, redacted projection from legion.sqlite3's beaver table for jobs.js."""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
import json
import math
import os
import time
from pathlib import Path
import re
import sqlite3
from typing import Any

DB_NAME = "legion.sqlite3"
MAX_ROWS = 200
STEP_LABELS = ("交出", "收件", "完整原答", "主导验收", "原窗显示")

REDACTED_PROJECT = "项目已隐藏"
REDACTED_CHAT = "会话已隐藏"
DEFAULT_TITLE = "帮手工单"

_MIN_UNIX_TS = 0.0
_MAX_UNIX_TS = 4_102_444_800.0  # 2100-01-01T00:00:00Z
_MAX_SLOT = 9999

_HEX_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_WORKER_KIND_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,23}$")
_MODEL_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._:@-]{0,79}(?:/[A-Za-z0-9][A-Za-z0-9._:@-]{0,79})?$"
)

_ALLOW_SERVED_STATUSES = frozenset({"received", "accepted", "replaced", "manual", "held"})

_StepSpec = tuple[str, str]
_StatusSpec = tuple[str, str, tuple[_StepSpec, ...]]

_STATUS_SPECS: dict[str, _StatusSpec] = {
    "pending": (
        "wait",
        "已预占",
        (
            ("unknown", "已预占本地记录，交出结果尚未核实。"),
            ("none", "交出尚未核实，暂未到收件阶段。"),
            ("none", "暂未记录到完整原答。"),
            ("none", "尚未到主导验收阶段。"),
            ("none", "尚未到原窗显示核对阶段。"),
        ),
    ),
    "unknown": (
        "sent",
        "可能已发待核",
        (
            ("unknown", "可能已发出，交出结果待核实。"),
            ("unknown", "交出尚未核实，是否已收件待核。"),
            ("none", "暂未核实到完整原答，原件不在此展示。"),
            ("none", "尚未到主导验收阶段。"),
            ("none", "尚未到原窗显示核对阶段。"),
        ),
    ),
    "received": (
        "wait",
        "待验收",
        (
            ("ok", "已记录任务交出。"),
            ("ok", "已收到回件。"),
            ("ok", "已记录完整原答，正文已脱敏不在此展示。"),
            ("wait", "已收到回件，等待主导验收。"),
            ("none", "尚未完成主导验收，暂未核对原窗显示。"),
        ),
    ),
    "accepted": (
        "done",
        "已验收",
        (
            ("ok", "已记录任务交出。"),
            ("ok", "已收到回件。"),
            ("ok", "已记录完整原答，正文已脱敏不在此展示。"),
            ("ok", "已记录主导验收依据，依据原文已脱敏不在此展示。"),
            ("unknown", "原窗是否已显示尚未核实，请以原聊天为准。"),
        ),
    ),
    "replaced": (
        "ended",
        "已接续",
        (
            ("unknown", "原单已结束并由新单接续，本视图仅保留脱敏记录。"),
            ("none", "原单已结束，不再等待此单收件。"),
            ("none", "原单已结束，请以接续新单为准。"),
            ("none", "原单已结束，不在此单完成验收。"),
            ("none", "原单已结束，请查看接续新单。"),
        ),
    ),
    "manual": (
        "wait",
        "待本人确认",
        (
            ("unknown", "此单待本人确认，请回到原聊天核对交出状态。"),
            ("unknown", "请回到原聊天核实是否已有回件。"),
            ("none", "原件不在此展示，请回到原聊天查看。"),
            ("wait", "等待本人确认后再决定后续处理。"),
            ("none", "待本人确认后以原聊天显示为准。"),
        ),
    ),
    "held": (
        "stop",
        "已暂停",
        (
            ("unknown", "此单已暂停或失权，仅保留脱敏记录，交出状态未核实，不含原文。"),
            ("none", "此单已暂停或失权，不再推进收件。"),
            ("none", "已暂停或失权，不展示任何原文。"),
            ("none", "已暂停或失权，暂不推进验收。"),
            ("none", "已暂停或失权，原窗显示未核对。"),
        ),
    ),
}

_UNKNOWN_SPEC: _StatusSpec = (
    "lost",
    "状态未知",
    (
        ("unknown", "记录状态未识别，交出状态未核实。"),
        ("unknown", "记录状态未识别，收件状态未核实。"),
        ("unknown", "记录状态未识别，原件不在此展示。"),
        ("unknown", "记录状态未识别，验收状态未核实。"),
        ("unknown", "记录状态未识别，原窗显示未核实。"),
    ),
)

_SQL_HAS_TABLE = (
    "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'beaver' LIMIT 1"
)

_SQL_SELECT_ROWS = """
SELECT id, body
FROM beaver
WHERE typeof(body) = 'text'
  AND json_valid(body)
  AND json_type(body, '$') = 'object'
ORDER BY
  CASE
    WHEN json_type(body, '$.at') IN ('integer', 'real')
     AND json_extract(body, '$.at') BETWEEN -1e15 AND 1e15
    THEN 1
    ELSE 0
  END DESC,
  CASE
    WHEN json_type(body, '$.at') IN ('integer', 'real')
     AND json_extract(body, '$.at') BETWEEN -1e15 AND 1e15
    THEN json_extract(body, '$.at')
    ELSE 0
  END DESC,
  id DESC
LIMIT ?
"""


def _safe_id(raw: Any) -> str:
    if isinstance(raw, str) and _HEX_ID_RE.fullmatch(raw):
        return raw
    return ""


def _safe_title(raw_kind: Any, raw_slot: Any) -> str:
    parts = [DEFAULT_TITLE]
    if isinstance(raw_kind, str) and _WORKER_KIND_RE.fullmatch(raw_kind):
        parts.append(raw_kind)
    if (
        isinstance(raw_slot, int)
        and not isinstance(raw_slot, bool)
        and 0 <= raw_slot <= _MAX_SLOT
    ):
        parts.append(f"槽位 {raw_slot}")
    return " · ".join(parts)


def _safe_model(raw: Any) -> str:
    if isinstance(raw, str) and ".." not in raw and _MODEL_RE.fullmatch(raw):
        return raw
    return ""


def _format_time(raw_at: Any) -> str:
    if not isinstance(raw_at, (int, float)) or isinstance(raw_at, bool):
        return ""
    ts = float(raw_at)
    if not math.isfinite(ts) or not (_MIN_UNIX_TS <= ts <= _MAX_UNIX_TS):
        return ""
    try:
        return datetime.fromtimestamp(ts).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (OverflowError, OSError, ValueError):
        return ""


def _build_steps(spec_steps: tuple[_StepSpec, ...]) -> list[dict[str, str]]:
    return [
        {"label": label, "state": state, "note": note}
        for label, (state, note) in zip(STEP_LABELS, spec_steps, strict=True)
    ]


def _check_windows_process(pid):
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x100000, False, pid)
    if not handle: raise OSError()
    try:
        if kernel.WaitForSingleObject(ctypes.c_void_p(handle), 0) != 258: raise OSError()
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))


def _map_row(row_id: Any, body: dict[str, Any]) -> dict[str, Any]:
    raw_status = body.get("status")
    status = raw_status if isinstance(raw_status, str) else ""
    kind, phase, spec_steps = _STATUS_SPECS.get(status, _UNKNOWN_SPEC)

    # A reservation survives a crash. Only show activity while its dispatcher is live.
    pid = body.get("dispatchPid")
    at = body.get("at")
    if status == "pending" and type(pid) is int and 0 < pid < 2**31 and type(at) in (int,float) and 0 <= time.time()-at < (5900 if body.get('watchSeconds')==5900 else 120):
        try:
            os.kill(pid, 0) if os.name == "posix" else _check_windows_process(pid)
        except (OSError,ValueError):
            pass
        else:
            kind, phase = "running", "处理中 · 交出待核"
    served = ""
    if status in _ALLOW_SERVED_STATUSES:
        reply = body.get("reply")
        if isinstance(reply, dict):
            served = _safe_model(reply.get("model"))

    steps = _build_steps(spec_steps)
    if status == "unknown" and isinstance(body.get("diag"), dict):
        from beaver_live import safe_diag
        diag = safe_diag(body["diag"])
        label = {"timeout":"请求超时","network":"连接中断","incomplete":"回件不完整",
                 "invalid_response":"回件格式或身份不符","config":"连接配置无效",
                 "limit":"超出请求或回件限制","error":"接口未正常返回"}.get(diag["category"],"结果未核实")
        if "finish_reason" in diag: label += " · 结束标记 " + diag["finish_reason"]
        if "http_status" in diag: label += " · HTTP " + str(diag["http_status"])
        steps[2]["note"] = label + "。请先查原单，不要重发。"
    return {
        "id": _safe_id(row_id),
        "kind": kind,
        "phase": phase,
        "title": _safe_title(body.get("kind"), body.get("slot")),
        "project": REDACTED_PROJECT,
        "chat": REDACTED_CHAT,
        "time": _format_time(body.get("at")),
        "model": _safe_model(body.get("model")),
        "served": served,
        "canCancel": False,
        "steps": steps,
    }


def project(home: Path) -> list[dict[str, Any]]:
    """Read up to 200 recent beaver rows from home/legion.sqlite3 as redacted jobs."""
    db_path = Path(home) / DB_NAME
    if not db_path.is_file():
        return []

    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")
        if conn.execute(_SQL_HAS_TABLE).fetchone() is None:
            return []
        rows = conn.execute(_SQL_SELECT_ROWS, (MAX_ROWS,)).fetchall()

    items: list[dict[str, Any]] = []
    for row_id, body_text in rows:
        try:
            body = json.loads(body_text)
        except (TypeError, ValueError):
            continue
        if not isinstance(body, dict):
            continue
        items.append(_map_row(row_id, body))
    return items
