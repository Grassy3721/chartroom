"""Loopback HTTP transport and the separate reviewer API."""

import hmac
import json
import os
import secrets
import sqlite3
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from . import mcp
from .engine import Engine
from .sentinel import Sentinel

HOST = "127.0.0.1"
PORT = 18765
MAX_BODY = 16 * 1024 * 1024


def service_proof(credential, port, challenge):
    message = f"chartroom-service/{port}/{challenge}".encode()
    return hmac.digest(credential.encode(), message, "sha256").hex()


def token(directory, plane):
    path = directory / f"{plane}.token"
    if not path.exists():
        # Publish only a complete, mode-0600 file, even with concurrent starts.
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as temp:
            temp.write(secrets.token_urlsafe(32).encode("ascii"))
        try:
            os.link(temp.name, path)
        except FileExistsError:
            pass
        finally:
            Path(temp.name).unlink()
    value = path.read_text(encoding="ascii").strip()
    if len(value) < 32 or not value.isprintable():
        raise ValueError("Invalid local credential file")
    return value


class Server(ThreadingHTTPServer):
    def __init__(self, directory, port=PORT):
        self.path = directory / "chartroom.sqlite3"
        with Engine(self.path):
            pass
        self.tokens = {name: token(directory, name) for name in ("mcp", "console")}
        if self.tokens["mcp"] == self.tokens["console"]:
            raise ValueError("MCP and Console credentials must differ")
        super().__init__((HOST, port), Handler)


ASSETS = {
    "/": ("index.html", "text/html"),
    "/console.css": ("console.css", "text/css"),
    "/console.js": ("console.js", "text/javascript"),
}


def filters(query):
    args = {}
    for key, values in parse_qs(query, max_num_fields=20).items():
        if len(values) != 1:
            raise ValueError("Duplicate query parameter")
        value = values[0]
        if key in ("memory_id", "revision_id", "offset", "limit"):
            value = int(value)
        if key == "pinned":
            if value not in ("true", "false", "1", "0"):
                raise ValueError("Invalid pinned filter")
            value = value in ("true", "1")
        args[key] = value
    return args


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass  # Never write request targets or transcript data to access logs.

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def _send(self, code, data=None):
        body = json.dumps(data).encode() if data is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        if code == 401:
            self.send_header("WWW-Authenticate", "Bearer")
        if code == 405:
            self.send_header("Allow", "POST")
        self.end_headers()
        self.wfile.write(body)

    def _valid_origin(self):
        port = self.server.server_port
        hosts = {f"{HOST}:{port}", f"localhost:{port}"}
        origins = {"http://" + host for host in hosts}
        return (self.headers.get("Host") in hosts
                and all(origin in origins for origin in self.headers.get_all("Origin", [])))

    def _authorize(self):
        if self.path == "/mcp":
            plane = "mcp"
        elif self.path.startswith("/api/"):
            plane = "console"
        else:
            self._send(404)
            return False
        if not self._valid_origin():
            self._send(403)
            return False
        auth = self.headers.get_all("Authorization", [])
        expected = "Bearer " + self.server.tokens[plane]
        if len(auth) != 1 or not secrets.compare_digest(auth[0].encode(), expected.encode()):
            self._send(401)
            return False
        return True

    def do_HEAD(self):
        # Let status/stop verify the listener before sending a bearer token.
        # This challenge grants no access to API data or actions.
        challenge = self.headers.get("X-Chartroom-Challenge", "")
        if self.path != "/api/status" or len(challenge) != 64:
            return self._send(404)
        proof = service_proof(self.server.tokens["console"], self.server.server_port, challenge)
        self.send_response(401)
        self.send_header("WWW-Authenticate", "Bearer")
        self.send_header("X-Chartroom-Proof", proof)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path in ASSETS:
            if not self._valid_origin():
                return self._send(403)
            filename, mime = ASSETS[path]
            body = (Path(__file__).with_name("console") / filename).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; "
                             "object-src 'none'; frame-ancestors 'none'; form-action 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if not self._authorize():
            return
        if path == "/mcp":
            return self._send(405)
        if path == "/api/status":
            return self._send(200, {"service": "chartroom", "status": "running"})
        with Engine(self.server.path, initialize=False) as engine:
            sentinel = Sentinel(engine)
            routes = {"/api/pending": engine.pending, "/api/audit": engine.audit,
                      "/api/memories": engine.memories, "/api/episodes": engine.episodes,
                      "/api/history": engine.history, "/api/get_sources": engine.review_sources,
                      "/api/recall-log": sentinel.log, "/api/sentinel/config": sentinel.config}
            if path not in routes:
                return self._send(404)
            try:
                self._send(200, mcp.invoke(routes[path], filters(query)))
            except ValueError as exc:
                self._send(400, {"error": str(exc)})
            except sqlite3.Error:
                self._send(500, {"error": "Storage error"})

    def do_DELETE(self):
        if self._authorize():
            self._send(405)

    def do_POST(self):
        if not self._authorize():
            return
        if self.headers.get_content_type() != "application/json":
            return self._send(415)
        if "Transfer-Encoding" in self.headers or len(self.headers.get_all("Content-Length", [])) != 1:
            return self._send(400)
        try:
            length = int(self.headers["Content-Length"])
        except ValueError:
            return self._send(400)
        if not 0 <= length <= MAX_BODY:
            return self._send(413)
        raw = self.rfile.read(length)
        if len(raw) != length:
            return self._send(400)
        with Engine(self.server.path, initialize=False) as engine:
            if self.path == "/mcp":
                version = self.headers.get("MCP-Protocol-Version")
                if version is not None and version not in mcp.VERSIONS:
                    return self._send(400)
                result = mcp.handle(engine, raw)
                if result is None:
                    return self._send(202)
                code = result.get("error", {}).get("code")
                return self._send(400 if code in (-32700, -32600) else 200, result)
            sentinel = Sentinel(engine)
            routes = {
                "/api/sentinel/check": sentinel.check,
                "/api/sentinel/config": sentinel.configure,
                "/api/memories/change": engine.change,
                "/api/memories/edit": engine.edit,
                "/api/recall_state": engine.set_recall,
                "/api/import": engine.import_transcript,
                "/api/review": engine.review,
                "/api/pin": engine.pin,
                "/api/forget": engine.forget,
                "/api/history": engine.history,
                "/api/recall": engine.recall,
                "/api/get_sources": engine.review_sources,
            }
            try:
                args = mcp.decode(raw)
                if self.path == "/api/stop" and args == {}:
                    self._send(200, {"status": "stopping"})
                    threading.Thread(target=self.server.shutdown).start()
                    return
                if self.path not in routes:
                    return self._send(404)
                self._send(200, mcp.invoke(routes[self.path], args))
            except (ValueError, RecursionError, sqlite3.IntegrityError) as exc:
                self._send(400, {"error": str(exc)})
            except sqlite3.Error:
                self._send(500, {"error": "Storage error"})
