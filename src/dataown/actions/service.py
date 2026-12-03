"""Proposal, approval and execution of irreversible actions (design-notes/0004, 01).

``propose`` never acts. ``execute`` acts only after every gate passes, and its
caller must have shown a fresh random code (``begin_approval``) to a human and
passed back what the human typed. Only the code's hash is stored:

- CLI ``dataown approve``: interactive terminal only, the human types the code;
- MCP ``execute_action``: the host's tool approval, then an elicitation form.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import time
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
CODE_SCHEME = "random-v1"
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O/1/I/L: easy to read aloud
CODE_LENGTH = 8
CODE_TTL_SECONDS = 600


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


def _hash_code(code: str, salt: bytes) -> str:
    """Slow salted hash: the annex is readable, so a short code must not be brute-forceable."""
    return hashlib.scrypt(code.strip().upper().encode(), salt=salt, n=2**14, r=8, p=1).hex()


def _require_current_scheme(proposal: dict[str, Any]) -> None:
    if proposal.get("code_scheme") != CODE_SCHEME:
        raise ActionRefused(
            "this proposal predates secret approval codes; propose the action again"
        )


def _closed(later: list[dict[str, Any]]) -> str:
    return str(next(e["type"] for e in reversed(later) if e["type"] in ("executed", "rejected")))


def begin_approval(run_dir: Path, proposal_id: str) -> str:
    """Issue a fresh random code for the human to read and type. Only its hash is stored.

    Call this only from a human-facing surface and show the code only there. Each
    code allows one ``execute`` attempt and expires after ``CODE_TTL_SECONDS``.
    """
    annex = Annex(run_dir)
    proposal, later = _find(annex, proposal_id)
    if any(e["type"] in ("executed", "rejected") for e in later):
        raise ActionRefused("proposal is already " + _closed(later))
    _require_current_scheme(proposal)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
    salt = secrets.token_bytes(16)
    annex.append(
        "approval_challenge",
        {
            "proposal_id": proposal_id,
            "salt": salt.hex(),
            "code_hash": _hash_code(code, salt),
            "expires_at": time.time() + CODE_TTL_SECONDS,
        },
    )
    return code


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
    policy = load_policy()
    if not policy.permits(resolved):
        raise ActionRefused(
            f"policy {policy.source} does not permit actions on {resolved}; "
            "the owner must allow this target in the policy file first"
        )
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
        asdict(pv),
        status,
    )
    annex.append("proposal", {**asdict(proposal), "code_scheme": CODE_SCHEME})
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
    steps = [e["type"] for e in later if e["type"] != "approval_challenge"]
    return {**proposal, "state": steps[-1] if steps else proposal["status"]}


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
    _require_current_scheme(proposal)

    def refuse(reason: str) -> ActionRefused:
        annex.append(
            "refused", {"proposal_id": proposal_id, "reason": reason, "decided_by": decided_by}
        )
        return ActionRefused(reason)

    if any(e["type"] in ("executed", "rejected") for e in later):
        raise refuse("proposal is already " + _closed(later))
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
    challenge = later[-1] if later and later[-1]["type"] == "approval_challenge" else None
    if challenge is None:
        raise refuse("no open approval: a human must start approval again to get a new code")
    c = challenge["data"]
    if time.time() > c["expires_at"]:
        raise refuse("confirmation code expired; start approval again")
    expected = _hash_code(confirmation, bytes.fromhex(c["salt"]))
    if not hmac.compare_digest(expected, c["code_hash"]):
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
