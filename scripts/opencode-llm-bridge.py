#!/usr/bin/env python3
"""An Anthropic-Messages bridge to a local OpenCode server.

Chloe Sentinel's LLM client speaks the Anthropic Messages API. OpenCode
speaks its own session API: create a session, send a prompt, read the
assistant's message back. This process speaks the first on one side and the
second on the other, so a Chloe Sentinel profile can point at it and every
model turn runs inside OpenCode, with OpenCode's provider, model and key —
and shows up in OpenCode's own session list and cost accounting.

    Chloe Sentinel --POST http://127.0.0.1:8790/v1/messages--> this bridge
    this bridge --OpenCode session API--> opencode serve (127.0.0.1:4099)
    opencode --provider--> minimax-coding-plan/MiniMax-M3.1-Flash

Run it:

    scripts/opencode-llm-bridge.py            # 127.0.0.1:8790 by default

Then point Chloe Sentinel at it. The panel refuses to reach a model server on
a private address unless it is allowlisted, so add the bridge's host:port to
CHLOE_SENTINEL_LLM_PRIVATE_ENDPOINTS, and register a profile in the console
(System -> LLM) with:

    format   anthropic
    model    MiniMax-M3.1-Flash
    base_url http://127.0.0.1:8790
    api_key  any non-empty value (the bridge does not check it)

Tool calling: OpenCode's API has no route that accepts a caller's tool
schemas, so tools are emulated. The tool list goes into the prompt and a
tool call is expected as a JSON object:

    {"tool": "name", "input": {...}}

which is translated back into an Anthropic `tool_use` block. That is less
reliable than a provider's native tool calling — the model has to obey the
format rather than being constrained by the API — so a full-fidelity
integration means letting OpenCode's own agent do the work.

Environment:
    OPENCODE_BASE_URL   OpenCode server          default http://127.0.0.1:4099
    OPENCODE_PASSWORD   from opencode's service.json
    OPENCODE_MODEL      model to set on a session; empty keeps OpenCode's default
    BRIDGE_PORT         port to listen on         default 8790
    BRIDGE_MODEL_NAME   model name reported to the client
"""
import base64
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OC_BASE = os.environ.get("OPENCODE_BASE_URL", "http://127.0.0.1:4099").rstrip("/")
OC_MODEL = os.environ.get("OPENCODE_MODEL", "")
BRIDGE_PORT = int(os.environ.get("BRIDGE_PORT", "8790"))
BRIDGE_MODEL = os.environ.get("BRIDGE_MODEL_NAME", "minimax-coding-plan/MiniMax-M3.1-Flash")
SERVICE_JSON = os.environ.get("OPENCODE_SERVICE_JSON", "/root/.config/opencode/service.json")


def opencode_password():
    if os.environ.get("OPENCODE_PASSWORD"):
        return os.environ["OPENCODE_PASSWORD"]
    try:
        with open(SERVICE_JSON) as fh:
            return json.load(fh)["password"]
    except Exception:
        return ""


OC_AUTH = "Basic " + base64.b64encode(
    ("opencode:" + opencode_password()).encode()).decode()

# One OpenCode session per conversation, so a tool-use loop keeps its context.
SESSIONS = {}
SESSIONS_LOCK = threading.Lock()


