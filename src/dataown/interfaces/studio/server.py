"""Studio server: a local dashboard over committed runs. Standard library only.

Security model (the server can start an analysis, so it is treated as privileged):

- binds to 127.0.0.1 only;
- every request except the static shell needs the per-launch token, sent as the
  ``dataown_token_<port>`` cookie (HttpOnly, SameSite=Strict) after opening the printed link.
  Cookies ignore ports, so the per-port name keeps two Studios on one host apart;
- the ``Host`` header must be the loopback address and port (DNS-rebinding defence);
- mutating requests must be JSON and carry a matching ``Origin``;
- analysis paths must resolve inside the configured ``--root`` folders;
- ``report.html`` is served with ``Content-Security-Policy: sandbox allow-scripts`` and
  framed in a sandboxed iframe;
- the page's own CSP allows scripts and styles from this server only, no inline code.
"""

from __future__ import annotations

import hmac
import json
import re
import secrets
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from dataown.application.analyze import analyze_sources
from dataown.application.roots import RootError, Roots
from dataown.application.studio_view import add_note, build_run_view, summarize_run
from dataown.application.verify import verify_run

COOKIE = "dataown_token"
MAX_BODY = 64 * 1024
STATIC = {
    "app.js": "text/javascript; charset=utf-8",
    "app.css": "text/css; charset=utf-8",
    "index.html": "text/html; charset=utf-8",
}
PAGE_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; frame-src 'self'; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'"
)
REPORT_CSP = "sandbox allow-scripts"
RUN_PATH = re.compile(r"^/api/runs/(?P<id>[^/]+)(?P<tail>/verify)?$")
REPORT_PATH = re.compile(r"^/runs/(?P<id>[^/]+)/report\.html$")
JOB_PATH = re.compile(r"^/api/jobs/(?P<id>[0-9a-f]{12})$")
NOTE_PATH = re.compile(r"^/api/runs/(?P<id>[^/]+)/notes$")
FILE_PATH = re.compile(r"^/runs/(?P<id>[^/]+)/files/(?P<name>[A-Za-z.-]{1,40})$")
DOWNLOADS = {
    "REPORT.md": "text/markdown; charset=utf-8",
    "graph.json": "application/json",
    "findings.json": "application/json",
    "events.jsonl": "application/x-ndjson",
    "run-manifest.json": "application/json",
}


class Job:
    def __init__(self, job_id: str, path: str) -> None:
        self.id, self.path = job_id, path
        self.state = "running"
        self.lines: list[str] = []
        self.run_id: str | None = None
        self.error: str | None = None

    def view(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "path": self.path,
            "state": self.state,
            "lines": self.lines[-50:],
            "run_id": self.run_id,
            "error": self.error,
        }


class StudioState:
    def __init__(self, roots: list[Path], token: str | None = None) -> None:
        self.roots = Roots(roots)
        self.token = token or secrets.token_urlsafe(24)
        self.port = 0
        self.jobs: dict[str, Job] = {}
        self.lock = threading.Lock()

    def running(self) -> bool:
        return any(j.state == "running" for j in self.jobs.values())

    def start_job(self, raw_path: str, fan_in: int) -> Job:
        src = self.roots.path(raw_path)
        owner = self.roots.owner(src)
        with self.lock:
            if self.running():
                raise RuntimeError("an analysis is already running")
            job = Job(secrets.token_hex(6), raw_path)
            self.jobs[job.id] = job

        def work() -> None:
            try:
                result = analyze_sources(
                    src, output_root=owner, fan_in=fan_in, progress=job.lines.append
                )
                job.run_id, job.state = result.run_id, "done"
            except Exception as exc:  # report any failure to the UI, never crash the server
                job.error, job.state = f"{type(exc).__name__}: {str(exc)[:300]}", "error"

        threading.Thread(target=work, name=f"analyze-{job.id}", daemon=True).start()
        return job


def _static(name: str) -> bytes:
    return resources.files("dataown.interfaces.studio").joinpath("static", name).read_bytes()


