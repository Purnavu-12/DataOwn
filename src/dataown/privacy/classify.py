"""Deterministic sensitivity rules for column names and sample values.

This is defense in depth, not a guarantee: anything classified sensitive keeps
only its counts, and everything that leaves DataOwn for a model refers to
sources by alias rather than by file name (see ``alias_for``).
"""

from __future__ import annotations

import re

POLICY_VERSION = "privacy-v1"

_NAME_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email column", re.compile(r"e[-_ ]?mail", re.I)),
    ("phone column", re.compile(r"phone|mobile|\bcell\b|\btel\b", re.I)),
    (
        "government id column",
        re.compile(r"\bssn\b|social.?sec|passport|national.?id|aadhaa?r|\bpan\b|tax.?id", re.I),
    ),
    ("payment column", re.compile(r"card|\biban\b|account.?(no|num)|routing|\bcvv\b", re.I)),
    ("credential column", re.compile(r"pass(word|wd)?\b|secret|token|api.?key", re.I)),
    (
        "person name column",
        re.compile(r"(first|last|full|given|family|sur)[-_ ]?name|^name$|customer$|patient", re.I),
    ),
    ("address column", re.compile(r"address|street|zip|postal|postcode", re.I)),
    ("birth date column", re.compile(r"\bdob\b|birth", re.I)),
    ("network identifier column", re.compile(r"\bip\b|ip.?addr|mac.?addr", re.I)),
)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_PHONE = re.compile(r"^\+?[\d\s().-]{8,}$")
_IPV4 = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
_DIGITS = re.compile(r"\D")


def _luhn(number: str) -> bool:
    digits = [int(d) for d in number]
    checksum = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        checksum += d
    return checksum % 10 == 0


def value_reason(value: str) -> str | None:
    v = value.strip()
    if _EMAIL.match(v):
        return "email values"
    if _IPV4.match(v):
        return "IP address values"
    digits = _DIGITS.sub("", v)
    if 13 <= len(digits) <= 19 and _luhn(digits) and len(digits) >= len(v) * 0.7:
        return "payment card values"
    if _PHONE.match(v) and 8 <= len(digits) <= 15:
        return "phone number values"
    return None


def name_reason(column: str) -> str | None:
    for reason, pattern in _NAME_RULES:
        if pattern.search(column):
            return reason
    return None


def classify_column(name: str, samples: list[str]) -> str | None:
    """Return why a column is sensitive, or ``None``. Any sensitive sample flags it."""
    reason = name_reason(name)
    if reason:
        return reason
    for s in samples:
        reason = value_reason(s)
        if reason:
            return reason
    return None


def alias_for(index: int) -> str:
    """Stable alias used instead of a file name wherever data may reach a model."""
    return f"source-{index + 1}"
