"""Offline loopback OpenAI-compatible stub endpoint and strict direct client."""

from __future__ import annotations

from collections.abc import Callable, Iterator
import contextlib
import hashlib
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import re
import socket
import threading
from typing import Any
import uuid

__all__ = ("endpoint", "complete")

_HOST = "127.0.0.1"
_PATH = "/v1/chat/completions"
_URL_RE = re.compile(
    r"http://127\.0\.0\.1:([1-9][0-9]{0,4})/v1/chat/completions",
    re.ASCII,
)
_MIN_PORT = 1024
_MAX_PORT = 65535
_FAULTS = frozenset(
    {"", "ack", "wrong", "partial", "drop", "reject", "delay", "redirect"}
)
_DELAY_SECONDS = 10.0
_POLL_INTERVAL = 0.02
_REQUEST_READ_TIMEOUT = 5.0


def _no_duplicate_pairs(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate JSON key: {key!r}")
        obj[key] = value
    return obj


def _reject_constant(token: str) -> Any:
    raise ValueError(f"invalid JSON constant: {token!r}")


def _loads_strict(text: str) -> Any:
    return json.loads(
        text,
        object_pairs_hook=_no_duplicate_pairs,
        parse_constant=_reject_constant,
    )


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_port(url: str) -> int:
    if not isinstance(url, str):
        raise ValueError("url must be a str")
    match = _URL_RE.fullmatch(url)
    if match is None:
        raise ValueError(f"url must match http://{_HOST}:<port>{_PATH}")
    port = int(match.group(1))
    if not (_MIN_PORT <= port <= _MAX_PORT):
        raise ValueError(f"port must be in {_MIN_PORT}..{_MAX_PORT}, got {port}")
    return port


class _EndpointServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = False
    block_on_close = True

    def __init__(
        self,
        reply: Callable[[str], str],
        *,
        bare: bool,
        fault: str,
        audit: list[dict[str, str]] | None = None,
    ) -> None:
        self.reply = reply
        self.bare = bare
        self.fault = fault
        self.received: list[dict[str, Any]] = []
        self.audit = audit
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self._active_sockets: set[socket.socket] = set()
        super().__init__((_HOST, 0), _EndpointHandler)
        self.url = f"http://{_HOST}:{self.server_address[1]}{_PATH}"

    def process_request(self, request: Any, client_address: Any) -> None:
        with self.lock:
            self._active_sockets.add(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            with self.lock:
                self._active_sockets.discard(request)
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            request.settimeout(_REQUEST_READ_TIMEOUT)
            super().process_request_thread(request, client_address)
        finally:
            with self.lock:
                self._active_sockets.discard(request)

    def abort_active_requests(self) -> None:
        with self.lock:
            sockets = list(self._active_sockets)
        for sock in sockets:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def handle_error(self, request: Any, client_address: Any) -> None:
        return


class _EndpointHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: _EndpointServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: Any) -> None:
        return

    def handle(self) -> None:
        self.close_connection = True
        try:
            self.handle_one_request()
        except OSError:
            return

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        *,
        content_type: str | None = None,
        extra_headers: dict[str, str] | None = None,
        declared_length: int | None = None,
    ) -> None:
        self.close_connection = True
        self.send_response(status)
        if content_type is not None:
            self.send_header("Content-Type", content_type)
        if extra_headers:
            for key, value in extra_headers.items():
                self.send_header(key, value)
        length = len(body) if declared_length is None else declared_length
        self.send_header("Content-Length", str(length))
        self.send_header("Connection", "close")
        self.end_headers()
        if body:
            self.wfile.write(body)
            self.wfile.flush()

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        encoded = json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        self._send_bytes(status, encoded, content_type="application/json")

    def _method_not_allowed(self) -> None:
        self._send_bytes(405, b"", extra_headers={"Allow": "POST"})

    do_GET = _method_not_allowed
    do_HEAD = _method_not_allowed
    do_PUT = _method_not_allowed
    do_DELETE = _method_not_allowed
    do_PATCH = _method_not_allowed
    do_OPTIONS = _method_not_allowed

    def do_POST(self) -> None:
        if self.path != _PATH:
            self._send_json(404, {"error": {"message": "not found"}})
            return

        cl_values = self.headers.get_all("Content-Length")
        if not cl_values:
            self._send_json(411, {"error": {"message": "Content-Length required"}})
            return
        if len(cl_values) != 1:
            self._send_json(400, {"error": {"message": "duplicate Content-Length"}})
            return
        cl_text = cl_values[0].strip()
        if not cl_text.isascii() or not cl_text.isdigit():
            self._send_json(400, {"error": {"message": "invalid Content-Length"}})
            return

        length = int(cl_text)
        raw = self.rfile.read(length)
        if len(raw) != length:
            return

        try:
            payload = _loads_strict(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            self._send_json(400, {"error": {"message": "malformed JSON"}})
            return
        if not isinstance(payload, dict):
            self._send_json(400, {"error": {"message": "JSON body must be an object"}})
            return

        req_model = payload.get("model")
        messages = payload.get("messages")
        valid_request = (
            isinstance(req_model, str)
            and bool(req_model.strip())
            and payload.get("stream", False) is False
            and isinstance(messages, list)
            and len(messages) == 1
            and isinstance(messages[0], dict)
            and messages[0].get("role") == "user"
            and isinstance(messages[0].get("content"), str)
        )
        user_content = messages[0]["content"] if valid_request else ""
        audit_entry: dict[str, str] | None = None
        if valid_request and self.server.audit is not None:
            audit_entry = {
                "url": self.server.url,
                "model": req_model,
                "digest": _sha256_hex(user_content),
            }

        with self.server.lock:
            self.server.received.append(payload)
            if audit_entry is not None and self.server.audit is not None:
                self.server.audit.append(audit_entry)

        fault = self.server.fault
        if fault == "drop":
            self.close_connection = True
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return
        if fault == "ack":
            self._send_bytes(202, b"")
            return
        if fault == "reject":
            self._send_json(
                403, {"error": {"message": "rejected", "type": "rejected"}}
            )
            return
        if fault == "redirect":
            port = self.server.server_address[1]
            self._send_bytes(
                307,
                b"",
                extra_headers={
                    "Location": f"http://{_HOST}:{port}{_PATH}?redirected=1"
                },
            )
            return
        if fault == "delay":
            if self.server.stop_event.wait(_DELAY_SECONDS):
                return

        if not valid_request:
            self._send_json(
                400, {"error": {"message": "invalid chat completion request"}}
            )
            return

        try:
            answer = self.server.reply(user_content)
        except Exception:
            self._send_json(500, {"error": {"message": "reply callback failed"}})
            return
        if not isinstance(answer, str):
            self._send_json(
                500, {"error": {"message": "reply callback must return str"}}
            )
            return

        body_obj: dict[str, Any] = {
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": answer},
                    "finish_reason": "stop",
                }
            ]
        }
        if not self.server.bare:
            body_obj["id"] = f"chatcmpl-{uuid.uuid4().hex}"
            body_obj["object"] = "chat.completion"
            body_obj["model"] = req_model
        if fault == "wrong":
            body_obj["model"] = f"{req_model}-wrong"

        encoded = json.dumps(
            body_obj, ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")
        if fault == "partial":
            cut = max(1, len(encoded) // 2)
            self._send_bytes(
                200,
                encoded[:cut],
                content_type="application/json",
                declared_length=len(encoded),
            )
            return
        if audit_entry is not None and fault == "":
            answer_digest = _sha256_hex(answer)
            with self.server.lock:
                audit_entry["answerDigest"] = answer_digest
        self._send_bytes(200, encoded, content_type="application/json")


@contextlib.contextmanager
def endpoint(
    reply: Callable[[str], str],
    *,
    bare: bool = False,
    fault: str = "",
    audit: list[dict[str, str]] | None = None,
) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """Run a local 127.0.0.1 ephemeral-port stub and yield (url, received)."""
    if not callable(reply):
        raise TypeError("reply must be callable")
    if not isinstance(fault, str) or fault not in _FAULTS:
        raise ValueError(f"unsupported fault: {fault!r}")
    if audit is not None and not isinstance(audit, list):
        raise TypeError("audit must be a list or None")

    server = _EndpointServer(reply, bare=bool(bare), fault=fault, audit=audit)
    port = server.server_address[1]
    url = server.url
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": _POLL_INTERVAL},
        name=f"offline-wire-{port}",
        daemon=False,
    )
    thread.start()
    try:
        yield (url, server.received)
    finally:
        server.stop_event.set()
        try:
            server.shutdown()
        finally:
            server.abort_active_requests()
            server.server_close()
            thread.join()


def _parse_response(data: Any, expected_model: str) -> dict[str, str]:
    if not isinstance(data, dict):
        raise RuntimeError("response JSON must be an object")
    if data.get("error") is not None:
        raise RuntimeError("upstream returned error payload")
    if "status" in data and data["status"] != "completed":
        raise RuntimeError(
            f"upstream returned non-completed status: {data['status']!r}"
        )
    if "object" in data and data["object"] != "chat.completion":
        raise RuntimeError(f"unexpected response object: {data['object']!r}")

    if "model" in data:
        raw_model = data["model"]
        if not isinstance(raw_model, str) or raw_model != expected_model:
            raise RuntimeError(
                f"model mismatch: expected {expected_model!r}, got {raw_model!r}"
            )
        resp_model = raw_model
    else:
        resp_model = ""

    if "id" in data:
        raw_id = data["id"]
        if not isinstance(raw_id, str) or not raw_id.strip():
            raise RuntimeError("response id must be a non-empty str")
        resp_id = raw_id
    else:
        resp_id = ""

    choices = data.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise RuntimeError("response choices must be a single-item list")
    choice = choices[0]
    if not isinstance(choice, dict):
        raise RuntimeError("response choice must be an object")
    if "delta" in choice:
        raise RuntimeError("streaming delta chunk rejected")
    if "index" in choice:
        index = choice["index"]
        if isinstance(index, bool) or not isinstance(index, int) or index != 0:
            raise RuntimeError(f"unexpected choice index: {index!r}")
    finish_reason = choice.get("finish_reason")
    if finish_reason != "stop":
        raise RuntimeError(f"incomplete finish_reason: {finish_reason!r}")

    message = choice.get("message")
    if not isinstance(message, dict):
        raise RuntimeError("response message must be an object")
    if message.get("role") != "assistant":
        raise RuntimeError(f"unexpected message role: {message.get('role')!r}")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("response content must be a non-empty str")

    return {"answer": content, "model": resp_model, "id": resp_id}


def complete(
    url: str,
    model: str,
    prompt: str,
    *,
    timeout: float = 3,
) -> dict[str, str]:
    """Send a single non-streaming user message directly to 127.0.0.1."""
    port = _parse_port(url)
    if not isinstance(model, str) or not model.strip():
        raise ValueError("model must be a non-empty str")
    if not isinstance(prompt, str):
        raise ValueError("prompt must be a str")
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        raise ValueError("timeout must be a positive finite number")

    req_body = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Content-Length": str(len(req_body)),
        "Connection": "close",
    }

    conn = http.client.HTTPConnection(_HOST, port, timeout=timeout)
    try:
        conn.request("POST", _PATH, body=req_body, headers=headers)
        resp = conn.getresponse()
        if resp.status != 200:
            raise RuntimeError(f"unexpected HTTP status: {resp.status}")

        cl_headers = resp.headers.get_all("Content-Length") or []
        if len(cl_headers) > 1:
            raise RuntimeError("duplicate Content-Length header")
        if cl_headers and resp.headers.get_all("Transfer-Encoding"):
            raise RuntimeError(
                "conflicting Content-Length and Transfer-Encoding headers"
            )
        expected_length: int | None = None
        if cl_headers:
            cl_text = cl_headers[0].strip()
            if not cl_text.isascii() or not cl_text.isdigit():
                raise RuntimeError("invalid Content-Length header")
            expected_length = int(cl_text)
            if expected_length == 0:
                raise RuntimeError("empty response body")

        raw = resp.read()
        if expected_length is not None and len(raw) != expected_length:
            raise RuntimeError(
                f"truncated response body: expected {expected_length}, got {len(raw)}"
            )
    except TimeoutError:
        raise
    except OSError:
        raise
    except http.client.HTTPException as exc:
        raise RuntimeError(f"upstream HTTP error: {exc}") from exc
    finally:
        conn.close()

    if not raw or not raw.strip():
        raise RuntimeError("empty response body")

    try:
        data = _loads_strict(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RuntimeError(f"malformed JSON response: {exc}") from exc

    return _parse_response(data, model)
