"""Masks secrets. `hide_secrets` runs on what goes to a model, `hide_for_log` also hides personal details."""

from __future__ import annotations

import re

_SECRET = [
    ("key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)),
    ("key", re.compile(r"\b(?:sk|pk|rk)-[A-Za-z0-9_-]{16,}")),
    ("key", re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")),
    ("key", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|AIza[A-Za-z0-9_-]{30,})")),
    ("token", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*")),
    ("id number", re.compile(r"(?<!\d)\d{6}\s?-\s?[1-8]\d{6}(?!\d)")),
]
_LABELLED = re.compile(
    r"((?:비밀번호|암호|패스워드|인증번호|인증 ?코드|password|passwd|passcode|api[ _-]?key|secret|otp)\s*(?:[:=]|은|는|is)\s*)(\S+)", re.I)
_CARD = re.compile(r"(?<![\d-])\d(?:[ -]?\d){12,18}(?![\d-])")
_PERSONAL = [
    ("mail", re.compile(r"[A-Za-z0-9_.+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")),
    ("phone", re.compile(r"(?<!\d)(?:\+82[- ]?|0)1[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)")),
    ("number", re.compile(r"(?<!\d)\d(?:[ -]?\d){9,18}(?!\d)")),
]


def _luhn(digits: str) -> bool:
    total = 0
    for i, d in enumerate(reversed(digits)):
        n = int(d)
        if i % 2:
            n = n * 2 - 9 if n > 4 else n * 2
        total += n
    return total % 10 == 0


def hide_secrets(text: str) -> str:
    for label, pattern in _SECRET:
        text = pattern.sub(f"[{label} hidden]", text)
    text = _LABELLED.sub(lambda m: m.group(1) + "[secret hidden]", text)
    return _CARD.sub(lambda m: "[card hidden]" if _luhn(re.sub(r"\D", "", m.group())) else m.group(), text)


def has_secret(text: str) -> bool:
    return hide_secrets(text) != text


def hide_for_log(value: object) -> object:
    """Mask every string inside a value, whatever its shape."""
    if isinstance(value, str):
        value = hide_secrets(value)
        for label, pattern in _PERSONAL:
            value = pattern.sub(f"[{label} hidden]", value)
        return value
    if isinstance(value, dict):
        return {k: hide_for_log(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [hide_for_log(v) for v in value]
    return value
