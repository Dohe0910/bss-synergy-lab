"""Stand-in for an OpenAI-compatible model server (what Ollama and most free APIs expose), for testing the
Aider integration without downloading a model.

Answers by phase, detected from the last user message:
  diagnose  -> a plan ending in a FILES: line
  implement -> SEARCH/REPLACE edits that break the engine build on purpose, plus CANDIDATE.md
  repair    -> an edit that fixes the build
Supports streaming and non-streaming requests. Usage: python mock_openai.py PORT
"""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(sys.argv[1])
EV = "poke-engine/src/genx/evaluate.rs"

PLAN = """1. WEAKNESS: test weakness (mock).
2. CAUSE: evaluate.rs, DEFAULT_SIGMOID_SCALE.
3. FIX: test fix.
FILES: poke-engine/src/genx/evaluate.rs"""

IMPLEMENT = f"""Here is the change.

{EV}
```rust
<<<<<<< SEARCH
const DEFAULT_SIGMOID_SCALE: f32 = 0.0125;
=======
const DEFAULT_SIGMOID_SCALE: f32 = 0.0125
>>>>>>> REPLACE
```

CANDIDATE.md
```markdown
<<<<<<< SEARCH
# (one-line title)
=======
# Mock change for the Aider harness test
>>>>>>> REPLACE
```
"""

REPAIR = f"""Fixing the build.

{EV}
```rust
<<<<<<< SEARCH
const DEFAULT_SIGMOID_SCALE: f32 = 0.0125
=======
const DEFAULT_SIGMOID_SCALE: f32 = 0.0125; // mock repair
>>>>>>> REPLACE
```
"""


def answer(messages):
    last = next((m for m in reversed(messages) if m.get("role") == "user"), {})
    c = last.get("content")
    text = c if isinstance(c, str) else " ".join(p.get("text", "") for p in (c or []) if isinstance(p, dict))
    if "diagnose only" in text:
        return PLAN
    if "has a problem" in text:
        return REPAIR
    if "implement the fix" in text:
        return IMPLEMENT
    return "OK"


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        data = json.dumps({"data": [{"id": "mock-model", "object": "model"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        txt = answer(body.get("messages", []))
        with open("mock_openai_requests.log", "a") as f:
            f.write(f"{time.strftime('%H:%M:%S')} {self.path} stream={body.get('stream')} -> {txt[:40]!r}\n")
        usage = {"prompt_tokens": 100, "completion_tokens": 50, "total_tokens": 150}
        if body.get("stream"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for i in range(0, len(txt), 200):
                chunk = {"id": "x", "object": "chat.completion.chunk", "model": "mock-model",
                         "choices": [{"index": 0, "delta": {"content": txt[i:i + 200]}, "finish_reason": None}]}
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            end = {"id": "x", "object": "chat.completion.chunk", "model": "mock-model",
                   "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": usage}
            self.wfile.write(f"data: {json.dumps(end)}\n\ndata: [DONE]\n\n".encode())
        else:
            out = {"id": "x", "object": "chat.completion", "model": "mock-model", "usage": usage,
                   "choices": [{"index": 0, "message": {"role": "assistant", "content": txt}, "finish_reason": "stop"}]}
            data = json.dumps(out).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
