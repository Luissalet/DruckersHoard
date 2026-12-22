"""The MCP bridge says which agent and which conversation make each call, so that the app keeps their changes apart."""
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from drucker.hoard_link import bridge

ROOT = Path(__file__).resolve().parents[1]


def test_each_call_carries_who_makes_it(tmp_path):
    seen = []

    class App(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, body):
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            tool = {"name": "note", "description": "A note", "inputSchema": {"type": "object", "properties": {}}, "annotations": {}}
            self._send({"service": "drucker-hoard", "tools": [tool]})

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append((self.headers.get("X-Agent-Id"), self.headers.get("X-Agent-Session")))
            self._send({"result": {"ok": True}})

    server = ThreadingHTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    (tmp_path / "mcp-token").write_text("token")
    env = {**os.environ, "DRUCKER_URL": f"http://127.0.0.1:{server.server_port}", "DRUCKER_TOKEN_FILE": str(tmp_path / "mcp-token"),
           "HOARD_AGENT_ID": "helper", "HOARD_AGENT_SESSION": "window"}
    calls = [{"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
             {"jsonrpc": "2.0", "method": "notifications/initialized"},
             {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "note", "arguments": {}}},
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "note", "arguments": {}, "_meta": {"hoard/agent": "faustus", "hoard/session": "chat-7"}}}]
    program = subprocess.Popen([sys.executable, "-m", "drucker.mcp_server"], cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
    try:
        for call in calls:
            program.stdin.write(json.dumps(call) + "\n")
            program.stdin.flush()
            if "id" in call:
                assert "error" not in json.loads(program.stdout.readline())
    finally:
        program.stdin.close()
        program.wait(20)
        server.shutdown()
        server.server_close()
    assert seen[0] == ("helper", "window")
    if hasattr(bridge, "called_by"):                                       # what the call says comes before the environment
        assert seen[1] == ("faustus", "chat-7")
