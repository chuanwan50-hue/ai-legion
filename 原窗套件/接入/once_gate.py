"""In-memory single-use confirmation ticket container."""

from __future__ import annotations

from dataclasses import dataclass
import hmac
import math
import secrets
import threading

__all__ = ["Gate"]

_TTL_SECONDS: float = 90.0
_SCOPE_FIELDS = (
    "sid",
    "project",
    "turn",
    "source",
    "grant",
    "action",
    "material_sha",
)
_VALID_ACTIONS = frozenset(("send", "read"))


def _validate_plain_str(value: object, field_name: str) -> str:
    """Validate that value is a non-empty plain str without control characters."""
    if type(value) is not str:
        raise TypeError(f"{field_name} must be a plain str")
    if not value or not value.strip():
        raise ValueError(f"{field_name} must be non-empty")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
        raise ValueError(f"{field_name} must not contain control characters")
    return value


def _validate_scope(scope: object) -> tuple[str, ...]:
    """Validate the 7-field scope tuple and allowed action."""
    if type(scope) is not tuple:
        raise TypeError("scope must be a tuple")
    if len(scope) != len(_SCOPE_FIELDS):
        raise ValueError(f"scope must have exactly {len(_SCOPE_FIELDS)} items")

    validated = tuple(
        _validate_plain_str(item, name) for item, name in zip(scope, _SCOPE_FIELDS)
    )
    if validated[5] not in _VALID_ACTIONS:
        raise ValueError("action must be 'send' or 'read'")
    return validated


def _validate_now(now: object) -> float:
    """Validate that now is a finite non-negative int/float timestamp."""
    if type(now) not in (int, float):
        raise TypeError("now must be a finite non-negative int or float")
    try:
        ts = float(now)
    except OverflowError as exc:
        raise ValueError("now is out of finite float range") from exc
    if not math.isfinite(ts) or ts < 0.0:
        raise ValueError("now must be finite and non-negative")
    return ts


@dataclass(frozen=True, repr=False)
class _Ticket:
    scope: tuple[str, ...]
    code: str
    issued_at: float

    def __repr__(self) -> str:
        return "<_Ticket>"


class Gate:
    """Thread-safe in-memory single-use confirmation gate (90s TTL, one ticket per sid).

    Validity window is half-open ``[issued_at, issued_at + 90.0)``: values of ``now``
    before ``issued_at`` (clock rollback) or at/after ``issued_at + 90.0`` (expired)
    fail verification and still consume the matched ``sid`` ticket.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._tickets: dict[str, _Ticket] = {}

    def offer(self, scope: tuple[str, ...], now: float) -> str:
        """Issue an 8-character uppercase hex ticket for scope, replacing any prior ticket for sid."""
        validated_scope = _validate_scope(scope)
        issued_at = _validate_now(now)
        sid = validated_scope[0]
        code = secrets.token_hex(4).upper()

        with self._lock:
            self._tickets[sid] = _Ticket(
                scope=validated_scope,
                code=code,
                issued_at=issued_at,
            )
        return code

    def take(self, scope: tuple[str, ...], code: str, now: float) -> bool:
        """Verify and immediately consume the pending ticket for scope's sid if present."""
        validated_scope = _validate_scope(scope)
        validated_code = _validate_plain_str(code, "code")
        check_now = _validate_now(now)
        sid = validated_scope[0]

        with self._lock:
            ticket = self._tickets.pop(sid, None)

        if ticket is None:
            return False

        scope_ok = ticket.scope == validated_scope
        code_ok = hmac.compare_digest(
            ticket.code.encode("ascii"),
            validated_code.encode("utf-8"),
        )
        time_ok = ticket.issued_at <= check_now < ticket.issued_at + _TTL_SECONDS
        return scope_ok and code_ok and time_ok

    def drop(self, sid: str) -> None:
        """Revoke any pending ticket for sid."""
        validated_sid = _validate_plain_str(sid, "sid")
        with self._lock:
            self._tickets.pop(validated_sid, None)

    def clear(self) -> None:
        """Revoke all pending tickets."""
        with self._lock:
            self._tickets.clear()

    def __repr__(self) -> str:
        with self._lock:
            pending = len(self._tickets)
        return f"<Gate pending={pending}>"
