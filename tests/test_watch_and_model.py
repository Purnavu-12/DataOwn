"""Watch mode and the optional local-model analyst (against a fake loopback server)."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, ClassVar

import pytest

from dataown.application.analyze import analyze_sources
from dataown.application.watch import watch
from dataown.pipeline.local_model import OllamaAnalyst


def _data(tmp_path: Path) -> Path:
    src = tmp_path / "data"
    src.mkdir()
    (src / "t.csv").write_text(
        "id,v\n" + "\n".join(f"{i},{i * 3}" for i in range(30)) + "\n", encoding="utf-8"
    )
    return src


def test_watch_reanalyzes_only_after_a_change_settles(tmp_path: Path) -> None:
    src = _data(tmp_path)
    script = iter(
        [
            lambda: None,  # poll 1: nothing changed
            lambda: (src / "t.csv").write_text("id,v\n1,2\n", encoding="utf-8"),  # poll 2: change
            lambda: None,  # poll 3: same as poll 2, so it has settled -> re-run
        ]
    )

    def fake_sleep(_s: float) -> None:
        next(script)()

    runs = watch(src, output_root=tmp_path / "out", max_polls=3, sleep=fake_sleep)

    assert len(runs) == 2
    assert runs[1].prior_root == runs[0].report_root
    assert "- Modified: t.csv" in (runs[1].run_dir / "REPORT.md").read_text(encoding="utf-8")


def test_watch_ignores_its_own_output_inside_the_folder(tmp_path: Path) -> None:
    src = _data(tmp_path)

    runs = watch(src, output_root=src, max_polls=3, sleep=lambda _s: None)

    assert len(runs) == 1  # writing Report-DataOwn/ inside the folder is not a change


class _FakeOllama(BaseHTTPRequestHandler):
    calls: ClassVar[list[dict[str, Any]]] = []
    reply: ClassVar[Any] = None

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).calls.append(body)
        packet_ids = [p["id"] for p in json.loads(body["messages"][1]["content"])["packets"]]
        content = type(self).reply(packet_ids) if callable(type(self).reply) else type(self).reply
        out = json.dumps({"message": {"content": content}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *_a: object) -> None:
        pass


@pytest.fixture
def fake_ollama(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    _FakeOllama.calls = []
    server = HTTPServer(("127.0.0.1", 0), _FakeOllama)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("DATAOWN_OLLAMA_URL", f"http://127.0.0.1:{server.server_port}")
    yield _FakeOllama
    server.shutdown()


def test_local_model_findings_are_cited_inferred_and_private(fake_ollama, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    fake_ollama.reply = lambda ids: json.dumps(
        {
            "findings": [
                {"claim": "Values grow linearly with id.", "evidence": [ids[0]], "severity": 1},
                {"claim": "Made up.", "evidence": ["pkt:ffffffffffffffff"], "severity": 3},
                {
                    "claim": "Totals are exactly 42.",
                    "evidence": [ids[0]],
                    "severity": 0,
                    "confidence": "MEASURED",
                },
            ]
        }
    )
    src = _data(tmp_path)

    r = analyze_sources(src, output_root=tmp_path / "out", analyst="ollama:test-model")

    model = [f for f in r.findings if f.analyst == "ollama:test-model"]
    assert {f.claim for f in model} == {"Values grow linearly with id.", "Totals are exactly 42."}
    assert all(f.confidence.value == "INFERRED" for f in model)  # never MEASURED
    sent = json.dumps(fake_ollama.calls)
    assert "t.csv" not in sent and str(src) not in sent
    events = (r.run_dir / "events.jsonl").read_text(encoding="utf-8")
    assert '"type":"model.call"' in events and '"rejected":1' in events


def test_unreachable_model_keeps_the_deterministic_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATAOWN_OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    src = _data(tmp_path)

    r = analyze_sources(src, output_root=tmp_path / "out", analyst="ollama:x")

    assert r.status == "complete" and r.findings
    assert '"error":"ModelUnavailable"' in (r.run_dir / "events.jsonl").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    "url", ["http://10.0.0.5:11434", "https://api.example.com", "http://192.168.1.2:11434"]
)
def test_only_loopback_model_endpoints_are_allowed(url: str) -> None:
    with pytest.raises(ValueError, match="loopback"):
        OllamaAnalyst("m", url=url)