def make_handler(state: StudioState) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "DataOwnStudio"
        protocol_version = "HTTP/1.1"

        # -- plumbing --------------------------------------------------------------
        def log_message(self, *_args: object) -> None:  # keep stdout clean
            pass

        def _send(
            self,
            status: int,
            body: bytes,
            ctype: str,
            extra: dict[str, str] | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cross-Origin-Resource-Policy", "same-origin")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, payload: Any) -> None:
            self._send(status, json.dumps(payload).encode("utf-8"), "application/json")

        def _error(self, status: int, message: str) -> None:
            self._json(status, {"error": message})

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").lower()
            return host in (f"127.0.0.1:{state.port}", f"localhost:{state.port}")

        def _cookie(self) -> str:
            for part in (self.headers.get("Cookie") or "").split(";"):
                name, _, value = part.strip().partition("=")
                if name == f"{COOKIE}_{state.port}":
                    return value
            return ""

        def _authed(self) -> bool:
            return hmac.compare_digest(self._cookie().encode(), state.token.encode())

        def _origin_ok(self) -> bool:
            origin = self.headers.get("Origin")
            return origin in (f"http://127.0.0.1:{state.port}", f"http://localhost:{state.port}")

        def _read_json(self) -> dict[str, Any] | None:
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                self._error(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, "send application/json")
                return None
            try:
                length = int(self.headers.get("Content-Length") or "0")
            except ValueError:
                length = -1
            if not 0 < length <= MAX_BODY:
                self._error(HTTPStatus.BAD_REQUEST, "body missing or too large")
                return None
            try:
                data = json.loads(self.rfile.read(length))
            except json.JSONDecodeError:
                self._error(HTTPStatus.BAD_REQUEST, "invalid JSON")
                return None
            if not isinstance(data, dict):
                self._error(HTTPStatus.BAD_REQUEST, "expected an object")
                return None
            return data

        # -- routing -----------------------------------------------------------------
        def do_GET(self) -> None:
            self._route("GET")

        def do_HEAD(self) -> None:
            self._route("GET")

        def do_POST(self) -> None:
            self._route("POST")

        def _route(self, method: str) -> None:
            if not self._host_ok():
                self._error(HTTPStatus.MISDIRECTED_REQUEST, "unexpected Host header")
                return
            url = urlparse(self.path)
            path = url.path
            if method == "GET" and path == "/":
                self._index(parse_qs(url.query))
                return
            if method == "GET" and path.startswith("/static/"):
                name = path.removeprefix("/static/")
                if name in STATIC and name != "index.html":
                    self._send(
                        200, _static(name), STATIC[name], {"Content-Security-Policy": PAGE_CSP}
                    )
                else:
                    self._error(HTTPStatus.NOT_FOUND, "not found")
                return
            if not self._authed():
                self._error(HTTPStatus.UNAUTHORIZED, "open the link printed by `dataown studio`")
                return
            if method == "POST" and not self._origin_ok():
                self._error(HTTPStatus.FORBIDDEN, "cross-origin request refused")
                return
            try:
                self._api(method, path)
            except RootError as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))
            except Exception as exc:
                self._error(HTTPStatus.INTERNAL_SERVER_ERROR, type(exc).__name__)

        def _index(self, query: dict[str, list[str]]) -> None:
            token = (query.get("token") or [""])[0]
            if token and hmac.compare_digest(token.encode(), state.token.encode()):
                cookie = f"{COOKIE}_{state.port}={state.token}; HttpOnly; SameSite=Strict; Path=/"
                self._send(
                    HTTPStatus.FOUND, b"", "text/plain", {"Location": "/", "Set-Cookie": cookie}
                )
                return
            if not self._authed():
                body = (
                    b"<!doctype html><meta charset=utf-8><title>DataOwn Studio</title>"
                    b"<body style='font:16px system-ui;padding:3rem'>Open the full link that "
                    b"<code>dataown studio</code> printed in your terminal.</body>"
                )
                self._send(HTTPStatus.UNAUTHORIZED, body, "text/html; charset=utf-8")
                return
            self._send(
                200,
                _static("index.html"),
                STATIC["index.html"],
                {"Content-Security-Policy": PAGE_CSP},
            )

        def _api(self, method: str, path: str) -> None:
            if method == "GET" and path == "/api/runs":
                runs = [summarize_run(d) for d in state.roots.all_runs()]
                self._json(
                    200, {"runs": runs, "roots": [r.name or str(r) for r in state.roots.roots]}
                )
                return
            if (m := REPORT_PATH.match(path)) and method == "GET":
                file = state.roots.run(m["id"]) / "report.html"
                if not file.is_file():
                    self._error(HTTPStatus.NOT_FOUND, "this run has no report.html")
                    return
                self._send(
                    200,
                    file.read_bytes(),
                    "text/html; charset=utf-8",
                    {"Content-Security-Policy": REPORT_CSP},
                )
                return
            if (m := FILE_PATH.match(path)) and method == "GET":
                name = m["name"]
                file = state.roots.run(m["id"]) / name
                if name not in DOWNLOADS or not file.is_file():
                    self._error(HTTPStatus.NOT_FOUND, "not a downloadable artifact")
                    return
                self._send(
                    200,
                    file.read_bytes(),
                    DOWNLOADS[name],
                    {"Content-Disposition": f'attachment; filename="{m["id"]}-{name}"'},
                )
                return
            if (m := NOTE_PATH.match(path)) and method == "POST":
                run_dir = state.roots.run(m["id"])
                body = self._read_json()
                if body is None:
                    return
                target, text = body.get("target"), body.get("text")
                if not isinstance(target, str) or not isinstance(text, str):
                    self._error(HTTPStatus.BAD_REQUEST, "target and text (strings) required")
                    return
                try:
                    with state.lock:
                        note = add_note(run_dir, target, text)
                except ValueError as exc:
                    self._error(HTTPStatus.BAD_REQUEST, str(exc))
                    return
                self._json(HTTPStatus.CREATED, note)
                return
            if m := RUN_PATH.match(path):
                run_dir = state.roots.run(m["id"])
                if method == "GET" and not m["tail"]:
                    self._json(200, build_run_view(run_dir))
                    return
                if method == "POST" and m["tail"]:
                    report = verify_run(run_dir)
                    self._json(
                        200,
                        {
                            "ok": report.ok,
                            "problems": report.problems[:30],
                            "report_root": report.report_root,
                        },
                    )
                    return
            if method == "POST" and path == "/api/analyze":
                body = self._read_json()
                if body is None:
                    return
                fan_in = body.get("fan_in", 5)
                target = body.get("path")
                if fan_in not in (5, 10) or not isinstance(target, str) or not target.strip():
                    self._error(
                        HTTPStatus.BAD_REQUEST, "path (string) and fan_in (5 or 10) required"
                    )
                    return
                try:
                    job = state.start_job(target.strip(), fan_in)
                except RuntimeError as exc:
                    self._error(HTTPStatus.CONFLICT, str(exc))
                    return
                self._json(HTTPStatus.ACCEPTED, job.view())
                return
            if method == "GET" and (m := JOB_PATH.match(path)):
                known = state.jobs.get(m["id"])
                if known is None:
                    self._error(HTTPStatus.NOT_FOUND, "unknown job")
                    return
                self._json(200, known.view())
                return
            self._error(HTTPStatus.NOT_FOUND, "not found")

    return Handler


def create_server(
    roots: list[Path],
    *,
    port: int = 0,
    token: str | None = None,
) -> tuple[ThreadingHTTPServer, StudioState]:
    state = StudioState(roots, token)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    server.daemon_threads = True
    state.port = server.server_address[1]
    return server, state


def launch_url(state: StudioState) -> str:
    return f"http://127.0.0.1:{state.port}/?token={state.token}"


def serve(
    roots: list[Path], *, port: int = 0, open_browser: bool = False, echo: Any = print
) -> None:
    server, state = create_server(roots, port=port)
    url = launch_url(state)
    echo(f"DataOwn Studio on http://127.0.0.1:{state.port}  (loopback only)")
    echo(f"Open: {url}")
    echo("The link carries a per-launch token. Ctrl+C stops the server.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
