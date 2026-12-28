# Chloe Sentinel — Security Audit

What this fork is, what it connects to, what it inherits from public code, and
what was changed to make it safe. Everything here was checked against the
running instance and the tree at commit `129f6cee` (2026-12-28).

Companion documents: [`PLAYBOOK.md`](PLAYBOOK.md) (the scenarios this audit
defends against) and [`FORK.md`](../FORK.md) (what we changed relative to
upstream, and the AGPL obligations that come with it).

---

## 1. Provenance

| | |
|---|---|
| Origin | a fork of `github.com/BaaRai/ARTEX` (upstream, AGPL-3.0) |
| Our repository | `github.com/dqxorg/chloe-sentinel` |
| Upstream remote | `upstream`, fetch enabled, **push disabled** |
| Our module path | `github.com/dqxorg/chloe-sentinel` — not upstream's |
| Licence | AGPL-3.0, upstream's `LICENSE` and copyright notices intact |
| Upstream code | inherited, not rewritten; every change is a separate commit |

The rebrand moved every identifier we own (module path, environment prefix,
image namespace, database identity, wire contracts, bot handles, repository
URLs) to names under our control. Behaviour is upstream's, except where
Part 8 lists a fix.

**What we inherit by definition:** upstream's Go and TypeScript source, its
dependency set, its test fixtures, and one upstream module
(`github.com/BaaRai/Norma`, pinned to the released `v0.4.15` through a
`replace` directive, so the version is immutable). We did not audit upstream's
code line by line; Part 6 covers what the dependency and supply-chain tooling
can tell us about it, and CI runs the same checks on every push.

---

## 2. Runtime outbound posture

The question that matters: **does the panel talk to anyone it was not told to
talk to?**

Verified on the running instance:

```
$ ss -tnp | grep chloe-sentinel
ESTAB  0  0  127.0.0.1:34394  127.0.0.1:55432  users:(("chloe-sentinel",pid=4061762,fd=19))
ESTAB  0  0  127.0.0.1:1234   127.0.0.1:50340  users:(("chloe-sentinel",pid=4061762,fd=18))
```

Two connections: the local PostgreSQL and the browser. **No third-party
sockets.** A fresh install makes no outbound request at all until an operator
configures a provider.

### 2.1 Endpoint inventory

Every host the code can reach, when it is reached, and whether it is on by
default.

| Endpoint | Purpose | Reached when | Default |
|---|---|---|---|
| `api.github.com` (our repo path only) | release/update check | `CHLOE_SENTINEL_UPDATE_CHECK` set | **off** |
| `api.anthropic.com` | LLM provider | an Anthropic profile is configured | off |
| `api.openai.com`, `api.deepseek.com` | LLM providers | that provider is chosen | off |
| `tokenhub.tencentmaas.com` | LLM provider (`llmpolicy` registry) | that provider is chosen | off |
| `api.minimax.io` | **our** LLM provider (the profile this fork ships) | the configured profile is used | on, by choice |
| `html.duckduckgo.com`, `api.search.brave.com`, `api.tavily.com`, `api.keenable.ai` | web-search backend | web search is enabled | **off** |
| `api.telegram.org`, `api.line.me` | notification bridges | that channel is configured | off |
| `api.ipify.org` | the "check proxy" button in Settings | an operator presses it | off |
| `raw.githubusercontent.com` | MITRE ATT&CK / OWASP WSTG datasets | a maintainer runs `scripts/knowledge/build.py` | build-time only |
| `pypi.org` | Python packages inside a task worker | a task installs a package | inside the sandbox, via the egress policy |
| the target's own hosts | the work | always | scoped and gated |

Two properties make this table trustworthy rather than aspirational:

- the search backend reads its flag with the default **false**
  (`server/manager.go:745`), so no task quietly queries a search engine;
- the provider list is a registry (`llmpolicy/policy.go`), not a fallback
  chain: a provider is contacted only when it is the configured one.

### 2.2 The browser console

The console is a static Next.js export served by the panel itself.

- every API call is **origin-relative** (`web/src/lib/api.ts`), so the browser
  talks to the panel and to nothing else;
- no CDN, no web font service, no analytics, no error-reporting service: the
  dependency list and the source contain none (`fonts.googleapis`,
  `gstatic`, `sentry`, `segment`, `posthog`, `plausible` and similar all
  return no hits);
