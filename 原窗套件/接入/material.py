"""Use the original host message for row boundaries, never a flattened hook string."""
from hashlib import sha256
import re


def select_rows(original, submitted, approved):
    error = '原始分行或获准内容无法核实，未交出材料。'
    if not isinstance(original, str) or not isinstance(submitted, str) or not isinstance(approved, dict) or not approved:
        raise ValueError(error)
    normalized = original.replace('\r\n', '\n')
    if '\r' in normalized or submitted not in (original, normalized, normalized.replace('\n', '')):
        raise ValueError(error)
    lines = normalized.split('\n')
    if not lines[0].strip() or normalized.splitlines() != lines:
        raise ValueError(error)
    seen, result = set(), []
    for line in lines[1:]:
        match = re.fullmatch(r'([0-9]{2}) (\S(?:.*\S)?)', line)
        if not match or match[1] in seen or any(ord(c) < 32 for c in line):
            raise ValueError(error)
        key, text = match.groups()
        seen.add(key)
        if key in approved:
            if len(text) > 2000 or sha256(text.encode('utf-8')).hexdigest() != approved[key]:
                raise ValueError(error)
            result.append(dict(id=key, text=text, share=True))
    if not seen.issuperset(approved):
        raise ValueError(error)
    return result
