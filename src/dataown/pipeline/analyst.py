"""Batch analysts. Each sees one batch and hands back findings that cite its packets.

``analyze_batch`` is the deterministic analyst and needs no model. Its checks:

- tables: size; columns that are mostly empty; sensitive columns; likely identifiers;
  dominant values; numeric range; outliers outside the 1.5 x IQR fences; skew;
- time: months missing between the first and last month; a last month far below the
  median month (often a partial month or a pipeline gap);
- correlations: column pairs with |r| >= 0.8;
- documents: size; identifiers found and redacted; little or no extractable text.

External analyses (coding-agent sub-agents, or a local model) go through
``validate_external`` and must cite only packets of the batch they were given.
"""

from __future__ import annotations

import hashlib
from statistics import median
from typing import Any

from dataown.domain.canonical import canonical_json
from dataown.domain.models import Confidence, Finding
from dataown.pipeline.packets import (
    EXACT_DUPLICATE_MAX_CELLS,
    EXACT_DUPLICATE_MAX_ROWS,
    Batch,
)

ANALYST = "deterministic-v6"
NULL_RATE_WARN = 0.2
DOMINANT_SHARE = 0.5
OUTLIER_SHARE = 0.01
STRONG_R = 0.8
MIN_ROWS_FOR_CORRELATION = 10
MIN_ROWS_FOR_IDENTIFIER = 20
MIN_ROWS_FOR_SKEW = 30
MAX_INFO_PER_TABLE = 20
ID_HINT = ("id", "key", "code", "sku", "uuid", "guid", "number", "no", "ref")
MAX_CLAIM_CHARS = 500
MAX_FINDINGS_PER_BATCH = 20


def finding_id(claim: str, evidence: tuple[str, ...]) -> str:
    raw = canonical_json({"claim": claim, "evidence": sorted(evidence)})
    return "fnd:" + hashlib.sha256(raw).hexdigest()[:16]


def _finding(claim: str, confidence: Confidence, severity: int, pid: str) -> Finding:
    return Finding(
        id=finding_id(claim, (pid,)),
        claim=claim,
        confidence=confidence,
        severity=severity,
        evidence=(pid,),
        analyst=ANALYST,
    )


def _shown(value: object) -> str:
    text = str(value).replace("\n", " ").strip()
    return text if len(text) <= 40 else text[:39] + "\u2026"


def _bound(value: object) -> str:
    number = _float(value)
    return _fmt(number) if number is not None else str(value)


def _fmt(x: float) -> str:
    """Readable numbers: 48,250 not 4.825e+04; 0.0123 stays precise."""
    if abs(x) >= 1000:
        return f"{x:,.0f}"
    if x == int(x):
        return f"{int(x)}"
    return f"{x:.4g}"


def _months_between(first: str, last: str) -> int:
    y1, m1 = map(int, first.split("-"))
    y2, m2 = map(int, last.split("-"))
    return (y2 - y1) * 12 + (m2 - m1) + 1


def _float(text: object) -> float | None:
    try:
        return float(str(text))
    except (TypeError, ValueError):
        return None


def _identifier(d: dict[str, Any], col: str, non_null: int, nulls: int) -> bool:
    """Distinct in every row of a non-trivial table, and not a measurement or a date."""
    if nulls or non_null < MIN_ROWS_FOR_IDENTIFIER or d["distinct"] < non_null or d.get("monthly"):
        return False
    if str(d.get("type", "")).upper().startswith(("DOUBLE", "FLOAT", "DECIMAL", "REAL")):
        return False
    words = [w for w in col.lower().replace("-", "_").split("_") if w]
    return (
        d.get("quantiles") is None or any(w in ID_HINT for w in words) or col.lower().endswith("id")
    )


