"""Local HTTP server: serves the editor UI and applies edits to the generator script."""
from __future__ import annotations

import json
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path

from . import preview
from .source_model import EditError, Script, digest


class Conflict(Exception):
    pass


class App:
    def __init__(self, script: Path, python: str, xml: Path | None, validator: Path | None):
        self.script = script.resolve()
        self.python = python
        self.xml_override = xml
        self.validator = validator
        self.lock = threading.Lock()
        self.undo_stack: list[str] = []
        self.run_hash = None
        self.last_run: dict = {}

    def read(self) -> str:
        return self.script.read_text(encoding="utf-8")

    def xml_path(self, script: Script | None) -> Path:
        if self.xml_override:
            return self.xml_override.resolve()
        name = (script.xml_target() if script else None) or "moodle_quiz.xml"
        return (self.script.parent / name).resolve()

    def run(self, text: str, script: Script | None):
        """Run the generator, then parse (and optionally validate) its XML."""
        xml = self.xml_path(script)
        t0 = time.time()
        try:
            proc = subprocess.run([self.python, self.script.name], cwd=self.script.parent,
                                  capture_output=True, text=True, timeout=180)
            ok, out = proc.returncode == 0, (proc.stdout + proc.stderr).strip()
        except (OSError, subprocess.TimeoutExpired) as e:
            ok, out = False, str(e)
        res = {"ok": ok, "output": out, "seconds": round(time.time() - t0, 2), "xml": str(xml),
               "preview": None, "validator": None}
        if ok and xml.exists():
            try:
                res["preview"] = preview.parse(str(xml))
            except Exception as e:  # malformed XML is exactly what we want to show
                res["ok"], res["output"] = False, f"{out}\n\nXML nicht lesbar: {e}".strip()
            if self.validator:
                v = subprocess.run([self.python, str(self.validator), str(xml)],
                                   capture_output=True, text=True, timeout=120)
                res["validator"] = {"ok": v.returncode == 0,
                                    "output": (v.stdout + v.stderr).strip()}
        self.last_run, self.run_hash = res, digest(text)

    def state(self, force_run: bool = False) -> dict:
        with self.lock:
            text = self.read()
            try:
                script, error = Script(text), None
                model = script.model()
            except SyntaxError as e:
                script, model, error = None, [], f"Syntaxfehler in Zeile {e.lineno}: {e.msg}"
            if force_run or digest(text) != self.run_hash:
                self.run(text, script)
            return {"file": str(self.script), "hash": digest(text), "questions": model,
                    "parse_error": error, "run": self.last_run, "can_undo": bool(self.undo_stack)}

    def edit(self, base_hash: str, ops: list[dict]) -> dict:
        with self.lock:
            text = self.read()
            if digest(text) != base_hash:
                raise Conflict("Die Datei wurde inzwischen extern geändert.")
            new = Script(text).apply(ops)
            self.undo_stack = (self.undo_stack + [text])[-100:]
            self.script.write_text(new, encoding="utf-8")
        return self.state()

    def undo(self) -> dict:
        with self.lock:
            if self.undo_stack:
                self.script.write_text(self.undo_stack.pop(), encoding="utf-8")
        return self.state()

    def current_hash(self) -> str:
        return digest(self.read())


def make_handler(app: App, port_ref: list[int]):
    index = resources.files(__package__).joinpath("static/index.html").read_bytes()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code: int, body: bytes, ctype="application/json; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

        def _host_ok(self) -> bool:
            # Only local pages may talk to us (guards against DNS rebinding).
            allowed = {f"127.0.0.1:{port_ref[0]}", f"localhost:{port_ref[0]}"}
            return self.headers.get("Host") in allowed

        def do_GET(self):
            if not self._host_ok():
                return self._json(403, {"error": "forbidden"})
            if self.path in ("/", "/index.html"):
                return self._send(200, index, "text/html; charset=utf-8")
            if self.path == "/api/state":
                return self._json(200, app.state())
            if self.path == "/api/hash":
                return self._json(200, {"hash": app.current_hash()})
            self._json(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok() or not self.headers.get("Content-Type", "").startswith(
                    "application/json"):
                return self._json(403, {"error": "forbidden"})
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            try:
                if self.path == "/api/edit":
                    return self._json(200, app.edit(body.get("hash", ""), body.get("ops", [])))
                if self.path == "/api/undo":
                    return self._json(200, app.undo())
                if self.path == "/api/regenerate":
                    return self._json(200, app.state(force_run=True))
            except Conflict as e:
                return self._json(409, {"error": str(e)})
            except (EditError, SyntaxError) as e:
                return self._json(400, {"error": str(e)})
            self._json(404, {"error": "not found"})

    return Handler


def serve(app: App, port: int) -> tuple[ThreadingHTTPServer, str]:
    port_ref = [port]
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app, port_ref))
    port_ref[0] = httpd.server_address[1]
    return httpd, f"http://127.0.0.1:{port_ref[0]}/"
