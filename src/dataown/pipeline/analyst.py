"""Batch analysts. Each sees one batch and hands back findings that cite its packets.

``DeterministicAnalyst`` is the default and needs no model. External analyses
(coding-agent sub-agents over MCP) go through ``validate_external`` and must cite
only packets of the batch they were given.
"""

from __future__ import annotations

import hashlib
from typing import Any

from dataown.domain.canonical import canonical_json
from dataown.domain.models import Confidence, Finding
from dataown.pipeline.packets import Batch

ANALYST = "deterministic-v1"
NULL_RATE_WARN = 0.2
DOMINANT_SHARE = 0.5
MAX_CLAIM_CHARS = 500
MAX_FINDINGS_PER_BATCH = 20


def finding_id(claim: str, evidence: tuple[str, ...]) -> str:
    raw = canonical_json({"claim": claim, "evidence": sorted(evidence)})
    return "fnd:" + hashlib.sha256(raw).hexdigest()[:16]


def _finding(
    claim: str, confidence: Confidence, severity: int, pid: str, analyst: str = ANALYST
) -> Finding:
    return Finding(
        id=finding_id(claim, (pid,)),
        claim=claim,
        confidence=confidence,
        severity=severity,
        evidence=(pid,),
        analyst=analyst,
    )


def analyze_batch(batch: Batch) -> list[Finding]:
    findings: list[Finding] = []
    for p in batch.packets:
        d: dict[str, Any] = p.payload
        if d["kind"] == "source":
            findings.append(
                _finding(
                    f"{d['source']} ({d['format']}) has {d['rows']:,} rows"
                    f" and {d['columns']} columns.",
                    Confidence.MEASURED,
                    0,
                    p.id,
                )
            )
            continue
        rows, nulls, col, src = d["rows"], d["nulls"], d["column"], d["source"]
        non_null = rows - nulls
        if rows and nulls / rows >= NULL_RATE_WARN:
            findings.append(
                _finding(
                    f"{src}.{col} is {nulls / rows:.0%} empty ({nulls:,} of {rows:,} rows).",
                    Confidence.MEASURED,
                    2,
                    p.id,
                )
            )
        if "sensitive" in d:
            findings.append(
                _finding(
                    f"{src}.{col} looks sensitive ({d['sensitive']}); its values were withheld.",
                    Confidence.INFERRED,
                    1,
                    p.id,
                )
            )
            continue
        if non_null >= 2 and d["distinct"] >= non_null and nulls == 0:
            findings.append(
                _finding(
                    f"{src}.{col} has a distinct value in every row; it is likely an identifier.",
                    Confidence.INFERRED,
                    0,
                    p.id,
                )
            )
        top = d.get("top") or []
        if top and non_null >= 4 and top[0][1] / non_null >= DOMINANT_SHARE and d["distinct"] > 1:
            findings.append(
                _finding(
                    f"{src}.{col}: '{top[0][0]}' accounts for {top[0][1] / non_null:.0%}"
                    f" of non-empty values.",
                    Confidence.MEASURED,
                    1,
                    p.id,
                )
            )
        if d.get("mean") is not None:
            findings.append(
                _finding(
                    f"{src}.{col} ranges from {d['min']} to {d['max']} (mean {d['mean']:.4g}).",
                    Confidence.MEASURED,
                    0,
                    p.id,
                )
            )
    return findings


def validate_external(
    batch: Batch,
    raw: list[dict[str, Any]],
    analyst: str,
) -> tuple[list[Finding], list[str]]:
    """Accept only well-formed findings that cite packets from this batch."""
    allowed = {p.id for p in batch.packets}
    accepted: list[Finding] = []
    problems: list[str] = []
    if len(raw) > MAX_FINDINGS_PER_BATCH:
        problems.append(f"too many findings ({len(raw)} > {MAX_FINDINGS_PER_BATCH})")
        raw = raw[:MAX_FINDINGS_PER_BATCH]
    for i, item in enumerate(raw):
        claim = str(item.get("claim", "")).strip()
        evidence = tuple(str(e) for e in item.get("evidence") or ())
        if not claim or len(claim) > MAX_CLAIM_CHARS:
            problems.append(f"finding {i}: claim missing or longer than {MAX_CLAIM_CHARS} chars")
            continue
        if not evidence or not set(evidence) <= allowed:
            problems.append(f"finding {i}: evidence must cite packets of batch {batch.id}")
            continue
        severity = item.get("severity", 1)
        if not isinstance(severity, int) or not 0 <= severity <= 3:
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