def _column(d: dict[str, Any], pid: str) -> list[Finding]:
    out: list[Finding] = []
    M, INF = Confidence.MEASURED, Confidence.INFERRED
    rows, nulls, col, src = d["rows"], d["nulls"], d["column"], d["source"]
    name = f"{src}.{col}"
    non_null = rows - nulls
    if rows and nulls / rows >= NULL_RATE_WARN:
        out.append(
            _finding(f"{name} is {nulls / rows:.0%} empty ({nulls:,} of {rows:,} rows).", M, 2, pid)
        )
    if "sensitive" in d:
        out.append(
            _finding(
                f"{name} looks sensitive ({d['sensitive']}); its values were withheld.", INF, 1, pid
            )
        )
        return out
    identifier = _identifier(d, col, non_null, nulls)
    if identifier:
        out.append(
            _finding(
                f"{name} has a distinct value in every row; it is likely an identifier.",
                INF,
                0,
                pid,
            )
        )
    top = d.get("top") or []
    constant = (
        d.get("distinct_exact") is not False and non_null >= 2 and d["distinct"] == 1 and bool(top)
    )
    if constant:
        shown = _shown(top[0][0])
        if nulls == 0:
            claim = f"{name} is constant: all {rows:,} rows are '{shown}'."
        else:
            claim = (
                f"{name} has only one filled value, '{shown}', and is empty in"
                f" {nulls:,} of {rows:,} rows."
            )
        out.append(_finding(claim, M, 1, pid))
    if (
        not constant
        and top
        and non_null >= 4
        and top[0][1] / non_null >= DOMINANT_SHARE
        and d["distinct"] > 1
    ):
        out.append(
            _finding(
                f"{name}: '{top[0][0]}' accounts for {top[0][1] / non_null:.0%}"
                " of non-empty values.",
                M,
                1,
                pid,
            )
        )
    q = d.get("quantiles")
    if d.get("mean") is not None and not identifier and d["min"] != d["max"]:
        median_txt = f", median {_fmt(q[1])}" if q else ""
        lo_txt = _bound(d["min"]) if q else str(d["min"])
        hi_txt = _bound(d["max"]) if q else str(d["max"])
        out.append(
            _finding(
                f"{name} ranges from {lo_txt} to {hi_txt} (mean {_fmt(d['mean'])}{median_txt}).",
                M,
                0,
                pid,
            )
        )
    if q and d.get("outliers") and not identifier:
        n = d["outliers"]
        iqr = q[2] - q[0]
        hi, lo = _float(d.get("max")), _float(d.get("min"))
        extreme = iqr > 0 and (
            (hi is not None and hi > q[2] + 3 * iqr) or (lo is not None and lo < q[0] - 3 * iqr)
        )
        if extreme or n >= 3 or n / max(non_null, 1) >= OUTLIER_SHARE:
            peak = (
                f"; the most extreme is {_fmt(hi)}"
                if extreme and hi is not None and hi > q[2] + 3 * iqr
                else ""
            )
            share = n / max(non_null, 1)
            share_txt = "<0.1%" if share < 0.001 else f"{share:.1%}"
            low = q[0] - 1.5 * iqr
            if lo is not None and lo >= low:
                low = lo  # no value sits below the lower fence; show the real floor
            out.append(
                _finding(
                    f"{name} has {n:,} value(s) ({share_txt}) outside the typical range"
                    f" [{_fmt(low)}, {_fmt(q[2] + 1.5 * iqr)}]{peak}.",
                    M,
                    2 if extreme or n >= 3 else 1,
                    pid,
                )
            )
    sd = d.get("stddev")
    if (
        rows >= MIN_ROWS_FOR_SKEW
        and q
        and sd
        and d.get("mean") is not None
        and abs(d["mean"] - q[1]) > 0.5 * sd
    ):
        side = "right" if d["mean"] > q[1] else "left"
        out.append(
            _finding(
                f"{name} is {side}-skewed: mean {_fmt(d['mean'])} vs median {_fmt(q[1])}.",
                M,
                1,
                pid,
            )
        )
    months = d.get("monthly") or []
    if len(months) >= 2:
        span = _months_between(months[0][0], months[-1][0])
        missing = span - len(months)
        if missing > 0:
            out.append(
                _finding(
                    f"{name} has no rows in {missing} of {span} months between"
                    f" {months[0][0]} and {months[-1][0]}.",
                    M,
                    2,
                    pid,
                )
            )
        if len(months) >= 4:
            typical = median(c for _, c in months[:-1])
            last_month, last = months[-1]
            if typical and last < 0.5 * typical:
                out.append(
                    _finding(
                        f"{name}: {last_month} has {last:,} rows, under half the"
                        f" typical month ({_fmt(typical)}); it may be incomplete.",
                        INF,
                        1,
                        pid,
                    )
                )
    return out


