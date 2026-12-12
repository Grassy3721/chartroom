import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from chartroom.server import HOST, Server, token
from memoryctl import control

CLI = Path(__file__).resolve().parents[1] / "memoryctl.py"
TOOLS = {"remember", "recall", "digest", "get_sources"}
INIT = {"protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"}}


def rpc(method, params=None, rid=1):
    message = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if rid is not None:
        message["id"] = rid
    return message


def call(name, **arguments):
    return rpc("tools/call", {"name": name, "arguments": arguments})


class HTTPTests(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.server = self.enterContext(Server(directory, port=0))
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.shutdown)

    def request(self, path, plane, body=None, expected=200, **headers):
        if plane:
            headers["Authorization"] = "Bearer " + self.server.tokens[plane]
        headers.update({"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
        client = http.client.HTTPConnection(HOST, self.server.server_port, timeout=3)
        try:
            if body is None:
                client.request("GET", path, headers=headers)
            else:
                payload = body if isinstance(body, bytes) else json.dumps(body)
                client.request("POST", path, payload, headers)
            reply = client.getresponse()
            data = reply.read()
            self.assertEqual(reply.status, expected, data)
            return json.loads(data) if data else None
        finally:
            client.close()

    def tool(self, name, **kwargs):
        result = self.request("/mcp", "mcp", call(name, **kwargs))["result"]
        self.assertFalse(result["isError"], result)
        self.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])
        return result["structuredContent"]

    def test_strict_plane_isolation(self):
        self.request("/mcp", None, rpc("ping"), 401)
        self.request("/api/pending", None, expected=401)
        self.request("/mcp", "console", rpc("initialize", INIT), 401)
        self.request("/mcp", "console", expected=401)
        for path in ("pending", "audit", "status"):
            self.request("/api/" + path, "mcp", expected=401)
        for path in ("import", "review", "pin", "forget", "stop", "history", "recall", "get_sources"):
            self.request("/api/" + path, "mcp", {}, 401)
        for name in ("review", "approve", "forget", "pin", "import_transcript", "_audit"):
            result = self.request("/mcp", "mcp", call(name))
            self.assertEqual(result["error"]["code"], -32602)
        self.assertEqual(self.request("/api/pending", "console"), [])

    def test_http_framing_and_errors(self):
        self.request("/mcp", "mcp", expected=405)
        self.request("/mcp", "mcp", rpc("ping"), 403, Origin="https://invalid.example")
        self.request("/mcp", "mcp", rpc("ping"), 400, **{"MCP-Protocol-Version": "invalid"})
        err = self.request("/mcp", "mcp", b"{", 400)
        self.assertEqual(err["error"]["code"], -32700)
        self.assertEqual(self.request("/mcp", "mcp", rpc("missing"))["error"]["code"], -32601)
        self.assertTrue(self.request("/mcp", "mcp", call("recall", layer="invalid"))["result"]["isError"])
        self.request("/api/import", "console", {"transcript": []}, 400)
        self.request("/api/import", "console", {"session_id": "demo", "transcript": "invalid"}, 400)

    def test_streamable_http_full_review_cycle(self):
        init = self.request("/mcp", "mcp", rpc("initialize", INIT))
        self.assertEqual(init["result"]["protocolVersion"], INIT["protocolVersion"])
        self.request("/mcp", "mcp", rpc("notifications/initialized", rid=None), 202)
        result = self.request("/mcp", "mcp", rpc("tools/list"), **{"MCP-Protocol-Version": "2025-06-18"})
        self.assertEqual({tool["name"] for tool in result["result"]["tools"]}, TOOLS)
        data = {"session_id": "sample", "transcript": [{"speaker": "user", "text": "Use tabs."}]}
        eid = self.request("/api/import", "console", data)["episode_ids"][0]
        plain = {"session_id": "sample", "transcript": "User: Use tabs."}
        self.assertEqual(self.request("/api/import", "console", plain)["duplicates"], 1)
        digest = self.tool("digest", silence_seconds=0)
        self.assertEqual(digest["episodes"][0]["episode_id"], eid)
        self.tool("digest", done=digest["cursor"])
        self.assertEqual(self.tool("digest")["episodes"], [])
        args = dict(content="Use tabs", memory_type="decision",
                    sources=[{"episode_id": eid, "quote": "Use tabs."}])
        proposal = self.tool("remember", **args)
        self.assertFalse(self.tool("recall")["results"])
        pending = self.request("/api/pending", "console")
        self.assertEqual(pending[0]["proposal_id"], proposal["proposal_id"])
        self.request("/api/review", "console", {"proposal_id": proposal["proposal_id"],
                                               "action": "edit_approve", "content": "Use tabs."})
        self.assertEqual(self.tool("remember", **args)["status"], "similar_found")
        mid = proposal["memory_id"]
        self.request("/api/pin", "console", {"memory_id": mid})
        item = self.tool("recall", layer="pinned", query="tabs")["results"][0]
        sources = self.tool("get_sources", memory_id=mid, revision_id=item["revision_id"])
        self.assertEqual(sources["sources"][0]["text"], "Use tabs.")
        self.request("/api/forget", "console", {"memory_id": mid})
        self.assertFalse(self.tool("recall", layer="memory")["results"])
        log = self.request("/api/audit", "console")
        self.assertEqual(log[0]["action"], "forget")


