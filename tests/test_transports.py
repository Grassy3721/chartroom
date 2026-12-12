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

from chartroom.engine import Engine
from chartroom.transcript import instant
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


    def test_public_console_assets_only(self):
        for path, content_type, marker in (("/", "text/html", "Approval Console"),
                                           ("/console.css", "text/css", ".chart"),
                                           ("/console.js", "text/javascript", "sessionStorage")):
            client = http.client.HTTPConnection(HOST, self.server.server_port, timeout=3)
            try:
                client.request("GET", path)
                reply = client.getresponse()
                self.assertEqual(reply.status, 200)
                self.assertIn(content_type, reply.getheader("Content-Type"))
                self.assertIn("frame-ancestors 'none'", reply.getheader("Content-Security-Policy"))
                body = reply.read().decode()
                self.assertIn(marker, body)
                self.assertNotIn("localStorage", body)
                self.assertFalse(any(value in body for value in self.server.tokens.values()))
            finally:
                client.close()
        self.request("/../schema.sql", None, expected=404)
        self.request("/console.token", None, expected=404)
        self.request("/", None, expected=403, Origin="https://example.org")

    def test_extended_plane_isolation(self):
        for plane in (None, "mcp"):
            for path in ("memories?status=all", "episodes", "recall-log", "sentinel/config",
                         "get_sources?memory_id=1", "history?memory_id=1"):
                self.request("/api/" + path, plane, expected=401)
            for path in ("memories/edit", "recall_state", "memories/change", "sentinel/config",
                         "sentinel/check", "get_sources"):
                self.request("/api/" + path, plane, {}, 401)
        for name in ("edit", "set_recall", "change", "review_sources", "memories", "sentinel", "history"):
            result = self.request("/mcp", "mcp", call(name))
            self.assertEqual(result["error"]["code"], -32602)
        # Agent arguments cannot opt into the reviewer's source visibility.
        self.assertTrue(self.request("/mcp", "mcp",
                        call("get_sources", memory_id=1, reviewer=True))["result"]["isError"])

    def api(self, path, body=None, expected=200):
        return self.request("/api/" + path, "console", body, expected)

    def test_console_filters_direct_change_and_forgotten_evidence(self):
        ids = self.api("import", {"session_id": "one", "transcript":
                                  "User: Blue labels.\nUser: Green labels."})["episode_ids"]
        self.api("import", {"session_id": "two", "transcript": "User: Blue."})
        self.assertEqual(self.api("episodes?query=blue&session_id=one")["total"], 1)
        self.assertEqual(self.api("episodes?limit=1&offset=1")["results"][0]["episode_id"], ids[1])
        self.api("episodes?limit=0", expected=400)
        proposal = self.tool("remember", content="Blue labels", memory_type="fact",
                             sources=[{"episode_id": ids[0], "quote": "Blue labels."}])
        mid = proposal["memory_id"]
        self.api("review", {"proposal_id": proposal["proposal_id"], "action": "approve"})
        self.api("pin", {"memory_id": mid})
        first = self.api("memories?memory_type=fact&query=bLUe&pinned=true")
        self.assertEqual(first["total"], 1)
        self.assertEqual(first["results"][0]["source_count"], 1)
        self.assertEqual(self.api("memories?pinned=false")["total"], 0)
        change = {"memory_id": mid, "content": "Green labels", "revision_id": first["results"][0]["revision_id"]}
        self.api("memories/change", {**change, "sources":[{"episode_id":ids[1],"quote":"invalid"}]}, 400)
        self.assertEqual(len(self.api("history", {"memory_id": mid})), 1)
        self.api("memories/change", {**change, "sources":[{"episode_id":ids[1],"quote":"Green"}]})
        self.api("memories/change", change, 400)
        self.assertEqual(self.api("audit")[0]["action"], "change")
        old, latest = self.api(f"history?memory_id={mid}")
        self.assertEqual(old["valid_to"], latest["valid_from"])
        self.assertEqual(self.tool("recall", layer="pinned")["results"][0]["content"], "Green labels")
        self.api("forget", {"memory_id": mid})
        self.assertEqual(self.api("memories")["total"], 0)
        forgotten = self.api("memories?status=forgotten")
        self.assertEqual(forgotten["counts"]["forgotten"], 1)
        self.assertEqual(forgotten["results"][0]["revision_count"], 2)
        for revision, eid in zip((old, latest), ids):
            rid = revision["revision_id"]
            self.assertEqual(self.api(f"get_sources?revision_id={rid}")["sources"][0]["episode_id"], eid)
            self.assertTrue(self.request("/mcp", "mcp", call("get_sources", revision_id=rid))["result"]["isError"])
        self.assertEqual(self.api("get_sources", {"memory_id":mid})["sources"][0]["quote"], "Green")

    def seed_memory(self):
        eid = self.api("import", {"session_id":"sample", "transcript":"User: Copper labels."})["episode_ids"][0]
        item = self.tool("remember", content="Copper labels", memory_type="fact",
                         sources=[{"episode_id":eid,"quote":"Copper labels."}])
        self.assertEqual(self.api("pending")[0]["sources"][0]["text"], "Copper labels.")
        return self.api("review", {"proposal_id":item["proposal_id"], "action":"approve"})

    def test_pause_and_reenable_across_transports(self):
        mid = self.seed_memory()["memory_id"]
        self.api("sentinel/config", {"recent_hours":0})
        self.api("pin", {"memory_id":mid})
        self.assertEqual(self.api("memories?state=pinned")["total"], 1)
        self.assertEqual(self.api("memories?state=active")["total"], 1)
        self.api("recall_state", {"memory_id":mid, "enabled":False})
        self.assertEqual(self.api("audit")[0]["action"], "recall_state")
        self.api("pin", {"memory_id":mid}, 400)
        for layer in ("auto","memory","pinned"):
            self.assertFalse(self.tool("recall", layer=layer, query="Copper")["results"])
        self.assertEqual(len(self.tool("recall", layer="episode", query="Copper")["results"]), 1)
        self.assertIsNone(self.api("sentinel/check", {"mode":"live","message":"Copper"})["injected"])
        for state in ("active","pinned","forgotten"):
            self.assertEqual(self.api(f"memories?state={state}")["total"], 0)
        for state in ("retained","recall_off","paused","all"):
            item = self.api(f"memories?state={state}")["results"][0]
            self.assertFalse(item["recall_enabled"])
            self.assertEqual(item["status"], "confirmed")
            self.assertEqual(item["source_count"], 1)
        self.api("recall_state", {"memory_id":mid, "enabled":True})
        self.assertEqual(self.tool("recall", query="Copper")["results"][0]["memory_id"], mid)
        self.assertFalse(self.api("memories?state=pinned")["total"])
        self.assertEqual(self.api("sentinel/check", {"mode":"live","message":"Copper"})["decision"], "injected")

    def test_edit_in_place_updates_fts_type_and_audit(self):
        item = self.seed_memory()
        mid = item["memory_id"]
        initial = self.api(f"history?memory_id={mid}")[0]
        self.api("memories/edit", {"memory_id":mid, "content":"Cobalt labels",
                                   "memory_type":"hypothetical", "mode":"correction"})
        history = self.api(f"history?memory_id={mid}")
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["valid_from"], initial["valid_from"])
        self.assertEqual(history[0]["revision_id"], initial["revision_id"])
        self.assertFalse(self.tool("recall", query="Copper")["results"])
        result = self.tool("recall", query="Cobalt", memory_type="hypothetical")
        self.assertIn("warning", result["results"][0])
        self.assertEqual(self.tool("get_sources", memory_id=mid)["sources"][0]["quote"], "Copper labels.")
        entry = self.api("audit")[0]
        self.assertEqual(entry["action"], "correction")
        self.assertEqual([entry["details"][key] for key in ("before","after","before_type","after_type")],
                         ["Copper labels","Cobalt labels","fact","hypothetical"])
        self.api("memories/edit", {"memory_id":mid, "content":"Silver labels", "memory_type":"decision"})
        old, latest = self.api(f"history?memory_id={mid}")
        self.assertEqual(old["valid_to"], latest["valid_from"])
        self.assertEqual([old["memory_type"], latest["memory_type"]], ["hypothetical","decision"])
        self.assertEqual(self.tool("recall", query="Silver")["results"][0]["memory_type"], "decision")

    def test_filters_use_revision_or_nomination_time(self):
        with Engine(self.server.path, clock=lambda: instant("2025-02-02T23:59:59.999999Z")) as engine:
            eid = engine.import_transcript("User: Example", "range")["episode_ids"][0]
            sources = [{"episode_id":eid,"quote":"Example"}]
            approved = engine.remember("Release labels", "fact", sources)
            engine.remember("Release date", "event", sources)
            engine.clock = lambda: instant("2025-02-03T00:00:00Z")
            engine.review(approved["proposal_id"], "approve")
        self.assertEqual(self.api("memories?state=pending&since=2025-02-02&until=2025-02-02")["total"], 1)
        self.assertEqual(self.api("memories?state=active&until=2025-02-02")["total"], 0)
        self.assertEqual(self.api("memories?state=active&query=release&memory_type=fact"
                                  "&since=2025-02-03&until=2025-02-03")["total"], 1)
        self.assertEqual(self.api("memories?state=all&since=2025-02-04")["total"], 0)
        self.api("memories?since=2025-02-02&until=2025-02-01", expected=400)
        self.api("memories?state=invalid", expected=400)

    def test_sentinel_end_to_end(self):
        self.api("import", {"session_id":"demo", "transcript":"User: Use blue labels.\nUser: Use green labels."})
        first, second = self.tool("digest", silence_seconds=0)["episodes"]

        def nominate(episode, **params):
            return self.tool("remember", memory_type="decision", content=episode["text"],
                             sources=[{"episode_id":episode["episode_id"], "quote":episode["text"]}], **params)

        item = nominate(first)
        self.api("review", {"proposal_id":item["proposal_id"], "action":"approve"})
        self.assertEqual(nominate(second)["status"], "similar_found")
        rejected = nominate(second, resolve="new")
        self.api("review", {"proposal_id":rejected["proposal_id"], "action":"reject"})
        self.assertEqual(self.api("memories?status=rejected")["total"], 1)
        changed = nominate(second, resolve="change", memory_id=item["memory_id"])
        self.api("review", {"proposal_id":changed["proposal_id"], "action":"approve"})
        self.assertEqual(self.api("sentinel/config")["mode"], "shadow")
        self.api("sentinel/config", {"api_key":"invalid"}, 400)
        self.api("sentinel/config", {"recent_hours":0})
        self.assertEqual(self.api("sentinel/config")["recent_hours"], 0)
        message = {"message":"Remember green labels?"}
        self.assertEqual(self.api("sentinel/check", message)["decision"], "shadow_match")
        live = self.api("sentinel/check", {**message,"mode":"live"})
        self.assertEqual(live["injected"]["content"], second["text"])
        self.api("sentinel/check", message)
        log = self.api("recall-log?limit=3")
        self.assertEqual([row["decision"] for row in log], ["cooldown_blocked","injected","shadow_match"])
        self.assertEqual(log[1]["selected_memory_id"], item["memory_id"])
        self.assertEqual(log[0]["listen_output"]["source"], "local")
        self.assertTrue(log[0]["candidates_json"][0]["cooldown"])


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

    def test_sentinel_cli(self):
        result = json.loads(self.run_cli("sentinel", "Remember blue labels?", "--recent-turns",
                                        '[{"role":"user","content":"Labels"}]', "--mode", "live"))
        self.assertEqual(result["mode"], "live")
        self.assertIsNone(result["injected"])
        self.assertEqual(result["decision"], "withheld")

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
