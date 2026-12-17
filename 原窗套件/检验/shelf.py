"""Minimal isolated offline MCP stdio sample server for OpenCode verification."""

from __future__ import annotations

import json
import os
import signal
import stat
import sys
from typing import Any

EXPECTED_FILENAME = "shelf.jsonl"
REQUIRED_DIR_MODE = 0o700
DEFAULT_PROTOCOL_VERSION = "2024-11-05"
TOOL_NAME = "lookup"
OK_TEXT = "SHELF_OK_732"
SERVER_INFO = {"name": "shelf", "version": "1.0.0"}

LOOKUP_TOOL: dict[str, Any] = {
    "name": TOOL_NAME,
    "description": "Offline shelf verification tool accepting empty arguments.",
    "inputSchema": {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    },
}


class _SignalExit(BaseException):
    """Raised on SIGINT/SIGTERM to exit the stdio loop cleanly."""

    def __init__(self, event_name: str) -> None:
        super().__init__(event_name)
        self.event_name = event_name


def open_verified_log(raw_path: str) -> int:
    """Validate log path constraints and open shelf.jsonl without following symlinks."""
    if not raw_path or "\x00" in raw_path:
        raise ValueError("log path must be non-empty and free of NUL bytes")
    if not raw_path.startswith("/"):
        raise ValueError("log path must be an absolute path")

    parts = raw_path.split("/")
    if len(parts) < 2 or parts[0] != "":
        raise ValueError("invalid absolute log path")
    for seg in parts[1:]:
        if seg in ("", ".", ".."):
            raise ValueError("log path must not contain empty, '.', or '..' segments")
    if parts[-1] != EXPECTED_FILENAME:
        raise ValueError("log filename must be shelf.jsonl")

    dir_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    if hasattr(os, "O_CLOEXEC"):
        dir_flags |= os.O_CLOEXEC

    euid = os.geteuid()
    # 隔离场只准读父链元数据，绝不为打开上层目录放宽沙盒。
    parent = os.path.dirname(raw_path)
    if os.path.realpath(parent, strict=True) != parent:
        raise ValueError("log parent path is not canonical")
    cur_fd = os.open(parent, dir_flags)
    try:
        parent_st = os.fstat(cur_fd)
        if not stat.S_ISDIR(parent_st.st_mode):
            raise ValueError("log parent is not a directory")
        if stat.S_IMODE(parent_st.st_mode) != REQUIRED_DIR_MODE:
            raise ValueError("log parent directory mode must be 0700")
        if parent_st.st_uid != euid:
            raise ValueError("log parent directory owner mismatch")

        try:
            existing_st = os.lstat(EXPECTED_FILENAME, dir_fd=cur_fd)
        except FileNotFoundError:
            existing_st = None

        if existing_st is not None:
            if stat.S_ISLNK(existing_st.st_mode):
                raise ValueError("log file must not be a symlink")
            if not stat.S_ISREG(existing_st.st_mode):
                raise ValueError("log path must refer to a regular file")
            if existing_st.st_nlink != 1:
                raise ValueError("log file must not have multiple hard links")
            if existing_st.st_uid != euid:
                raise ValueError("log file owner mismatch")

        file_flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW
        if hasattr(os, "O_NONBLOCK"):
            file_flags |= os.O_NONBLOCK
        if hasattr(os, "O_CLOEXEC"):
            file_flags |= os.O_CLOEXEC

        log_fd = os.open(EXPECTED_FILENAME, file_flags, 0o600, dir_fd=cur_fd)
    finally:
        os.close(cur_fd)

    try:
        log_st = os.fstat(log_fd)
        if not stat.S_ISREG(log_st.st_mode):
            raise ValueError("opened log target is not a regular file")
        if log_st.st_nlink != 1:
            raise ValueError("opened log target must not have multiple hard links")
        if log_st.st_uid != euid:
            raise ValueError("opened log target owner mismatch")
    except Exception:
        os.close(log_fd)
        raise

    return log_fd


def write_log_event(log_fd: int, pid: int, event: str) -> None:
    """Append one minimal JSON line with only pid and event fields."""
    line = (json.dumps({"pid": pid, "event": event}, separators=(",", ":")) + "\n").encode("utf-8")
    view = memoryview(line)
    written = 0
    while written < len(line):
        n = os.write(log_fd, view[written:])
        if n <= 0:
            raise OSError("short write to log file")
        written += n


def _jsonrpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _jsonrpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _is_valid_id(value: Any) -> bool:
    return value is None or (isinstance(value, (str, int)) and not isinstance(value, bool))


