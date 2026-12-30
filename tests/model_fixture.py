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
            assert body["model"] in ("fixture", "strict") and "Authorization" not in self.headers
        # "strict" mimics models that refuse the older request parameters.
        if body["model"] == "strict" and ("max_tokens" in body or "temperature" in body):
            self.send_error(400, "Unsupported parameter: max_tokens")
            return
        limit = body["max_completion_tokens" if body["model"] == "strict" else "max_tokens"]
        system, user = body["messages"]
        assert system["role"] == "system" and user["role"] == "user"
        if user["content"] == "wait":
            time.sleep(2)
        output = "Mira — Thursday" if "Mira" in user["content"] else "Unassigned"
        # About 900 and 10,000 tokens, counting four characters to a token.
        long = "x " * 1800 if "long answer" in user["content"] else ""
        if "endless answer" in user["content"]:
            long = "x " * 20000
        output = long or output
        if system["content"].startswith("Skill-Share authoring "):
            action = system["content"].split()[2]
            output = json.dumps({
                "cases": {"cases": [{"input": "Mira sample", "contains": ["Mira"]}]},
                "plan": {"plan": [{"path": "refs/sample.txt", "purpose": "Show an example"}]},
                "resource": {"content": long or "Example reference"},
                "repair": {"content": "Repaired instructions"},
            }[action])
        finish = "stop"
        if len(output) > limit * 4:
            output, finish = output[:limit * 4], "length"
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps({"choices": [{"message": {"role": "assistant", "content": output},
                                                 "finish_reason": finish}]}).encode())


HTTPServer(("", 8080), Fixture).serve_forever()
