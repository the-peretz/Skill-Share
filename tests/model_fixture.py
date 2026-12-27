"""Deterministic protocol fixture, mounted only by tests/fixture.yaml."""
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class Fixture(BaseHTTPRequestHandler):
    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert body["model"] == "fixture"
        system, user = body["messages"]
        assert system["role"] == "system" and user["role"] == "user"
        if user["content"] == "wait":
            time.sleep(2)
        output = "Mira — Thursday" if "Mira" in user["content"] else "Unassigned"
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"choices": [{"message": {"role": "assistant", "content": output},
                                                 "finish_reason": "stop"}]}).encode())


HTTPServer(("", 8080), Fixture).serve_forever()
