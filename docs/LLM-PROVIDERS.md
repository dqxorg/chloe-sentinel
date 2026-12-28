# LLM providers: how Chloe Sentinel reaches a model

Chloe Sentinel never talks to a model directly: it asks an **LLM profile** for
the next turn. A profile is a provider, a model, a base URL and a key. This
document lists the providers, how the profile is configured, and how to run the
model inside a **local OpenCode server** instead of calling a provider
directly.

---

## 1. The two ways to configure a provider

### From the environment (one global profile)

```
CHLOE_SENTINEL_LLM_PROVIDER=anthropic     # anthropic|openai|openai-responses|ollama|bedrock-gateway
CHLOE_SENTINEL_LLM_MODEL=MiniMax-M3.1-Flash
CHLOE_SENTINEL_LLM_BASE_URL=https://api.minimax.io/anthropic
ANTHROPIC_API_KEY=<the provider key>       # the anthropic provider reads this
```

`agent/provider.go` resolves this at startup; the panel logs the result
(`LLM configured from env: anthropic / MiniMax-M3.1-Flash`). A provider that
is not configured is never contacted — the panel makes no outbound request
until you choose one.

### From the console (named profiles, one per provider)

**System → LLM** holds the profiles. A profile carries the provider
(`format`), the model, the base URL, its own encrypted key, a proxy, rate
limits, timeouts and the thinking/reasoning settings. A task picks the
profiles it may use; a task with no profile cannot start.

Two rules bite when you test a profile by hand:

- **the panel refuses to reach a private address** (loopback, RFC1918, the
  metadata address) unless the exact `host:port` is listed in
  `CHLOE_SENTINEL_LLM_PRIVATE_ENDPOINTS`. A local model server therefore needs
  an allowlist entry;
- **testing a profile needs its key**. The saved key is only sent to the
  endpoint it was saved for, so a test that supplies a *different* base URL
  must also supply the key. The console's own button sends `profile_id` and
  the panel fills in the stored key, provider, model and URL for you.

---

## 2. Running the model inside a local OpenCode

OpenCode speaks its own session API — create a session, send a prompt, read
the assistant's message — not the Anthropic Messages API that Chloe
Sentinel speaks. `scripts/opencode-llm-bridge.py` is the adapter between the
two, so that every model turn runs **inside OpenCode**, with OpenCode's
provider, model and key, and shows up in OpenCode's own session list and cost
accounting.

```
Chloe Sentinel ──POST http://127.0.0.1:8790/v1/messages──▶ the bridge
the bridge ──OpenCode session API──▶ opencode serve (127.0.0.1:4099)
OpenCode ──provider──▶ minimax-coding-plan/MiniMax-M3.1-Flash
```

### Run the bridge

```bash
scripts/opencode-llm-bridge.py            # listens on 127.0.0.1:8790
```

It reads `OPENCODE_BASE_URL` (default `http://127.0.0.1:4099`), the password
from OpenCode's `service.json`, and `BRIDGE_PORT` (default `8790`).

### Point the console at it

1. Allowlist the bridge's address in the panel's environment:

   ```
   CHLOE_SENTINEL_LLM_PRIVATE_ENDPOINTS=127.0.0.1:8790
   ```

2. Add a profile in **System → LLM**:

   | Field | Value |
   |---|---|
   | format | `anthropic` |
   | model | `MiniMax-M3.1-Flash` (or whatever OpenCode's default model is) |
   | base URL | `http://127.0.0.1:8790` |
   | API key | any non-empty value — the bridge does not check it |

3. Press the profile's test button. The panel's answer comes back through the
   bridge:

   ```json
   {"ok": true, "model": "MiniMax-M3.1-Flash", "latency_ms": 1082, "reply": "OK"}
   ```

### What to expect, and the limits

- **One OpenCode session per conversation.** The bridge keys the session on the
  system prompt and the first user message, so every turn of one agent loop
  stays in one session — which is also what makes OpenCode's prompt cache
  work.
- **Tool calling is emulated, not native.** OpenCode's API has no route that
  accepts a caller's tool schemas, so the bridge puts the tool list in the
  prompt and expects `{"tool": "name", "input": {...}}`, which it translates
  into an Anthropic `tool_use` block. The model has to *obey* the format
  rather than being constrained by the API, so it is less reliable than a
  provider's native tool calling. A full-fidelity integration means letting
  OpenCode's own agent do the work, not emulating its tools.
- **Usage and cost come from OpenCode**, so the numbers in the console's
  usage view are OpenCode's accounting, not the provider's.
- The bridge is a **development and office integration**, not part of the
  product's security boundary: it is a plain HTTP proxy in front of a model
  server, it trusts everything on the loopback interface, and it holds no
  secret of its own.

---

## 3. Which provider should you use

| Situation | Use |
|---|---|
| A hosted provider you trust, with native tool calling | the provider directly (`anthropic`, `openai`) |
| A local model server (llama.cpp, vLLM, Ollama) | `ollama` or an `openai`-format profile with `CHLOE_SENTINEL_LLM_PRIVATE_ENDPOINTS` |
| You want the model to run inside an OpenCode session | the bridge above |
| A gateway with several models behind it | `bedrock-gateway` with `CHLOE_SENTINEL_LLM_CUSTOM_HEADERS` |

Keep the provider count at one per deployment, and write it down: the provider
sees every prompt, and a prompt can carry what the agent read on the target.
See [`PLAYBOOK.md`](PLAYBOOK.md) `DEF-LLM-05` for the check.
