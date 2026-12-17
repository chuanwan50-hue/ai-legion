from typing import Any

def clean_suggestion(answer,rows):
    # 只在首行建议恰好引用整条已核公开字段时去掉字段名，不动原件、依据或查件。
    if not isinstance(answer,str) or len(rows)!=2:return answer
    source=rows[0]['text']
    first,sep,rest=answer.partition('\n')
    if not source.startswith('公开说明：') or not first.startswith('建议改稿'):return answer
    return first.replace('“'+source+'”','“'+source.removeprefix('公开说明：')+'”',1)+sep+rest

_META_TYPES = frozenset({"step-start", "step-finish", "reasoning"})


def final_text(
    ms: dict[str, dict[str, Any]],
    parts: list[tuple[str, dict[str, Any]]] | tuple[tuple[str, dict[str, Any]], ...],
    turn: str,
    model: str,
) -> str:
    """Validate and return the sole visible final assistant reply for a user turn."""
    if not isinstance(ms, dict):
        raise ValueError("invalid messages")
    if not isinstance(parts, (list, tuple)):
        raise ValueError("invalid parts")
    if not isinstance(turn, str) or not turn:
        raise ValueError("invalid turn id")
    if not isinstance(model, str) or not model:
        raise ValueError("invalid model")

    in_turn = False
    seen_turn = False
    assistants: list[tuple[str, dict[str, Any]]] = []
    for mid, msg in ms.items():
        if not in_turn:
            if mid == turn:
                if not isinstance(msg, dict) or msg.get("role") != "user":
                    raise ValueError("invalid turn message")
                in_turn = True
                seen_turn = True
            elif (
                isinstance(msg, dict)
                and msg.get("role") == "assistant"
                and msg.get("parentID") == turn
            ):
                raise ValueError("stray turn assistant")
            continue
        if not isinstance(msg, dict):
            raise ValueError("invalid message")
        role = msg.get("role")
        if role == "user":
            in_turn = False
        elif role == "assistant":
            if not isinstance(mid, str) or not mid:
                raise ValueError("invalid assistant id")
            assistants.append((mid, msg))

    if not seen_turn:
        raise ValueError("missing turn")

    stops = [item for item in assistants if item[1].get("finish") == "stop"]
    if len(stops) != 1:
        raise ValueError("missing stop" if not stops else "multiple stops")

    target_id, target = stops[0]
    if target_id != assistants[-1][0]:
        raise ValueError("stop is not last assistant")
    if target.get("parentID") != turn:
        raise ValueError("wrong parent")
    if target.get("agent") != "build":
        raise ValueError("wrong agent")
    if target.get("error") is not None:
        raise ValueError("assistant error")

    time_info = target.get("time")
    completed = time_info.get("completed") if isinstance(time_info, dict) else None
    if not isinstance(completed, int) or isinstance(completed, bool) or completed <= 0:
        raise ValueError("incomplete assistant")

    provider_id = target.get("providerID")
    model_id = target.get("modelID")
    if (
        not isinstance(provider_id, str)
        or not provider_id
        or "/" in provider_id
        or not isinstance(model_id, str)
        or not model_id
        or f"{provider_id}/{model_id}" != model
    ):
        raise ValueError("wrong model")

    result: str | None = None
    for entry in parts:
        if not isinstance(entry, (tuple, list)) or len(entry) != 2:
            raise ValueError("invalid part entry")
        mid, part = entry
        if not isinstance(mid, str) or mid != target_id:
            continue
        if not isinstance(part, dict):
            raise ValueError("invalid part")
        ptype = part.get("type")
        if ptype in _META_TYPES:
            continue
        if ptype != "text":
            raise ValueError("disallowed part type")
        if part.get("ignored") is not None and part.get("ignored") is not False:
            raise ValueError("ignored text")
        if part.get("synthetic") is not None and part.get("synthetic") is not False:
            raise ValueError("synthetic text")
        text = part.get("text")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("empty text")
        if result is not None:
            raise ValueError("multiple text parts")
        result = text

    if result is None:
        raise ValueError("missing text")
    return result