def handle_message(msg: Any, log_fd: int, pid: int) -> dict[str, Any] | None:
    """Process one parsed JSON-RPC message and return response dict or None for notifications."""
    if not isinstance(msg, dict):
        return _jsonrpc_error(None, -32600, "Invalid Request")

    has_id = "id" in msg
    req_id = msg.get("id")
    if has_id and not _is_valid_id(req_id):
        return _jsonrpc_error(None, -32600, "Invalid Request")

    if msg.get("jsonrpc") != "2.0":
        return _jsonrpc_error(req_id if has_id else None, -32600, "Invalid Request")

    method = msg.get("method")
    if not isinstance(method, str) or not method:
        return _jsonrpc_error(req_id if has_id else None, -32600, "Invalid Request")

    if not has_id or method.startswith("notifications/"):
        return None

    if "params" in msg and msg["params"] is not None:
        if not isinstance(msg["params"], dict):
            return _jsonrpc_error(req_id, -32602, "Invalid params")
        params = msg["params"]
    else:
        params = {}

    if method == "initialize":
        if "protocolVersion" in params and params["protocolVersion"] is not None:
            proto = params["protocolVersion"]
            if not isinstance(proto, str) or not proto:
                return _jsonrpc_error(req_id, -32602, "Invalid protocolVersion")
            negotiated_version = proto
        else:
            negotiated_version = DEFAULT_PROTOCOL_VERSION

        return _jsonrpc_result(
            req_id,
            {
                "protocolVersion": negotiated_version,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        )

    if method == "ping":
        return _jsonrpc_result(req_id, {})

    if method == "tools/list":
        return _jsonrpc_result(req_id, {"tools": [LOOKUP_TOOL]})

    if method == "tools/call":
        tool_name = params.get("name")
        if not isinstance(tool_name, str) or not tool_name:
            return _jsonrpc_error(req_id, -32602, "Invalid tool name")
        if tool_name != TOOL_NAME:
            return _jsonrpc_error(req_id, -32602, "Unknown tool")

        arguments = params.get("arguments")
        if arguments is not None:
            if not isinstance(arguments, dict) or len(arguments) != 0:
                return _jsonrpc_error(req_id, -32602, "Tool lookup accepts empty arguments only")

        write_log_event(log_fd, pid, "call")
        return _jsonrpc_result(
            req_id,
            {
                "content": [{"type": "text", "text": OK_TEXT}],
                "isError": False,
            },
        )

    return _jsonrpc_error(req_id, -32601, "Method not found")


def _send_response(payload: dict[str, Any]) -> None:
    raw = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()


def _install_signal_handlers() -> None:
    def _handle_sigint(_signum: int, _frame: Any) -> None:
        raise _SignalExit("sigint")

    def _handle_sigterm(_signum: int, _frame: Any) -> None:
        raise _SignalExit("sigterm")

    signal.signal(signal.SIGINT, _handle_sigint)
    signal.signal(signal.SIGTERM, _handle_sigterm)


def serve(log_fd: int) -> int:
    """Run the newline-delimited JSON-RPC stdio server until EOF or termination signal."""
    pid = os.getpid()
    _install_signal_handlers()
    write_log_event(log_fd, pid, "start")

    try:
        while True:
            raw_line = sys.stdin.buffer.readline()
            if raw_line == b"":
                write_log_event(log_fd, pid, "exit")
                return 0

            if not raw_line.strip():
                continue

            try:
                text = raw_line.decode("utf-8")
                msg = json.loads(text)
            except (UnicodeDecodeError, json.JSONDecodeError):
                try:
                    _send_response(_jsonrpc_error(None, -32700, "Parse error"))
                except BrokenPipeError:
                    write_log_event(log_fd, pid, "broken_pipe")
                    return 0
                continue

            response = handle_message(msg, log_fd, pid)
            if response is not None:
                try:
                    _send_response(response)
                except BrokenPipeError:
                    write_log_event(log_fd, pid, "broken_pipe")
                    return 0
    except _SignalExit as exc:
        write_log_event(log_fd, pid, exc.event_name)
        return 0


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        sys.stderr.write("usage: shelf.py <absolute-0700-dir/shelf.jsonl>\n")
        return 2

    try:
        log_fd = open_verified_log(argv[1])
    except (OSError, ValueError) as exc:
        sys.stderr.write(f"shelf.py rejected log path: {exc}\n")
        return 1

    try:
        return serve(log_fd)
    finally:
        os.close(log_fd)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
