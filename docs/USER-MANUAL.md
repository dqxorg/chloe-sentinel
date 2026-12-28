# Operator manual

How to run one engagement with Chloe Sentinel, from an empty box to a verified
finding. Every step says what to do, where to click, and **what you should see
if it worked**.

- **What the app is** — an autonomous penetration-testing panel: you give it a
  target and a goal, it plans, runs tools, and records evidence.
- **The console** — the web UI at `http://localhost:1234`.
- **Deeper reading** — [`PLAYBOOK.md`](PLAYBOOK.md) (the attack and defence
  scenarios), [`LOCAL-RUN.md`](LOCAL-RUN.md) (running it), [`OPS.md`](OPS.md)
  (operations), [`SANDBOX.md`](SANDBOX.md) (the sandbox).

---

## 0. Before you start

You need three things:

| | |
|---|---|
| **A model** | an LLM provider key, or a local model server. The app makes **no** outbound request until you configure one (see step 3) |
| **Docker** | the agent's commands run in worker containers. Without it, tasks cannot start |
| **A target you may test** | written authorisation. The scope you write in step 4 *is* your authorisation boundary |

Check the two things that matter before you type anything:

```bash
docker images | grep chloe-sentinel     # worker + egress-proxy images
curl -s http://127.0.0.1:1234/api/health   # {"ok":true}
```

---

## 1. Start the panel

**With Compose (the supported way):**

```bash
./install.sh            # or: docker compose up -d
```

**From a build (no Compose):**

```bash
./build.sh
go build -o dist/chloe-sentinel-runner ./cmd/chloe-sentinel-runner
docker build -f Dockerfile.worker        -t chloe-sentinel-worker:local .
docker build -f Dockerfile.egress-proxy -t chloe-sentinel-egress-proxy:local .
scripts/run-local.sh &                   # the panel
scripts/run-runner.sh &                  # the runner
```

**You should see** in the panel's log:

```
Chloe Sentinel backend listening ... addr=127.0.0.1:1234
[sandbox] connected to chloe-sentinel-runner runner_url=... workers=0
```

and a setup token printed once:

```
[auth] no admin password is set. Setup token for the /setup page: <token>
```

**Open** <http://localhost:1234>. You land on `/setup`.

---

## 2. Set the admin password

On the **/setup** page: paste the setup token from the log, enter a new
password (at least 12 characters) twice, submit.

**You should see** the console, with the sidebar (Tasks, Assets, Agents, LLM,
Settings, …) and no login prompt afterwards — the token is one-time.

> The panel keeps its key files (`secret.key`, `jwt.key`) next to its own
> binary. Back them up with the database; losing them means losing every
> session and every encrypted secret.

---

## 3. Connect the model

**System → LLM** → add a profile:

| Field | Value |
|---|---|
| format | `anthropic` (or `openai`, `openai-responses`, `ollama`, `bedrock-gateway`) |
| model | the model id, e.g. `MiniMax-M3.1-Flash` |
| base URL | the provider endpoint |
| API key | the provider key |

Press the profile's **test** button.

**You should see** `{"ok": true, "model": "...", "reply": "OK"}` — with a
latency of a second or two.

Notes:

- the panel refuses to reach a **private address** (loopback, RFC1918) unless
  the exact `host:port` is in `CHLOE_SENTINEL_LLM_PRIVATE_ENDPOINTS` — that is
  what you need for a local model server;
- testing a profile **by hand** needs its key; testing it from the list view
  sends only the profile id and the panel fills in the stored key, endpoint and
  model for you;
- to run the model inside a local OpenCode, see
  [`LLM-PROVIDERS.md`](LLM-PROVIDERS.md).

---

## 4. Define the scope

**Assets → Add company** → name it → fill the **asset scope**, one entry per
line:

```
example.com
10.20.0.7
```

The scope is the list of things a task may touch. It accepts a domain, a
wildcard domain (`*.example.com`), an IP, or a CIDR (`10.20.0.0/16`), and it
refuses the sloppy ones (a public suffix, a `/8`, a dash range).

