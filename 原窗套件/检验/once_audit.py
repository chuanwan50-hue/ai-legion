"""Pure audit validators for single-use authorization traces and state snapshots."""

_MODE_SEQUENCES = {
    "send": ("offer", "approve", "guide", "run", "accept", "deliver"),
    "read": ("offer", "approve", "read"),
    "deny": ("offer", "deny"),
    "stop": ("offer", "stop"),
}

_SNAPSHOT_KEYS = frozenset(("jobs", "flows", "tickets", "grant", "wire"))
_HEX_LOWER = frozenset("0123456789abcdef")
_HEX_LEN = 64


def check(events, mode):
    """Return True if events is an exact plain list of str matching mode; else raise ValueError."""
    if type(mode) is not str:
        raise ValueError("mode must be a plain str")
    if mode not in _MODE_SEQUENCES:
        raise ValueError(f"unsupported mode: {mode!r}")
    if type(events) is not list:
        raise ValueError("events must be a plain list")

    expected = _MODE_SEQUENCES[mode]
    if len(events) != len(expected):
        raise ValueError(
            f"unexpected event count for {mode}: expected {len(expected)}, got {len(events)}"
        )

    for idx, (actual, want) in enumerate(zip(events, expected)):
        if type(actual) is not str:
            raise ValueError(f"event at index {idx} must be a plain str")
        if actual != want:
            raise ValueError(
                f"unexpected event at index {idx} for {mode}: expected {want!r}, got {actual!r}"
            )
    return True


def _validate_snapshot(snapshot, label):
    if type(snapshot) is not dict:
        raise ValueError(f"{label} must be a plain dict")

    for k, v in snapshot.items():
        if type(k) is not str:
            raise ValueError(f"{label} keys must be plain str")
        if type(v) is not str:
            raise ValueError(f"{label}[{k!r}] must be a plain str")
        if len(v) != _HEX_LEN or not all(ch in _HEX_LOWER for ch in v):
            raise ValueError(f"{label}[{k!r}] must be a 64-char lowercase hex str")

    if snapshot.keys() != _SNAPSHOT_KEYS:
        raise ValueError(f"{label} keys must match {sorted(_SNAPSHOT_KEYS)}")


def unchanged(before, after):
    """Return True if before and after are valid plain-dict snapshots with identical hashes."""
    _validate_snapshot(before, "before")
    _validate_snapshot(after, "after")

    for key in _SNAPSHOT_KEYS:
        if before[key] != after[key]:
            raise ValueError(f"snapshot changed for key {key!r}")
    return True