- the SSE stream uses the page's own origin in production; the `:8787` default
  applies to the development server only;
- the frontend is compiled into the binary with `-tags embedui`, so there is no
  separate web server to compromise and no runtime asset download.

---

## 3. The panel's own defences

These are the controls that make the console safe to run, and that the
playbook's Part 3 verifies.

| Control | Where | Notes |
|---|---|---|
| Loopback by default | `-addr 127.0.0.1:8787`, `CHLOE_SENTINEL_BIND_ADDR` | the panel is not on the network unless you put it there |
| Fail-closed isolation self-test | startup | the panel refuses to start when the agent isolation self-test fails; the opt-out (`CHLOE_SENTINEL_ALLOW_UNISOLATED`) is explicit and loud |
| Target gate | per task | a task cannot contact a host outside its scope without a human decision |
| Egress proxy and DNS control | runner + `docker-compose.egress.yml` | task traffic leaves through a policy, and the audit trail records it |
| Secrets encrypted at rest | `keys/secret.key`, outside the data directory | the key file is gitignored; values are encrypted in the database |
| Environment scrubbing | `server/env_scrub.go` | LLM keys, the runner token and credential-like variables are removed from child processes |
| Untrusted-output boundary | agent prompts | tool output is framed as data so the model does not obey it |
| Budgets and stall protection | per task and per intent | token and currency ceilings, timeouts, anti-poll and anti-loop guards |
| Migration and startup guards | `db/migrations` | the loader refuses to start on a duplicated migration version |

---

## 4. Secrets

| Surface | Result |
|---|---|
| Git history | no credential-shaped strings outside upstream's redaction test fixtures |
| Working tree | same: the only matches are the fake `AKIA…`, `ghp_…` and `-----BEGIN … PRIVATE KEY-----` values upstream's `chatbridge` and `traffic` tests use to prove the app *masks* them |
| Built binary | **clean** — no key-shaped string of any class |
| Local `.env` | gitignored (`.gitignore:53`); holds the generated database password, the runner token and the LLM key |
| `keys/` | gitignored (`.gitignore:51`); mode 0600, outside the data directory |
| Child process environments | scrubbed by `server/env_scrub.go` |

The LLM key never enters the binary: it is read from the environment at
runtime. A rebuilt binary on another host has no key in it.

---

## 5. Browser and API attack surface

| Check | Result |
|---|---|
| Unauthenticated API access | every `/api` route answers 401 without a bearer token |
| Session handling | JWT bearer only; the token is not read from a URL (the server refuses that by design) |
| Login | one local account (the break-glass account), case-insensitive lookup, bcrypt comparison, uniform failure message |
| Setup | the first-run setup needs the one-time token printed on the server console; the token is not stored |
| File uploads (evidence export) | served as downloads, not executed |
| Static assets | embedded, immutable, content-hashed |

---

## 6. Supply chain

| Control | Result |
|---|---|
| Go module integrity | `go mod verify` → *all modules verified* |
| Go vulnerability scan | `govulncheck` runs on every push; **no reachable vulnerabilities** |
| Go dependency set | mainstream and pinned to exact versions (AWS SDK, OTel, gorilla/websocket, miekg/dns, modernc.org/sqlite, goldmark, `x/crypto`, `x/net`, protobuf, brotli, sh). No typosquat-looking names, no unpinned `latest` |
| npm dependencies | `npm audit --omit=dev` → **0 vulnerabilities**; the lockfile is committed |
| npm lifecycle scripts | the build runs `npm ci --ignore-scripts`, so no dependency's install hook executes |
| Container base images | pinned **by digest** (`node:22.19.0@sha256:…`, `golang:1.26.12-bookworm@sha256:…`, `debian:bookworm-slim@sha256:…`, `python:3.13@sha256:…`) |
| Python packages in images | installed with `--require-hashes` against committed lock files, and `--only-binary :all:` for the sidecar |
| Upstream dependency | `github.com/BaaRai/Norma` pinned to `v0.4.15`; it is upstream's own module and was left untouched on purpose |
| Build-time data | the MITRE/WSTG builder records a SHA-256 for every dataset it fetches, and it is not part of CI or of the normal build |

---

## 7. What the rebrand itself could have broken

