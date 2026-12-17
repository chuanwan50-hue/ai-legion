"""Minimal JSON-lines role pipe for isolated lead/worker simulation."""

from __future__ import annotations

from collections.abc import Callable
import io
import json
import os
from typing import Any, TextIO

VALID_ROLES = frozenset({"lead", "worker"})


def _reject_json_constant(value: str) -> Any:
    raise ValueError(f"Invalid JSON constant: {value}")


def _require_text_stream(stream: Any, name: str, *, writable: bool) -> None:
    if isinstance(stream, (str, bytes, bytearray, io.BufferedIOBase, io.RawIOBase)):
        raise TypeError(f"{name} must be a text stream")
    if writable:
        if not callable(getattr(stream, "write", None)) or not callable(
            getattr(stream, "flush", None)
        ):
            raise TypeError(f"{name} must be a writable text stream")
    elif not callable(getattr(stream, "readline", None)):
        raise TypeError(f"{name} must be a readable text stream")


def _dump_json_line(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, allow_nan=False) + "\n"


def _write_and_flush(stream: TextIO, line: str) -> None:
    stream.write(line)
    stream.flush()


def _parse_record(
    raw_line: Any, expected_model: str, seen_ids: set[str]
) -> tuple[str, dict[str, Any]]:
    if not isinstance(raw_line, str):
        raise TypeError("source line must be str")
    if not raw_line.strip():
        raise ValueError("Empty line in source")

    record = json.loads(raw_line, parse_constant=_reject_json_constant)
    if not isinstance(record, dict):
        raise ValueError("Input JSON line must be an object")
    if "id" not in record or "body" not in record:
        raise ValueError("Input JSON line must contain 'id' and 'body'")

    msg_id = record["id"]
    if not isinstance(msg_id, str) or not msg_id.strip():
        raise ValueError("'id' must be a non-empty string")
    if msg_id in seen_ids:
        raise ValueError(f"Duplicate id: {msg_id!r}")

    body = record["body"]
    if not isinstance(body, dict):
        raise ValueError("'body' must be a JSON object")
    if "model" not in body or not isinstance(body["model"], str):
        raise ValueError("'body.model' must be a string")
    if body["model"] != expected_model:
        raise ValueError(
            f"Model mismatch: expected {expected_model!r}, got {body['model']!r}"
        )

    return msg_id, body


def serve(
    role: str,
    model: str,
    respond: Callable[[dict[str, Any]], dict[str, Any]],
    sink: TextIO,
    source: TextIO,
    output: TextIO,
) -> None:
    """Serve JSON-lines messages from source, trace to sink, and write results to output."""
    if not isinstance(role, str) or role not in VALID_ROLES:
        raise ValueError(f"Invalid role: {role!r}")
    if not isinstance(model, str) or not model.strip():
        raise ValueError(f"Invalid model: {model!r}")
    if not callable(respond):
        raise TypeError("respond must be callable")
    _require_text_stream(sink, "sink", writable=True)
    _require_text_stream(source, "source", writable=False)
    _require_text_stream(output, "output", writable=True)

    pid = os.getpid()
    seen_ids: set[str] = set()

    while (raw_line := source.readline()) != "":
        msg_id, body = _parse_record(raw_line, model, seen_ids)
        seen_ids.add(msg_id)

        _write_and_flush(
            sink,
            _dump_json_line(
                {
                    "event": "received",
                    "pid": pid,
                    "role": role,
                    "id": msg_id,
                    "body": body,
                }
            ),
        )

        msg = respond(body)
        if not isinstance(msg, dict):
            raise TypeError("respond(body) must return a dict")

        returned_line = _dump_json_line(
            {
                "event": "returned",
                "pid": pid,
                "role": role,
                "id": msg_id,
                "msg": msg,
            }
        )
        output_line = _dump_json_line({"id": msg_id, "msg": msg})

        _write_and_flush(sink, returned_line)
        _write_and_flush(output, output_line)