def oc_call(path, payload=None, method=None, timeout=300):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(
        OC_BASE + path, data=data, method=method or ("POST" if data else "GET"),
        headers={"authorization": OC_AUTH, "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode()
            return resp.status, (json.loads(body) if body.strip() else {})
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()[:400]
    except Exception as exc:  # noqa: BLE001 - reported to the caller as a 502
        return 0, str(exc)[:300]


def oc_session_for(key):
    """The OpenCode session for a conversation, created on first use."""
    with SESSIONS_LOCK:
        sid = SESSIONS.get(key)
    if sid:
        return sid
    status, created = oc_call("/api/session", {})
    sid = (created.get("data") or {}).get("id") if isinstance(created, dict) else None
    if not sid:
        raise RuntimeError("opencode: cannot create a session (%s %s)" % (status, created))
    if OC_MODEL:
        oc_call("/api/session/%s/model" % sid, {"model": {"id": OC_MODEL}})
    with SESSIONS_LOCK:
        SESSIONS[key] = sid
    return sid


def oc_ask(sid, text, wait_s=240):
    """Send a prompt and wait for the assistant's reply."""
    status, resp = oc_call("/api/session/%s/prompt" % sid, {"text": text})
    if status not in (200, 201):
        raise RuntimeError("opencode: prompt failed (%s %s)" % (status, resp))
    deadline = time.time() + wait_s
    seen = 0
    while time.time() < deadline:
        status, resp = oc_call("/api/session/%s/message" % sid)
        items = (resp.get("data") if isinstance(resp, dict) else resp) or []
        assistants = [m for m in items if isinstance(m, dict) and m.get("type") == "assistant"]
        if len(assistants) > seen:
            item = assistants[-1]
            parts = [c for c in (item.get("content") or [])
                     if isinstance(c, dict) and c.get("text")]
            if parts:
                return item, "\n".join(p["text"] for p in parts)
            seen = len(assistants)
        time.sleep(1.0)
    raise RuntimeError("opencode: no reply within %ds" % wait_s)


def render(req):
    """Flatten an Anthropic request into one prompt for OpenCode."""
    head = []
    system = req.get("system")
    if isinstance(system, str):
        head.append("System:\n" + system)
    elif isinstance(system, list):
        for block in system:
            if isinstance(block, dict) and block.get("text"):
                head.append("System:\n" + block["text"])
    tools = req.get("tools") or []
    if tools:
        head.append(
            "You can call one tool.\n\n" +
            "\n\n".join(
                "Tool: %s\nDescription: %s\nInput schema: %s"
                % (t.get("name"), t.get("description"),
                   json.dumps(t.get("input_schema") or {}))
                for t in tools))
        head.append(
            "If the tool should be called, reply with ONLY this JSON object and nothing else:\n"
            '{"tool": "<tool name>", "input": {<arguments per the schema>}}\n'
            "Do not explain it, do not use markdown, do not add any other text.")

    turns = []
    for msg in req.get("messages") or []:
        role = msg.get("role", "user")
        content = msg.get("content")
        if isinstance(content, str):
            body = content
        else:
            chunks = []
            for block in content or []:
                if not isinstance(block, dict):
                    continue
                kind = block.get("type")
                if kind == "text":
                    chunks.append(block.get("text", ""))
                elif kind == "tool_use":
                    chunks.append("[tool call %s %s]"
                                   % (block.get("name"), json.dumps(block.get("input"))))
                elif kind == "tool_result":
                    chunks.append("[tool result %s %s]"
                                   % (block.get("tool_use_id"), block.get("content")))
            body = "\n".join(chunks)
        turns.append("%s: %s" % (role.capitalize(), body))
    return "\n\n".join(head + ["\n".join(turns)])


def json_objects(text):
    """Yield every balanced JSON object in the text."""
    depth = 0
    start = None
    in_string = False
    escaped = False
    for i, ch in enumerate(text):
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            if depth == 0:
                start = i
            depth += 1
        elif ch == "}":
            if depth > 0:
                depth -= 1
                if depth == 0 and start is not None:
                    yield text[start:i + 1]
                    start = None


def conversation_key(req):
    """A stable key for one conversation.

    The Anthropic request carries the whole conversation, so the turns of one
    agent loop share a system prompt and a first user message. Keying on those
    keeps every turn of that loop in one OpenCode session, which is what makes
    the prompt cache work and keeps the latency down. Keying on the whole
    prompt instead would create a new session per turn.
    """
    system = req.get("system")
    if isinstance(system, list):
        system = " ".join(b.get("text", "") for b in system if isinstance(b, dict))
    first_user = ""
    for msg in req.get("messages") or []:
        if msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            first_user = content
        else:
            first_user = " ".join(b.get("text", "") for b in (content or [])
                                  if isinstance(b, dict) and b.get("text"))
        break
    seed = "%s||%s" % (system or "", first_user[:400])
    return hashlib.sha256(seed.encode()).hexdigest()[:32]


def parse_tool_call(text):
    """Return (name, input) when the model answered with a tool call."""
    for blob in json_objects(text):
        try:
            obj = json.loads(blob)
        except Exception:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("tool"), str):
            return obj["tool"], obj.get("input") or {}
    return None


class Bridge(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("[bridge] " + (fmt % args) + "\n")

    def _json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/health", "/healthz"):
            self._json(200, {"ok": True, "opencode": OC_BASE, "model": BRIDGE_MODEL})
            return
        self._json(404, {"error": "not found"})

    def do_POST(self):
        length = int(self.headers.get("content-length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            req = json.loads(raw or b"{}")
        except Exception:
            self._json(400, {"error": "invalid json"})
            return
        try:
            reply = self._handle(req)
        except Exception as exc:  # noqa: BLE001
            self.log_message("error: %s", exc)
            self._json(502, {"type": "error",
                             "error": {"type": "api_error", "message": str(exc)}})
            return
        if req.get("stream"):
            self._stream(reply)
        else:
            self._json(200, reply)

    def _handle(self, req):
        prompt = render(req)
        key = req.get("metadata", {}).get("session_id") or hash(prompt[:512])
        sid = oc_session_for(key)
        item, text = oc_ask(sid, prompt)
        model = item.get("model") or {}
        usage = item.get("tokens") or {}
        model_id = model.get("id") if isinstance(model, dict) else str(model)

        content = []
        stop_reason = "end_turn"
        call = parse_tool_call(text)
        if call and (not req.get("tools") or any(t.get("name") == call[0] for t in req["tools"])):
            content.append({"type": "tool_use", "id": "toolu_%s" % os.urandom(8).hex(),
                            "name": call[0], "input": call[1]})
            stop_reason = "tool_use"
        else:
            content.append({"type": "text", "text": text})
        return {
            "id": "msg_%s" % os.urandom(12).hex(),
            "type": "message",
            "role": "assistant",
            "model": model_id or BRIDGE_MODEL,
            "content": content,
            "stop_reason": stop_reason,
            "stop_sequence": None,
            "usage": {
                "input_tokens": usage.get("input", 0),
                "output_tokens": usage.get("output", 0),
                "cache_read_input_tokens": (usage.get("cache") or {}).get("read", 0),
            },
        }

    def _stream(self, reply):
        def event(name, data):
            chunk = "event: %s\ndata: %s\n\n" % (name, json.dumps(data))
            self.wfile.write(chunk.encode())
            self.wfile.flush()

        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("cache-control", "no-cache")
        self.send_header("connection", "keep-alive")
        self.end_headers()
        event("message_start", {"type": "message_start", "message": {
            "id": reply["id"], "type": "message", "role": "assistant",
            "model": reply["model"], "content": [], "stop_reason": None,
            "usage": {"input_tokens": reply["usage"]["input_tokens"], "output_tokens": 0}}})
        for i, block in enumerate(reply["content"]):
            if block["type"] == "text":
                event("content_block_start", {"type": "content_block_start", "index": i,
                                             "content_block": {"type": "text", "text": ""}})
                event("content_block_delta", {"type": "content_block_delta", "index": i,
                                              "delta": {"type": "text_delta", "text": block["text"]}})
            else:
                event("content_block_start", {"type": "content_block_start", "index": i,
                                             "content_block": {"type": "tool_use", "id": block["id"],
                                                               "name": block["name"], "input": {}}})
                event("content_block_delta", {"type": "content_block_delta", "index": i,
                                              "delta": {"type": "input_json_delta",
                                                        "partial_json": json.dumps(block["input"])}})
            event("content_block_stop", {"type": "content_block_stop", "index": i})
        event("message_delta", {"type": "message_delta",
                                "delta": {"stop_reason": reply["stop_reason"]},
                                "usage": {"output_tokens": reply["usage"]["output_tokens"]}})
        event("message_stop", {"type": "message_stop"})


def main():
    server = ThreadingHTTPServer(("127.0.0.1", BRIDGE_PORT), Bridge)
    sys.stderr.write("[bridge] anthropic->opencode on 127.0.0.1:%d -> %s (model %s)\n"
                     % (BRIDGE_PORT, OC_BASE, BRIDGE_MODEL))
    server.serve_forever()


if __name__ == "__main__":
    main()
