import json
import math
from typing import Any, NoReturn

__all__ = ["decode"]

_ALLOWED_TOOLS = frozenset({"beaver_team_guide", "beaver_team_steps"})


class _DuplicateKeyError(Exception):
    pass


class _NonFiniteNumberError(Exception):
    pass


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise _DuplicateKeyError
        obj[key] = value
    return obj


def _parse_finite_float(token: str) -> float:
    value = float(token)
    if not math.isfinite(value):
        raise _NonFiniteNumberError
    return value


def _reject_constant(_token: str) -> NoReturn:
    raise _NonFiniteNumberError


def _decode_utf8(raw: bytes) -> str:
    invalid = False
    text = ""
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        invalid = True
    if invalid:
        raise ValueError("invalid utf-8")
    return text


def _ensure_valid_unicode(value: str) -> None:
    invalid = False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        invalid = True
    if invalid:
        raise ValueError("invalid unicode string")


def _loads_strict(text: str) -> Any:
    error: str | None = None
    data: Any = None
    try:
        data = json.loads(
            text,
            object_pairs_hook=_no_duplicate_keys,
            parse_float=_parse_finite_float,
            parse_constant=_reject_constant,
        )
    except _DuplicateKeyError:
        error = "duplicate json key"
    except _NonFiniteNumberError:
        error = "non-finite json number"
    except (ValueError, RecursionError):
        error = "invalid json"
    if error is not None:
        raise ValueError(error)
    return data


def _parse_id(payload: dict[str, Any]) -> str:
    raw_id = payload.get("id")
    if raw_id is None:
        return ""
    if not isinstance(raw_id, str):
        raise ValueError("invalid response id")
    _ensure_valid_unicode(raw_id)
    return raw_id


def _parse_model(payload: dict[str, Any], expected: str) -> str:
    raw_model = payload.get("model")
    if raw_model is None or raw_model == "":
        return ""
    if not isinstance(raw_model, str):
        raise ValueError("invalid response model")
    if raw_model != expected:
        raise ValueError("model mismatch")
    return raw_model


def _parse_single_choice(payload: dict[str, Any]) -> dict[str, Any]:
    choices = payload.get("choices")
    if not isinstance(choices, list) or len(choices) != 1:
        raise ValueError("expected single choice")
    choice = choices[0]
    if not isinstance(choice, dict):
        raise ValueError("invalid choice")
    if "delta" in choice:
        raise ValueError("streaming chunk not supported")
    if choice.get("error") is not None:
        raise ValueError("choice contains error")
    if "index" in choice:
        index = choice["index"]
        if type(index) is not int or index != 0:
            raise ValueError("invalid choice index")
    return choice


def _parse_stop_message(raw_message: dict[str, Any]) -> dict[str, Any]:
    tool_calls = raw_message.get("tool_calls")
    if tool_calls is not None:
        if not isinstance(tool_calls, list):
            raise ValueError("invalid tool_calls")
        if tool_calls:
            raise ValueError("unexpected tool_calls")

    content = raw_message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise ValueError("empty message content")
    _ensure_valid_unicode(content)
    return {"role": "assistant", "content": content}


def _parse_tool_message(raw_message: dict[str, Any]) -> dict[str, Any]:
    tool_calls = raw_message.get("tool_calls")
    if not isinstance(tool_calls, list) or len(tool_calls) != 1:
        raise ValueError("expected single tool call")

    call = tool_calls[0]
    if not isinstance(call, dict):
        raise ValueError("invalid tool call")
    if "index" in call:
        index = call["index"]
        if type(index) is not int or index != 0:
            raise ValueError("invalid tool call index")

    call_id = call.get("id")
    if not isinstance(call_id, str) or not call_id.strip():
        raise ValueError("invalid tool call id")
    _ensure_valid_unicode(call_id)

    call_type = call.get("type")
    if call_type != "function":
        raise ValueError("unsupported tool call type")

    function = call.get("function")
    if not isinstance(function, dict):
        raise ValueError("invalid tool function")

    name = function.get("name")
    if not isinstance(name, str) or name not in _ALLOWED_TOOLS:
        raise ValueError("unsupported tool name")

    arguments = function.get("arguments")
    if not isinstance(arguments, str):
        raise ValueError("invalid tool arguments")
    _ensure_valid_unicode(arguments)
    if not isinstance(_loads_strict(arguments), dict):
        raise ValueError("tool arguments must be a json object")

    message: dict[str, Any] = {"role": "assistant"}
    content = raw_message.get("content")
    if content is not None:
        if not isinstance(content, str):
            raise ValueError("invalid message content")
        if content.strip():
            _ensure_valid_unicode(content)
            message["content"] = content

    message["tool_calls"] = [
        {
            "id": call_id,
            "type": call_type,
            "function": {
                "name": name,
                "arguments": arguments,
            },
        }
    ]
    return message


def decode(raw: bytes, model: str, *, tools: bool) -> dict:
    if not isinstance(raw, bytes):
        raise ValueError("invalid raw payload")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("invalid model argument")
    _ensure_valid_unicode(model)
    if not isinstance(tools, bool):
        raise ValueError("invalid tools flag")

    payload = _loads_strict(_decode_utf8(raw))
    if not isinstance(payload, dict):
        raise ValueError("response must be a json object")

    if payload.get("error") is not None:
        raise ValueError("response contains error")

    if "object" in payload and payload["object"] != "chat.completion":
        raise ValueError("unsupported response object")

    resp_id = _parse_id(payload)
    resp_model = _parse_model(payload, model)
    choice = _parse_single_choice(payload)

    finish_reason = choice.get("finish_reason")
    if not isinstance(finish_reason, str) or finish_reason not in {"stop", "tool_calls"}:
        raise ValueError("unsupported finish reason")

    raw_message = choice.get("message")
    if not isinstance(raw_message, dict):
        raise ValueError("invalid message")
    if raw_message.get("role") != "assistant":
        raise ValueError("invalid message role")

    refusal = raw_message.get("refusal")
    if refusal is not None:
        if not isinstance(refusal, str):
            raise ValueError("invalid refusal")
        if refusal:
            raise ValueError("response refused")

    if raw_message.get("function_call") is not None:
        raise ValueError("unsupported function call")

    if finish_reason == "stop":
        message = _parse_stop_message(raw_message)
    else:
        if not tools:
            raise ValueError("tool_calls not allowed")
        message = _parse_tool_message(raw_message)

    return {"id": resp_id, "model": resp_model, "message": message}
