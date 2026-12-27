"""Deterministic protocol fixture, mounted only by tests/fixture.yaml."""
import json
import time
from http.server import BaseHTTPRequestHandler, HTTPServer


class Fixture(BaseHTTPRequestHandler):
    def do_POST(self):
        assert self.path == "/v1/chat/completions"
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if body["model"] == "redirect":
            self.send_response(307)
            self.send_header("Location", "http://model:8080/v1/chat/completions")
            self.end_headers()
            return
        if body["model"] in ("keyed", "rotated"):
            if self.headers.get("Authorization") != "Bearer fixture-" + body["model"]:
                self.send_error(403)
                return
        else:
            assert body["model"] == "fixture" and "Authorization" not in self.headers
        system, user = body["messages"]
        assert system["role"] == "system" and user["role"] == "user"
        if user["content"] == "wait":
            time.sleep(2)
        output = "Mira — Thursday" if "Mira" in user["content"] else "Unassigned"
        if system["content"].startswith("Skill-Share authoring "):
            action = system["content"].split()[2]
            output = json.dumps({
                "cases": {"cases": [{"input": "Mira sample", "contains": ["Mira"]}]},
                "plan": {"plan": [{"path": "refs/sample.txt", "purpose": "Show an example"}]},
                "resource": {"content": "Example reference"},
                "repair": {"content": "Repaired instructions"},
            }[action])
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"choices": [{"message": {"role": "assistant", "content": output},
                                                 "finish_reason": "stop"}]}).encode())


HTTPServer(("", 8080), Fixture).serve_forever()