class CLITests(unittest.TestCase):
    def setUp(self):
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def run_cli(self, *args, stdin=""):
        result = subprocess.run([sys.executable, str(CLI), *args], input=stdin, capture_output=True,
                                text=True, timeout=10, env={**os.environ, "CHARTROOM_DATA_DIR": str(self.directory)})
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip()

    def test_stdio_and_import(self):
        path = self.directory / "sample.txt"
        path.write_bytes(b"Assistant: Keep the original text.\r\n")
        args = ["import", "--session-id", "demo"]
        eid = json.loads(self.run_cli(*args, str(path)))["episode_ids"][0]
        duplicate = self.run_cli(*args, "-", stdin='[{"speaker":"assistant","text":"Keep the original text."}]')
        self.assertEqual(json.loads(duplicate)["duplicates"], 1)
        messages = [rpc("initialize", INIT, "init"), rpc("notifications/initialized", rid=None),
                    rpc("tools/list"), call("digest", silence_seconds=0),
                    call("remember", content="Keep text", memory_type="fact",
                         sources=[{"episode_id": eid, "quote": "original text"}]),
                    call("recall"), call("get_sources", memory_id=1), rpc("ping")]
        data = "{\n" + "".join(json.dumps(msg) + "\n" for msg in messages)
        lines = self.run_cli("mcp-stdio", stdin=data).splitlines()
        error, init, listing, digest, pending, recalled, sources, ping = map(json.loads, lines)
        self.assertEqual(error["error"]["code"], -32700)
        self.assertEqual(init["id"], "init")
        self.assertEqual(init["result"]["serverInfo"]["name"], "chartroom")
        self.assertEqual({tool["name"] for tool in listing["result"]["tools"]}, TOOLS)
        self.assertEqual(digest["result"]["structuredContent"]["cursor"], eid)
        self.assertEqual(pending["result"]["structuredContent"]["status"], "pending")
        self.assertFalse(recalled["result"]["structuredContent"]["results"])
        self.assertTrue(sources["result"]["isError"])
        self.assertEqual(ping["result"], {})

    def test_serve_detaches_both_startup_streams(self):
        script = """
import memoryctl, sys
from unittest.mock import patch
def later(*args, **kwargs):
    print('late stdout', flush=True)
    print('late stderr', file=sys.stderr, flush=True)
with patch.object(memoryctl.Server, 'serve_forever', later):
    memoryctl.main()
"""
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = str(sock.getsockname()[1])
        result = subprocess.run([sys.executable, "-c", script, "serve", "--port", port,
                                 "--data-dir", str(self.directory)], cwd=CLI.parent,
                                capture_output=True, text=True, timeout=10, check=True)
        self.assertEqual(result.stdout.splitlines(), [f"Running at http://{HOST}:{port}"])
        self.assertEqual(result.stderr, "")

    def test_service_lifecycle(self):
        with socket.socket() as sock:
            sock.bind((HOST, 0))
            port = str(sock.getsockname()[1])
        args = ["--port", port]
        self.assertEqual(self.run_cli("status", *args), "stopped")
        self.assertIn("Running", self.run_cli("start", *args))
        try:
            self.assertEqual(self.run_cli("status", *args), "running")
            self.assertTrue(self.run_cli("token") == self.run_cli("token", "console"))
            self.assertTrue(self.run_cli("token") != self.run_cli("token", "mcp"))
            for name in ("console.token", "mcp.token"):
                self.assertEqual((self.directory / name).stat().st_mode & 0o777, 0o600)
        finally:
            self.assertEqual(self.run_cli("stop", *args), "stopped")
        self.assertEqual(self.run_cli("status", *args), "stopped")

    def test_control_does_not_send_bearer_to_another_listener(self):
        received = []

        class OtherService(BaseHTTPRequestHandler):
            def do_HEAD(self):
                received.append("Authorization" in self.headers)
                self.send_response(401)
                self.end_headers()

            def log_message(self, *args):
                pass

        token(self.directory, "console")
        with HTTPServer((HOST, 0), OtherService) as server:
            thread = threading.Thread(target=server.handle_request)
            thread.start()
            with self.assertRaises(ValueError):
                control(self.directory, server.server_port, "status")
            thread.join(2)
        self.assertEqual(received, [False])