def _document(d: dict[str, Any], pid: str) -> list[Finding]:
    out = []
    pages = d.get("pages")
    size = f"{pages} pages, " if pages else ""
    out.append(
        _finding(
            f"{d['source']} ({d['format']}) has {size}{d['words']:,} words in"
            f" {d['sections']} section(s).",
            Confidence.EXTRACTED,
            0,
            pid,
        )
    )
    redacted = sum(d.get("redactions", {}).values())
    if redacted:
        kinds = ", ".join(f"{n} {k}" for k, n in sorted(d["redactions"].items()))
        out.append(
            _finding(
                f"{d['source']} contains personal identifiers ({kinds}); they were redacted.",
                Confidence.MEASURED,
                1,
                pid,
            )
        )
    if pages and d["words"] < 20 * pages:
        out.append(
            _finding(
                f"{d['source']} has little extractable text ({d['words']} words over"
                f" {pages} pages); it may be scanned. OCR is not supported.",
                Confidence.INFERRED,
                2,
                pid,
            )
        )
    return out


def analyze_batch(batch: Batch) -> list[Finding]:
    findings: list[Finding] = []
    for p in batch.packets:
        d: dict[str, Any] = p.payload
        kind = d["kind"]
        if kind == "table":
            findings.append(
                _finding(
                    f"{d['source']} ({d['format']}) has {d['rows']:,} rows"
                    f" and {d['columns']} columns.",
                    Confidence.MEASURED,
                    0,
                    p.id,
                )
            )
            if d.get("encoding"):
                findings.append(
                    _finding(
                        f"{d['source']} is not valid UTF-8; it was read as {d['encoding']}."
                        " Accented characters are wrong if that guess is.",
                        Confidence.INFERRED,
                        1,
                        p.id,
                    )
                )
            if d.get("columns_truncated"):
                findings.append(
                    _finding(
                        f"{d['source']} has {d['columns']:,} columns; {d['columns_truncated']:,}"
                        " were not profiled (profiling stops after the first"
                        f" {d['columns'] - d['columns_truncated']:,}).",
                        Confidence.MEASURED,
                        2,
                        p.id,
                    )
                )
            if d.get("skipped_rows"):
                findings.append(
                    _finding(
                        f"{d['source']} has {d['skipped_rows']:,} line(s) that are not JSON"
                        " objects; they were skipped and are not in the row count.",
                        Confidence.MEASURED,
                        2,
                        p.id,
                    )
                )
            if d.get("decimal_comma"):
                cols = ", ".join(f"{d['source']}.{c}" for c in d["decimal_comma"][:5])
                findings.append(
                    _finding(
                        f"{cols} hold numbers written with a decimal comma (such as 1,5);"
                        " they were read as numbers.",
                        Confidence.INFERRED,
                        1,
                        p.id,
                    )
                )
            if d.get("header_looks_like_data"):
                findings.append(
                    _finding(
                        f"{d['source']}: the first row looks like data, not headers; columns are"
                        " named column-1, column-2 and so on.",
                        Confidence.INFERRED,
                        1,
                        p.id,
                    )
                )
            if d.get("ragged_rows"):
                findings.append(
                    _finding(
                        f"{d['source']} has {d['ragged_rows']:,} row(s) with a different number"
                        " of fields than the header; missing cells were left empty.",
                        Confidence.MEASURED,
                        2,
                        p.id,
                    )
                )
            extra = d.get("duplicate_extra_rows")
            rows = int(d["rows"])
            if isinstance(extra, int) and not isinstance(extra, bool) and rows >= 2:
                if extra == 0:
                    findings.append(
                        _finding(
                            f"{d['source']} has no repeated rows ({rows:,} distinct records).",
                            Confidence.MEASURED,
                            0,
                            p.id,
                        )
                    )
                else:
                    share = extra / rows
                    share_txt = "<0.1%" if share < 0.001 else f"{share:.1%}"
                    findings.append(
                        _finding(
                            f"{d['source']} repeats itself: {extra:,} row(s) ({share_txt}) are"
                            " copies of an earlier row. Totals that assume one row per record"
                            " will be high.",
                            Confidence.MEASURED,
                            2 if share >= 0.01 or extra >= 3 else 1,
                            p.id,
                        )
                    )
            elif d.get("duplicates_unchecked"):
                findings.append(
                    _finding(
                        f"{d['source']} was not checked for repeated rows. The exact check"
                        f" stops at {EXACT_DUPLICATE_MAX_ROWS:,} rows or"
                        f" {EXACT_DUPLICATE_MAX_CELLS:,} cells, whichever comes first.",
                        Confidence.INFERRED,
                        1,
                        p.id,
                    )
                )
        elif kind == "column":
            findings += _column(d, p.id)
        elif kind == "correlations":
            if d.get("rows", 0) < MIN_ROWS_FOR_CORRELATION:
                continue  # r on a handful of rows says little
            for a, b, r in d["pairs"]:
                if abs(r) >= STRONG_R:
                    direction = "rise together" if r > 0 else "move in opposite directions"
                    findings.append(
                        _finding(
                            f"{d['source']}.{a} and {d['source']}.{b} {direction}"
                            f" (r = {r:.2f}, n = {int(d['rows']):,})."
                            " This is an association, not a cause.",
                            Confidence.MEASURED,
                            1,
                            p.id,
                        )
                    )
        elif kind == "document":
            findings += _document(d, p.id)
    return findings


