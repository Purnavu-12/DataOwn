"""Hand batches to external sub-agents and accept their analyses back.

A coding agent's sub-agent reads one sanitized batch (``read_batch``), analyzes
it, and calls ``submit_batch_analysis``. Accepted findings are appended to the
run annex, outside the committed graph, so they never change the report root
and are always labeled with the analyst that produced them.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from dataown.pipeline.analyst import validate_external
from dataown.pipeline.packets import Batch, Packet
from dataown.storage.run_store import Annex

BATCH_ID = re.compile(r"^bat:[0-9a-f]{16}$")
ANALYST = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _batch_file(run_dir: Path, batch_id: str) -> Path:
    if not BATCH_ID.match(batch_id):
        raise ValueError("batch_id must look like bat:0123456789abcdef")
    path = run_dir / "batches" / (batch_id.replace(":", "-") + ".json")
    if not path.is_file():
        raise ValueError(f"no batch {batch_id} in this run")
    return path


def list_batches(run_dir: Path) -> list[dict[str, Any]]:
    folder = run_dir / "batches"
    if not folder.is_dir():
        return []
    submitted = {
        e["data"]["batch_id"] for e in Annex(run_dir).entries() if e["type"] == "external_analysis"
    }
    out = []
    for f in sorted(folder.glob("bat-*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        out.append(
            {
                "batch_id": data["batch_id"],
                "packets": len(data["packets"]),
                "tokens": data["tokens"],
                "analyzed_externally": data["batch_id"] in submitted,
            }
        )
    return out


def read_batch(run_dir: Path, batch_id: str) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(_batch_file(run_dir, batch_id).read_text(encoding="utf-8"))
    data["instructions"] = (
        "Analyze only these packets. Return findings as {claim, evidence: [packet ids], "
        "severity 0-3}. Cite at least one packet per finding. Do not guess raw values."
    )
    return data


def _batch(data: dict[str, Any]) -> Batch:
    packets = tuple(
        Packet(p["id"], "", {k: v for k, v in p.items() if k != "id"}) for p in data["packets"]
    )
    return Batch(data["batch_id"], packets, bool(data.get("oversize")))


def submit_batch_analysis(
    run_dir: Path, batch_id: str, analyst: str, findings: list[dict[str, Any]]
) -> dict[str, Any]:
    if not ANALYST.match(analyst):
        raise ValueError("analyst must be 1-64 characters of letters, digits, . _ -")
    data = json.loads(_batch_file(run_dir, batch_id).read_text(encoding="utf-8"))
    accepted, problems = validate_external(_batch(data), findings, f"external:{analyst}")
    record = Annex(run_dir).append(
        "external_analysis",
        {
            "batch_id": batch_id,
            "analyst": analyst,
            "findings": [f.model_dump(mode="json") for f in accepted],
            "rejected": problems,
        },
    )
    return {"accepted": len(accepted), "rejected": problems, "annex_seq": record["seq"]}
