#!/usr/bin/env python3
"""Chartroom local service and transcript import."""

import argparse
import http.client
import json
import os
import secrets
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

from chartroom.engine import Engine
from chartroom.mcp import stdio
from chartroom.sentinel import Sentinel
from chartroom.server import HOST, PORT, Server, service_proof, token


def control(directory, port, command):
    if not (directory / "console.token").exists():
        return False
    client = http.client.HTTPConnection(HOST, port, timeout=2)
    credential = token(directory, "console")
    challenge = secrets.token_hex(32)
    try:
        client.request("HEAD", "/api/status", headers={"X-Chartroom-Challenge": challenge})
        reply = client.getresponse()
        reply.read()
        proof = reply.getheader("X-Chartroom-Proof", "")
        if reply.status != 401 or not secrets.compare_digest(
            proof.encode(), service_proof(credential, port, challenge).encode()
        ):
            raise ValueError("The listener is not this Chartroom service")
        client.auto_open = False  # Only send credentials on this verified connection.
        headers = {"Authorization": "Bearer " + credential, "Content-Type": "application/json"}
        if command == "status":
            client.request("GET", "/api/status", headers=headers)
        else:
            client.request("POST", "/api/stop", body=b"{}", headers=headers)
        reply = client.getresponse()
        if reply.status != 200:
            raise ValueError("Could not authenticate local Chartroom service")
        return json.loads(reply.read())["status"]
    except ConnectionRefusedError:
        return False
    finally:
        client.close()


def start(directory, port):
    process = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "serve", "--port", str(port),
         "--data-dir", str(directory)],
        start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT, text=True,
    )
    with process.stdout:
        line = process.stdout.readline().strip()
    if not line.startswith("Running "):
        process.wait(timeout=5)
        raise ValueError(line or "Service failed to start")
    print(line)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("start", "serve", "stop", "status", "token", "import", "mcp-stdio", "sentinel"):
        sub = commands.add_parser(name)
        sub.add_argument("--data-dir", type=Path, default=os.getenv(
            "CHARTROOM_DATA_DIR", Path(__file__).resolve().parent / "data"))
        if name in ("start", "stop", "status", "serve"):
            sub.add_argument("--port", type=int, default=PORT)
        elif name == "sentinel":
            sub.add_argument("message", help="Incoming user message")
            sub.add_argument("--recent-turns", type=json.loads, default=[], help="JSON array")
            sub.add_argument("--mode", choices=("live", "shadow"))
        elif name == "token":
            sub.add_argument("plane", choices=("console", "mcp"), nargs="?", default="console")
        elif name == "import":
            sub.add_argument("file", help="UTF-8 JSON array or Speaker: text transcript, or - for stdin")
            sub.add_argument("--session-id", required=True)
    args = parser.parse_args()
    os.umask(0o077)
    directory = args.data_dir.resolve()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    command = args.command
    if hasattr(args, "port") and not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    if command == "start":
        start(directory, args.port)
    elif command == "serve":
        with Server(directory, args.port) as server:
            print(f"Running at http://{HOST}:{args.port}", flush=True)
            # The parent closes its startup pipe immediately after readiness.
            with open(os.devnull, "wb") as sink:
                for stream in (sys.stdout, sys.stderr):
                    os.dup2(sink.fileno(), stream.fileno())
            server.serve_forever(poll_interval=0.1)
    elif command in ("status", "stop"):
        status = control(directory, args.port, command)
        if status == "stopping":
            for _ in range(50):
                time.sleep(0.05)
                try:
                    if not control(directory, args.port, "status"):
                        break
                except (ConnectionResetError, http.client.RemoteDisconnected):
                    break
            else:
                raise ValueError("Timed out waiting for shutdown")
            status = "stopped"
        print(status or "stopped")
    elif command == "token":
        print(token(directory, args.plane))
    else:
        with Engine(directory / "chartroom.sqlite3") as engine:
            if command == "mcp-stdio":
                stdio(engine)
            elif command == "sentinel":
                print(json.dumps(Sentinel(engine).check(args.message, args.recent_turns, args.mode)))
            else:
                raw = sys.stdin.buffer.read() if args.file == "-" else Path(args.file).read_bytes()
                print(json.dumps(engine.import_transcript(raw.decode("utf-8-sig"), args.session_id)))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, sqlite3.Error, http.client.HTTPException, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