def compact_findings(
    per_batch: list[tuple[Batch, list[Finding]]],
) -> tuple[list[list[Finding]], list[tuple[str, ...]]]:
    """Keep at most MAX_INFO_PER_TABLE column info findings per table; fold the rest.

    Only severity-0 findings of the deterministic analyst that cite a column packet are
    foldable; warnings and everything else always pass. Each table gets one roll-up
    finding, placed in the batch where its first fold happened. It cites every folded
    packet, so the second result lists, per batch, the cited packets outside that batch;
    the caller adds them as children of that batch so lineage edges still exist.
    """
    kind = {p.id: p.payload["kind"] for b, _ in per_batch for p in b.packets}
    source = {p.id: str(p.payload["source"]) for b, _ in per_batch for p in b.packets}
    kept: dict[str, int] = {}
    folded: dict[str, list[Finding]] = {}
    home: dict[str, int] = {}
    out: list[list[Finding]] = []
    for i, (_, found) in enumerate(per_batch):
        keep: list[Finding] = []
        for f in found:
            pid = f.evidence[0]
            if f.severity or f.analyst != ANALYST or kind.get(pid) != "column":
                keep.append(f)
            elif kept.get(source[pid], 0) < MAX_INFO_PER_TABLE:
                kept[source[pid]] = kept.get(source[pid], 0) + 1
                keep.append(f)
            else:
                folded.setdefault(source[pid], []).append(f)
                home.setdefault(source[pid], i)
        out.append(keep)
    extra: list[list[str]] = [[] for _ in per_batch]
    for src, fs in sorted(folded.items()):
        evidence = tuple(sorted({e for f in fs for e in f.evidence}))
        claim = (
            f"{src}: {len(fs):,} more routine facts (ranges and identifiers) on"
            f" {len(evidence):,} column(s) were folded into this note; they are in the"
            " evidence packets."
        )
        i = home[src]
        out[i].append(
            Finding(
                id=finding_id(claim, evidence),
                claim=claim,
                confidence=Confidence.MEASURED,
                severity=0,
                evidence=evidence,
                analyst=ANALYST,
            )
        )
        inside = {p.id for p in per_batch[i][0].packets}
        extra[i] += [e for e in evidence if e not in inside]
    return out, [tuple(e) for e in extra]


def validate_external(
    batch: Batch, raw: list[dict[str, Any]], analyst: str
) -> tuple[list[Finding], list[str]]:
    """Accept only well-formed findings that cite packets from this batch."""
    allowed = {p.id for p in batch.packets}
    accepted: list[Finding] = []
    problems: list[str] = []
    if len(raw) > MAX_FINDINGS_PER_BATCH:
        problems.append(f"too many findings ({len(raw)} > {MAX_FINDINGS_PER_BATCH})")
        raw = raw[:MAX_FINDINGS_PER_BATCH]
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            problems.append(f"finding {i}: not an object")
            continue
        claim = str(item.get("claim", "")).strip()
        evidence = tuple(str(e) for e in item.get("evidence") or ())
        if not claim or len(claim) > MAX_CLAIM_CHARS:
            problems.append(f"finding {i}: claim missing or longer than {MAX_CLAIM_CHARS} chars")
            continue
        if not evidence or not set(evidence) <= allowed:
            problems.append(f"finding {i}: evidence must cite packets of batch {batch.id}")
            continue
        severity = item.get("severity", 1)
        if not isinstance(severity, int) or isinstance(severity, bool) or not 0 <= severity <= 3:
            problems.append(f"finding {i}: severity must be an integer 0-3")
            continue
        # Model output is never MEASURED: only deterministic code measures.
        level = (
            Confidence.AMBIGUOUS if item.get("confidence") == "AMBIGUOUS" else Confidence.INFERRED
        )
        accepted.append(
            Finding(
                id=finding_id(claim, evidence),
                claim=claim,
                confidence=level,
                severity=severity,
                evidence=evidence,
                analyst=analyst,
            )
        )
    return accepted, problems
