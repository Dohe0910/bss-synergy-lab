"""Stand-in for Google's Gemini API, for testing the Gemini CLI integration without a Google account.

Serves streamGenerateContent / generateContent / countTokens. The main conversation follows a script of
tool calls (one per model turn); any side request (e.g. a "next speaker" check) gets a short JSON answer.
Every request is logged to requests.jsonl next to this file.

Usage: python mock_gemini.py PORT SCRIPT.json
SCRIPT.json: list of steps; each step is {"call": {"name": ..., "args": {...}}} or {"text": "..."}.
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1])
SCRIPT = json.load(open(sys.argv[2]))
LOG = os.path.join(os.path.dirname(os.path.abspath(sys.argv[2])), "requests.jsonl")


def step_for(body):
    """Script step = number of model turns already in the conversation that were tool calls."""
    contents = body.get("contents", [])
    n = sum(1 for c in contents if c.get("role") == "model")
    return min(n, len(SCRIPT) - 1)


def response_for(step):
    s = SCRIPT[step]
    if "call" in s:
        parts = [{"functionCall": s["call"]}]
    else:
        parts = [{"text": s["text"]}]
    return {"candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP", "index": 0}],
            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20, "totalTokenCount": 120},
            "modelVersion": "mock"}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj, sse=False):
        self.send_response(code)
        if sse:
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(("data: " + json.dumps(obj) + "\r\n\r\n").encode())
        else:
            data = json.dumps(obj).encode()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    def do_GET(self):
        with open(LOG, "a") as f:
            f.write(json.dumps({"method": "GET", "path": self.path}) + "\n")
        self._send(200, {"models": [{"name": "models/gemini-mock"}]})

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(n)
        try:
            body = json.loads(raw or b"{}")
        except Exception:
            body = {}
        with open(LOG, "a") as f:
            f.write(json.dumps({"path": self.path, "body": body})[:20000] + "\n")
        if SCRIPT and "error_status" in SCRIPT[0]:
            code = SCRIPT[0]["error_status"]
            return self._send(code, {"error": {"code": code, "message": "Resource has been exhausted (e.g. check quota).",
                                               "status": "RESOURCE_EXHAUSTED"}})
        if ":countTokens" in self.path:
            return self._send(200, {"totalTokens": 100})
        cfg = body.get("generationConfig") or body.get("generation_config") or {}
        has_tools = bool(body.get("tools"))
        if not has_tools or cfg.get("responseMimeType") == "application/json":
            # side request (routing, next-speaker check, summaries): short, valid answer
            txt = json.dumps({"next_speaker": "user", "reasoning": "done", "model_choice": "flash",
                              "complexity_reasoning": "simple", "complexity_score": 10})
            resp = {"candidates": [{"content": {"role": "model", "parts": [{"text": txt}]}, "finishReason": "STOP",
                                    "index": 0}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5,
                                                                   "totalTokenCount": 15}}
        else:
            resp = response_for(step_for(body))
        self._send(200, resp, sse="streamGenerateContent" in self.path)


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