**You should see** the company listed with its scope; the console claims the
assets that match it.

Why this is the important step:

- what you write becomes the task's **approved egress** — hosts inside it are
  contacted without a prompt, hosts outside it stop at the **target gate** and
  wait for you;
- what the *agent* discovers on its own is **not** approved. It is recorded,
  but the agent cannot reach it until you approve it;
- **a task with no scope denies all egress**. The scope is the permission, not
  a filter applied afterwards.

---

## 5. Write the task

**Tasks → New task.** The fields that matter:

| Field | What to write |
|---|---|
| Name | a short handle, e.g. `homepage` |
| Description | context for the agent and for you later |
| **Goal** | the objective, in one paragraph |
| Linked company asset scope | the company from step 4 |
| LLM profile | the profile from step 3 (or leave it to use the default) |
| Task timeout (minutes) | a ceiling, e.g. 30 |
| Network target gate | **on** (it is on by default for a scoped task) |
| Coverage | on for a first sweep of a wide scope, off when you need care |

**The goal has a contract**, and the panel enforces it:

- at least **80 characters**;
- it must name **the target** and **what counts as success**;
- it must not be empty of substance — "reply READY" is refused, because there
  is nothing to dispatch.

A good goal:

> Target: https://example.com (the domain example.com is in this task's
> scope). Use the Bash tool to run: `curl -s -o /dev/null -w %{http_code}
> https://example.com`, and record the HTTP status code you get back. Success
> = the status code returned by that command, recorded as a task fact, with the
> command and its raw output as evidence.

**You should see** the task appear in the list with status *queued*, then
*running*.

---

## 6. Watch it work

The loop is: **planner → worker → tools → evidence → goals**.

- The **planner** reads the goal and splits it into goals and **intents**;
- a **worker** claims an intent and runs the tools;
- every tool call is recorded as **activity**; what the agent observed becomes
  a **fact**, and what matters becomes a **finding**;
- the planner repeats until the goals are proven or the deadline arrives.

Useful tabs on the task page:

| Tab | Shows |
|---|---|
| Overview | the goal list and its progress, the plan, the summary |
| Graph | the exploration graph (assets, facts, findings) |
| Coverage | which parts of the surface were covered |
| Assets | what was found (hosts, services, credentials) |
| Findings | the findings, with their evidence |
| Retests | the clean-room retests |
| Report | the report view |

**You should see** the task move *running → done*, and the goal list go from
open to met.

Two messages that look like failures but are the app working:

- `planning made no dispatchable progress` — the planner had nothing useful to
  dispatch. Usually the goal is too vague; sharpen it.
- `intent declares no capability gains (shadow capability ledger)` — the
  intent was flagged as not adding a new capability. Harmless, but it often
  means the agent repeated a step it had already done.

---

## 7. Read the results

A finding is worth something only if it can be replayed. Each one carries the
request, the response, the asset, and the comparison that proves the impact.

Check, in this order:

1. **The evidence** — is there a request and a response, or only a claim?
2. **The impact** — an information leak is not an account takeover; fix the
   wording if it overstates.
3. **The provenance** — a finding whose evidence is a *confirmed, observed*
   tool output bound to recorded activity is strong; one that says *inferred*
   or *unverified* is a hypothesis.

Verify it before you act on it: the **retest** runs the recorded exchange in
a separate session (see [`clean-room-retest.md`](clean-room-retest.md)). A
finding that does not reproduce is not a finding.

Traffic capture is what binds a finding to the traffic that produced it. If
findings come back with unverified provenance, turn **traffic capture on**
(System → Settings) and run the task again.

---

## 8. Fix and retest

Fix what you found, then re-run **the same task with the same goal and the
same scope**. The retest is the point: a defence that is not verified is a
hope. Reuse the task, or copy the goal text — the goal is what makes the two
runs comparable.

---

## 9. Report

