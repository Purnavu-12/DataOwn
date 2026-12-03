"""Deterministic sensitivity rules for column names, values, free text and file paths.

This is defense in depth, not a guarantee. Sensitive columns keep only counts,
document excerpts are redacted before they leave the sandbox, and everything
that can leave the machine (model batches, ``report.html``) names sources by
alias rather than by file name unless the owner opts in.
"""

from __future__ import annotations

import re

POLICY_VERSION = "privacy-v3"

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
        re.compile(
            r"(first|last|full|given|family|sur)[-_ ]?name|^name$|customer$|patient"
            r"|^(user|login|username|contact|owner|author|manager|client|employee)$"
            r"|(^|[^a-z])(user|login|employee|contact|owner|author|manager|client|display)"
            r"[-_ ]?(name|id)$",
            re.I,
        ),
    ),
    ("address column", re.compile(r"address|street|zip|postal|postcode", re.I)),
    ("birth date column", re.compile(r"\bdob\b|birth", re.I)),
    ("network identifier column", re.compile(r"\bip\b|ip.?addr|mac.?addr", re.I)),
)

_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$")
_PHONE = re.compile(r"^\+?[\d\s().-]{8,}$")
_IPV4 = re.compile(r"^(\d{1,3}\.){3}\d{1,3}$")
_DIGITS = re.compile(r"\D")

# Free-text patterns, applied in this order. Each match becomes "[REDACTED:<kind>]".
_TEXT_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("card", re.compile(r"\b(?:\d[ -]?){13,19}\b")),
    ("ssn", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("phone", re.compile(r"(?<!\w)\+?\d[\d ().-]{7,}\d(?!\w)")),
    ("ip", re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")),
)

# File-name words that usually mean the file is about a person or protected data.
_PATH_WORDS = re.compile(
    r"(?:^|[^a-z])(patient|medical|diagnos\w*|health|salary|salaries|payroll|ssn|passport|"
    r"employee|personnel|hr|cv|resume|tax|bank|statement|confidential|private|secret)"
    r"(?:[^a-z]|$)",
    re.I,
)


def _luhn(number: str) -> bool:
    digits = [int(d) for d in number]
    checksum = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d = d * 2 - 9 if d > 4 else d * 2
        checksum += d
    return checksum % 10 == 0


_DATE_LIKE = re.compile(
    r"^\d{4}-\d{2}-\d{2}([ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?)?([+-]\d{2}:?\d{2}|Z)?$"
)


def value_reason(value: str) -> str | None:
    v = value.strip()
    if _DATE_LIKE.match(v):
        return None  # dates and timestamps are not identifiers, whatever their digits say
    if _EMAIL.match(v):
        return "email values"
    if _IPV4.match(v):
        return "IP address values"
    digits = _DIGITS.sub("", v)
    if 13 <= len(digits) <= 19 and _luhn(digits) and len(digits) >= len(v) * 0.7:
        return "payment card values"
    if _PHONE.match(v) and 10 <= len(digits) <= 15:
        return "phone number values"
    return None


# SQL prefilter for the in-sandbox scan: an "@", an SSN shape, or a run of 8+ digits and separators.
EMBEDDED_PREFILTER = r"@|\d{3}-\d{2}-\d{4}|\d[\d ().-]{7,}\d"
EMBEDDED_REASON = "embedded identifiers in values"


def embedded_reason(value: str) -> str | None:
    """Reason when free text ``value`` holds an email, SSN, Luhn card or phone number.

    Pure digit strings (numeric IDs stored as text) and dates are not free text.
    """
    v = value.strip()
    if v.isdigit() or _DATE_LIKE.match(v):
        return None
    kinds = redact_text(v)[1]
    return f"{EMBEDDED_REASON} ({', '.join(sorted(kinds))})" if kinds else None


def name_reason(column: str) -> str | None:
    for reason, pattern in _NAME_RULES:
        if pattern.search(column):
            return reason
    return None


# Typed numbers and dates are judged by name only: a 13+ digit integer ID passes Luhn by chance.
_VALUE_EXEMPT_TYPES = (
    "DATE",
    "TIME",
    "INTERVAL",
    "TINYINT",
    "SMALLINT",
    "INTEGER",
    "BIGINT",
    "HUGEINT",
    "UTINYINT",
    "USMALLINT",
    "UINTEGER",
    "UBIGINT",
    "UHUGEINT",
    "DOUBLE",
    "FLOAT",
    "REAL",
    "DECIMAL",
)


def classify_column(name: str, samples: list[str], col_type: str = "") -> str | None:
    """Return why a column is sensitive, or ``None``. Any sensitive sample flags it.

    Date and time typed columns are judged by name only.
    """
    reason = name_reason(name)
    if reason:
        return reason
    if col_type.upper().startswith(_VALUE_EXEMPT_TYPES):
        return None
    for s in samples:
        reason = value_reason(s)
        if reason:
            return reason
    return None


def redact_text(text: str) -> tuple[str, dict[str, int]]:
    """Replace emails, card-like numbers, SSNs, phone numbers and IPs. Returns counts."""
    counts: dict[str, int] = {}
    for kind, pattern in _TEXT_RULES:

        def sub(match: re.Match[str], kind: str = kind) -> str:
            digits = _DIGITS.sub("", match.group(0))
            if kind == "card" and not _luhn(digits):
                return match.group(0)
            if kind == "phone" and not 10 <= len(digits) <= 15:
                return match.group(0)  # years, ranges and short numbers are not phones
            counts[kind] = counts.get(kind, 0) + 1
            return f"[REDACTED:{kind}]"

        text = pattern.sub(sub, text)
    return text, counts


def unredacted_kinds(text: str) -> list[str]:
    """Kinds of sensitive data still present in ``text``. Used to check sandbox output."""
    _, counts = redact_text(text)
    return sorted(counts)


def path_reason(path: str) -> str | None:
    """Why a file path itself may reveal personal or protected data, or ``None``."""
    name = path.replace("\\", "/")
    match = _PATH_WORDS.search(name)
    if match:
        return f"file name mentions '{match.group(1).lower()}'"
    for token in re.split(r"[/\s_]+", name):
        stem = token.rsplit(".", 1)[0] if token.count(".") == 1 else token
        if value_reason(stem):
            return "file name contains an identifier"
    if redact_text(name)[1]:
        return "file name contains an identifier"
    return None


def alias_for(index: int) -> str:
    """Stable alias used instead of a file name wherever data may leave the machine."""
    return f"source-{index + 1}"
