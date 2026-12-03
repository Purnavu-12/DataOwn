"""Proposal, approval and execution of irreversible actions (design-notes/0004, 01).

``propose`` never acts. ``execute`` acts only after every gate passes, and its
caller must have obtained a human confirmation of ``confirmation_code``:

- CLI ``dataown approve``: interactive terminal only, the human types the code;
- MCP ``execute_action``: the host's tool approval, then an elicitation form.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from dataown.actions import adapters
from dataown.actions.policy import load_policy
from dataown.application.verify import verify_run
from dataown.domain.canonical import MANIFEST_NAME, canonical_json
from dataown.domain.models import RunManifest
from dataown.storage.memory import MemoryStore
from dataown.storage.run_store import Annex, sha256_bytes

KINDS = ("export_csv", "sqlite_apply")
MAX_FINDINGS_PER_ACTION = 500


class ActionRefused(Exception):
    """A gate refused the action. The reason is recorded in the run annex."""


@dataclass(frozen=True)
class Proposal:
    id: str
    kind: str
    run_id: str
    report_root: str
    target: str
    finding_ids: tuple[str, ...]
    fingerprint: str
    confirmation_code: str
    preview: dict[str, Any]
    status: str  # pending | previously_rejected


def _output_root(run_dir: Path) -> Path:
    return run_dir.resolve().parent.parent


def _manifest(run_dir: Path) -> RunManifest:
    return RunManifest.model_validate_json((run_dir / MANIFEST_NAME).read_bytes())


def _findings(run_dir: Path) -> dict[str, dict[str, Any]]:
    path = run_dir / "findings.json"
    if not path.is_file():
        return {}
    return {f["id"]: f for f in json.loads(path.read_text(encoding="utf-8"))}


def _code(proposal_id: str) -> str:
    return hashlib.sha256(("confirm:" + proposal_id).encode()).hexdigest()[:6].upper()


def propose(run_dir: Path, kind: str, finding_ids: list[str], target: Path) -> Proposal:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    report = verify_run(run_dir)
    if not report.ok:
        raise ActionRefused("run does not verify: " + "; ".join(report.problems))
    manifest = _manifest(run_dir)
    known = _findings(run_dir)
    ids = tuple(dict.fromkeys(finding_ids))
    if not ids or len(ids) > MAX_FINDINGS_PER_ACTION:
        raise ValueError(f"cite between 1 and {MAX_FINDINGS_PER_ACTION} findings")
    missing = [i for i in ids if i not in known]
    if missing:
        raise ValueError(f"unknown finding ids: {missing[:5]}")
    resolved = target.resolve()
    if resolved.is_relative_to(_output_root(run_dir) / "Report-DataOwn"):
        raise ValueError("targets inside Report-DataOwn are not downstream actions")
    fingerprint = sha256_bytes(
        canonical_json(
            {
                "kind": kind,
                "target": str(resolved).lower(),
                "claims": sorted(known[i]["claim"] for i in ids),
            }
        )
    )
    pv = adapters.preview(kind, resolved, [known[i] for i in ids])
    annex = Annex(run_dir)
    pid = (
        "act:"
        + sha256_bytes(
            canonical_json(
                {"fp": fingerprint, "root": manifest.report_root, "seq": len(annex.entries())}
            )
        )[:16]
    )
    prior = MemoryStore(_output_root(run_dir)).decision_for(fingerprint)
    status = "previously_rejected" if prior == "rejected" else "pending"
    proposal = Proposal(
        pid,
        kind,
        manifest.run_id,
        manifest.report_root,
        str(resolved),
        ids,
        fingerprint,
        _code(pid),
        asdict(pv),
        status,
    )
    annex.append(
        "proposal", {k: v for k, v in asdict(proposal).items() if k != "confirmation_code"}
    )
    return proposal


def _find(annex: Annex, proposal_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    entries = annex.entries()
    proposals = [
        e["data"] for e in entries if e["type"] == "proposal" and e["data"]["id"] == proposal_id
    ]
    if not proposals:
        raise ActionRefused(f"no proposal {proposal_id} in this run")
    later = [e for e in entries if e["data"].get("proposal_id") == proposal_id]
    return proposals[0], later


def get_proposal(run_dir: Path, proposal_id: str) -> dict[str, Any]:
    proposal, later = _find(Annex(run_dir), proposal_id)
    state = later[-1]["type"] if later else proposal["status"]
    return {**proposal, "state": state, "confirmation_code": _code(proposal_id)}


def reject(run_dir: Path, proposal_id: str, decided_by: str) -> None:
    annex = Annex(run_dir)
    proposal, later = _find(annex, proposal_id)
    if any(e["type"] == "executed" for e in later):
        raise ActionRefused("already executed")
    annex.append("rejected", {"proposal_id": proposal_id, "decided_by": decided_by})
    MemoryStore(_output_root(run_dir)).record_decision(
        fingerprint=proposal["fingerprint"],
        proposal_id=proposal_id,
        decision="rejected",
        run_id=proposal["run_id"],
    )


def execute(
    run_dir: Path,
    proposal_id: str,
    *,
    confirmation: str,
    decided_by: str,
) -> dict[str, Any]:
    """Run one approved action. Every refusal is recorded, then raised."""
    annex = Annex(run_dir)
    proposal, later = _find(annex, proposal_id)

    def refuse(reason: str) -> ActionRefused:
        annex.append(
            "refused", {"proposal_id": proposal_id, "reason": reason, "decided_by": decided_by}
        )
        return ActionRefused(reason)

    if any(e["type"] in ("executed", "rejected") for e in later):
        raise refuse("proposal is already " + later[-1]["type"])
    chain = annex.chain_problems()
    if chain:
        raise refuse("annex tampered: " + chain[0])
    policy = load_policy()
    target = Path(proposal["target"])
    if not policy.permits(target):
        raise refuse(f"policy {policy.source} does not permit actions on {target}")
    fresh = verify_run(run_dir)
    if not fresh.ok or fresh.report_root != proposal["report_root"]:
        raise refuse("stale: run or sources changed since the proposal")
    if confirmation.strip().upper() != _code(proposal_id):
        raise refuse("confirmation code did not match")

    known = _findings(run_dir)
    findings = [known[i] for i in proposal["finding_ids"]]
    if proposal["kind"] == "export_csv":
        result = adapters.export_csv(target, findings, proposal["run_id"], proposal["report_root"])
    else:
        backup = annex.resolve_inside(f"annex/backups/{proposal_id.replace(':', '-')}.sqlite")
        result = adapters.sqlite_apply(
            target, findings, proposal["run_id"], proposal["report_root"], backup
        )
    action_root = sha256_bytes(
        canonical_json(
            {"proposal": proposal, "result": result, "report_root": proposal["report_root"]}
        )
    )
    annex.append(
        "executed",
        {
            "proposal_id": proposal_id,
            "decided_by": decided_by,
            "result": result,
            "action_root": action_root,
        },
    )
    MemoryStore(_output_root(run_dir)).record_decision(
        fingerprint=proposal["fingerprint"],
        proposal_id=proposal_id,
        decision="executed",
        run_id=proposal["run_id"],
    )
    return {"proposal_id": proposal_id, "action_root": action_root, **result}