**Findings → export** for the finding list, the **Report** tab for the
narrative, and the traffic capture for the raw exchanges. Keep the evidence:
an assessor who reports only the interesting results leaves the reader
guessing about the rest.

Also note what you did **not** test, and which hosts the target gate stopped.

---

## 10. Shut down and housekeep

```bash
pkill -f 'chloe-sentinel-linux-amd64'    # the panel
pkill -f 'dist/chloe-sentinel-runner'     # the runner
docker ps -a                              # any worker left behind
```

Back up the database **and** the key directory next to the binary — together
they hold everything. `data/` holds the task transcripts, the traffic index
and the egress audit trail; `data/egress-audit/<task>/egress.jsonl` is the
record of what the proxy allowed.

---

## Settings cheat-sheet

| Setting | Effect | Safe default |
|---|---|---|
| Traffic capture | records the exchanges; findings can bind to them | **on** for assessments |
| Network target gate | stops a task outside its scope and asks | **on** |
| Egress proxy | restricts a task's outbound traffic | on in Compose (`docker-compose.egress.yml`) |
| Task budget (tokens / USD) | the ceiling for one task | set one |
| Task timeout | the deadline | set one |
| Coverage | breadth against cost | off for careful work |
| Web search backend | sends queries to a third-party engine | **off** |
| Update check | asks our release API | off |
| LLM profile | the provider that sees every prompt | one, chosen on purpose |
| Noise profile | request rate and jitter towards targets | off |

---

## Troubleshooting

| What you see | Why | What to do |
|---|---|---|
| `goal is too short to carry a testable objective (min 80 chars)` | the goal contract | name the target and the success condition; 80+ characters |
| `runner is currently unavailable; tasks will be refused` | no healthy runner | start `scripts/run-runner.sh`; check `docker images` for the worker image |
| `sandbox runner unavailable (CHLOE_SENTINEL_SANDBOX=required)` | the runner is not answering on `CHLOE_SENTINEL_RUNNER_URL` | the URL must match where the runner listens, and the token must match |
| `no API key provided: the saved key is only sent through its saved endpoint` | you tested a profile by hand with a different URL | pass the key, or test from the list view (it sends the profile id) |
| `the model list and the connection test only reach public addresses` | a private model server | add `host:port` to `CHLOE_SENTINEL_LLM_PRIVATE_ENDPOINTS` |
| `traffic capture upstream unavailable` / the worker's CONNECT gets 502 | the worker cannot reach the panel's recording proxy | with Compose the capture network handles it; otherwise leave `CHLOE_SENTINEL_CAPTURE_UPSTREAM` empty (traffic is then not recorded) or point it at an address the worker can reach |
| `planning made no dispatchable progress` | the goal is too vague, or every step is already done | sharpen the goal, or let the planner wait on a prerequisite |
| a fact comes back *inferred* / *unverified* | the finding could not be bound to captured traffic | turn traffic capture on and run the task again |
| `could not extend file ...: No space left on device` | the disk filled up | free space; the worker image alone is ~700 MB |
| the panel will not start: `isolation self-test failed` | the agent could reach the server's secrets | fix the isolation, or run the deliberately degraded mode on a throwaway host |
| the update check or a search engine shows up in your egress | a feature is on | it is off by default — check Settings |

---

## Where the rest lives

| | |
|---|---|
| [`PLAYBOOK.md`](PLAYBOOK.md) | every attack and defence scenario, with the prompt to paste |
| [`SECURITY-AUDIT.md`](SECURITY-AUDIT.md) | what this fork connects to, and how it was checked |
| [`LLM-PROVIDERS.md`](LLM-PROVIDERS.md) | providers, profiles, the local OpenCode bridge |
| [`LOCAL-RUN.md`](LOCAL-RUN.md) | running it without Compose |
| [`SANDBOX.md`](SANDBOX.md) | the worker sandbox, egress, DNS, Landlock |
| [`OPS.md`](OPS.md) | backups, upgrades, key rotation |
| [`FORK.md`](../FORK.md) | what changed against upstream, and the AGPL obligations |