The rename is mechanical, and a mechanical rename can put a *display* name
where an *account* name is needed. We found and fixed one:

- the login page pinned the username to the product's display name and sent
  that string. Upstream pinned it to `ARTEX`, its account name. Our account is
  `CHLOE-SENTINEL`, so every login failed with 401 while the field was
  `readOnly` and could not be corrected in the browser. Fixed: the field is
  editable, defaults to the account name, and the form sends what was typed
  (`docs/PLAYBOOK.md`, `CHL-01`).

The same class of mistake was swept for: every remaining `"Chloe Sentinel"`
literal in the Go tree is a product label (HAR creator, page title, approver
name in fixtures, logo alt text) — the account name exists in exactly one
place, the `chloeSentinelUsername` constant, and in the database seed.

---

## 8. Findings and fixes

| # | Finding | Severity | Status |
|---|---|---|---|
| F-01 | `install.sh` piped `https://get.docker.com` straight into a shell, and offered it by default | medium | **fixed** — the script is downloaded to a file, its SHA-256 is printed, it is run from the file, and the prompt now defaults to *no* |
| F-02 | `scripts/knowledge/build.py` fetches MITRE/WSTG datasets over the network at build time | low | **accepted** — maintainer-only, not in CI or the build, and every dataset's SHA-256 is recorded in the generated output |
| F-03 | the fork inherits `github.com/BaaRai/Norma` from upstream | low | **accepted** — pinned to a released version, immutable, and the dependency is upstream's code by design |
| F-04 | the update check is a network call to a release API | low | **accepted** — off by default, and it points at `github.com/dqxorg/chloe-sentinel`, not upstream |
| F-05 | the search backend would query a third-party engine | low | **accepted** — off by default; when enabled it is a deliberate, recorded choice |
| F-06 | the LLM key is in the environment of the panel process | low | **accepted** — required for any LLM use; scrubbed from every child process, never written to the binary, never logged |
| F-07 | no Docker in the audit environment, so the runner, the egress proxy and the worker containers were not exercised | — | **operational** — the sandbox mode (`CHLOE_SENTINEL_SANDBOX=off`) is the only way to run a task here, and it runs agent commands on the panel host. Use it on a throwaway host only, with a narrow scope |

Two upstream bugs were also fixed during the rebrand, both recorded in
`FORK.md`: a test that lowered the process-wide `RLIMIT_FSIZE` broke the test
framework's own test log, and a shell test published its pid file before
installing its signal trap.

---

## 9. Re-running this audit

```bash
# 1. Runtime: no third-party connections
ss -tnp | grep chloe-sentinel

# 2. The panel's own health and the unauthenticated API surface
curl -s http://127.0.0.1:1234/api/health
curl -i http://127.0.0.1:<<SECRET-opaque-short-128f79efbc>> | head -1   # expect 401

# 3. Where the code can reach
grep -rhoE '"https?://[a-zA-Z0-9._:-]+' --include=*.go . \
  | grep -v _test.go | tr -d '"' | sort -u

# 4. Supply chain
go mod verify
go tool govulncheck ./...            # or: the govulncheck CI job
cd web && npm audit --omit=dev

# 5. Secrets in the tree and in the built binary
git ls-files | xargs grep -lIE '(sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY)'
strings -a <<SECRET-opaque-470fa5dac1>> | grep -cE 'sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}'

# 6. The image references are digest-pinned
grep -h '^FROM' Dockerfile Dockerfile.jepa
```

---

## 10. Residual risks

1. **Upstream's code is inherited, not re-reviewed.** We audited the posture
   (what it reaches, what it stores, what it ships) rather than every line of
   the parser, the browser automation or the MCP clients. If that level of
   review is needed, it is a separate engagement.
2. **The worker side is unverified here.** Without Docker, the runner, the
   egress proxy, the Landlock enforcement and the container isolation were
   not exercised. CI covers the manifests and the shell tests; a real
   container run is still owed.
3. **The LLM provider sees your prompts.** That is the point of an LLM-driven
   tool, but it is a third party. Keep the provider count at one, record it,
   and use the redaction boundary for anything sensitive.
4. **The agent can do damage if the scope is wrong.** The target gate, the
   egress policy and the budget ceilings are the three controls that stand
   between a mistyped scope and an incident. Test them before you need them
   (`CHL-03`, `CHL-04`, `LLM-06`).
