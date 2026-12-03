"""Optional local-model batch analyst (Ollama). Off unless ``--analyst ollama:<model>``.

Only loopback endpoints are allowed, so evidence never leaves the machine. Each
call sends one sanitized batch (aliases, aggregates, redacted excerpts), asks for
JSON findings, and passes the answer through ``validate_external``: uncited or
malformed findings are dropped and model findings are never MEASURED.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from dataown.domain.canonical import canonical_json
from dataown.domain.models import Finding
from dataown.pipeline.analyst import MAX_FINDINGS_PER_BATCH, validate_external
from dataown.pipeline.packets import Batch

DEFAULT_URL = "http://127.0.0.1:11434"
PROMPT_VERSION = "batch-prompt-v1"
MODEL_NAME = re.compile(r"^[A-Za-z0-9._:/-]{1,100}$")
SYSTEM = (
    "You are a careful data analyst. You receive evidence packets about tables and documents. "
    "Report notable, decision-relevant observations only. Every finding must cite the ids of the "
    "packets it rests on. Never invent numbers that are not in the packets. If unsure, set "
    'confidence to "AMBIGUOUS". Answer with JSON only.'
)
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "findings": {
            "type": "array",
            "maxItems": MAX_FINDINGS_PER_BATCH,
            "items": {
                "type": "object",
                "properties": {
                    "claim": {"type": "string"},
                    "evidence": {"type": "array", "items": {"type": "string"}},
                    "severity": {"type": "integer", "minimum": 0, "maximum": 3},
                    "confidence": {"type": "string", "enum": ["INFERRED", "AMBIGUOUS"]},
                },
                "required": ["claim", "evidence", "severity"],
            },
        }
    },
    "required": ["findings"],
}


class ModelUnavailable(Exception):
    pass


def _loopback(url: str) -> bool:
    host = urlparse(url).hostname or ""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True)
class CallRecord:
    batch_id: str
    prompt_sha256: str
    response_sha256: str | None
    accepted: int
    rejected: int
    error: str | None
    reason: str | None = None


class OllamaAnalyst:
    def __init__(self, model: str, url: str | None = None, timeout_s: float = 120.0) -> None:
        self.url = (url or os.environ.get("DATAOWN_OLLAMA_URL") or DEFAULT_URL).rstrip("/")
        if not _loopback(self.url):
            raise ValueError(f"local model endpoint must be loopback, got {self.url}")
        if not MODEL_NAME.fullmatch(model):
            raise ValueError("model name must be 1-100 characters of letters, digits, . _ : / -")
        self.model = model
        self.timeout_s = timeout_s
        self.name = f"ollama:{model}"

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        request = urllib.request.Request(  # noqa: S310 - loopback http only, checked above
            self.url + "/api/chat",
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_s) as resp:  # noqa: S310
                data: dict[str, Any] = json.loads(resp.read(4 * 1024 * 1024).decode("utf-8"))
                return data
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
            # URLError wraps the real cause (refused, timed out) in .reason.
            inner = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            raise ModelUnavailable(type(inner).__name__) from exc

    def analyze(self, batch: Batch) -> tuple[list[Finding], CallRecord]:
        packets = [{"id": p.id, **p.payload} for p in batch.packets]
        user = json.dumps({"batch": batch.id, "packets": packets}, ensure_ascii=False)
        body = {
            "model": self.model,
            "stream": False,
            "format": SCHEMA,
            "options": {"temperature": 0, "seed": 7},
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        }
        prompt_hash = hashlib.sha256(canonical_json(body)).hexdigest()
        try:
            reply = self._post(body)
            text = str(reply.get("message", {}).get("content", ""))
            parsed = json.loads(text)
            raw = parsed.get("findings", []) if isinstance(parsed, dict) else []
        except (ModelUnavailable, json.JSONDecodeError, AttributeError) as exc:
            reason = str(exc) if isinstance(exc, ModelUnavailable) else None
            return [], CallRecord(batch.id, prompt_hash, None, 0, 0, type(exc).__name__, reason)
        accepted, problems = validate_external(
            batch, raw if isinstance(raw, list) else [], self.name
        )
        return accepted, CallRecord(
            batch.id,
            prompt_hash,
            hashlib.sha256(text.encode("utf-8")).hexdigest(),
            len(accepted),
            len(problems),
            None,
        )
