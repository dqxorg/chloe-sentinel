# Chloe Sentinel — DQX fork

This repository is **our fork** of the upstream project
[`BaaRai/ARTEX`](https://github.com/BaaRai/ARTEX) (a self-hosted, LLM-driven autonomous
penetration testing platform). We run it internally at DQX, rebranded as **Chloe Sentinel**,
and maintain the changes that matter to us here.

| | |
|---|---|
| Upstream | <https://github.com/BaaRai/ARTEX> (product name: ARTEX) |
| Our fork | <https://github.com/dqxorg/chloe-sentinel> (product name: Chloe Sentinel) |
| License | AGPL-3.0 — see [`LICENSE`](LICENSE), unchanged from upstream |
| Upstream module path | `github.<<SECRET-opaque-short-8289783846>>` (upstream repo path and module path differ upstream; ours now match our repo) |
| Our module path | `github.com/dqxorg/chloe-sentinel` |

## What we changed

1. **Full rebrand** — the product is ours, not upstream's:
   - Display name `ARTEX` → `Chloe Sentinel`; slug `artex` → `chloe-sentinel`.
   - Go module path `github.<<SECRET-opaque-short-8289783846>>` → `github.com/dqxorg/chloe-sentinel`
     (`go.mod` + every intra-module import; `gofmt`-clean, import blocks re-sorted).
   - Environment prefix `ARTEX_*` → `CHLOE_SENTINEL_*` (`.env.example`, compose files, Helm
     chart, systemd unit, CI, Go config, docs).
   - Binaries and containers: `artex` → `chloe-sentinel`, `artex-runner` → `chloe-sentinel-runner`,
     `artex-worker` → `chloe-sentinel-worker`, `artex-egress-proxy` → `chloe-sentinel-egress-proxy`,
     `artex-exec-wrap` → `chloe-sentinel-exec-wrap`; `cmd/` directories renamed to match.
   - Image namespace `ghcr.io/baarai/*` → `ghcr.io/dqxorg/chloe-sentinel*`.
   - Helm chart `deploy/helm/artex` → `deploy/helm/chloe-sentinel` (chart name, helper templates
     `chloe-sentinel.labels` / `.selector` / `.fullname`, label prefixes).
   - PostgreSQL identity `artex` → `chloe_sentinel` (role, database, DSN user and path).
   - The break-glass account is `CHLOE-SENTINEL` (upstream's was the uppercase `ARTEX`), in the
     code, the `0029_users.sql` seed and the tests.
   - The console's login form sends that account name, and the username field is editable
     instead of pinned. Upstream pinned the field to `ARTEX`, which was its account name; the
     rename had left the display name there, so every login failed with 401.
   - The data-envelope marker stem is `CHLOE_DATA` (upstream's `ARTEX_DATA`): same width, so the
     per-part caps still cut the same text. Its neutralised form is
     `chloe-data-marker-removed`.
   - Internal wire contracts renamed: `_artexExchangeId` → `_chloeSentinelExchangeId` (HAR),
     `__artex_enc` → `__chloe_sentinel_enc` (sealed envelope), `__artex-exec-drop` →
     `__chloe-sentinel-exec-drop`, `__artex-isolation-probe` → `__chloe-sentinel-isolation-probe`.
   - Bot handles `@artex-bot` → `@chloe-sentinel-bot`, Telegram `Artex_Bot` → `Chloe_Sentinel_Bot`.
   - Repository URLs, release badges, release-check API and the UI release link now point at
     `github.com/dqxorg/chloe-sentinel`.
2. **Two upstream bugs fixed.**
   - `jepa/sink_linux_test.go` forces a partial archive write by lowering the process-wide
     `RLIMIT_FSIZE`. The testing framework writes a test log next to the build output whenever
     the test cache is on — which is the case in CI, where `go test` runs without `-count=1` —
     and that log is a regular file under the same limit. Its flush failed with `file too
     large`, the framework exited 2, and the `jepa` package was reported as failed although
     every test had passed. The scenario now runs in a child process, which has no test log
     of its own, so the lowered limit cannot outlive it.
   - `scripts/test-start-sh.sh` published the fake supervisor's pid file before installing its
     `SIGTERM` trap. The test sends `SIGTERM` as soon as it sees that file, so a signal landing
     in the gap killed the fake without its event and the test failed at random on a loaded
     runner. The trap now goes up before the pid file is published.
3. **Fork policy** (this file) and the banner at the top of `README.md`.
4. **Two documents added for this fork.** [`docs/PLAYBOOK.md`](docs/PLAYBOOK.md) is the operator
   playbook: every attack scenario with the goal to paste, the evidence it must produce and the
   defence that closes it, plus incident-response runbooks.
   [`docs/SECURITY-AUDIT.md`](docs/SECURITY-AUDIT.md) records what this fork connects to, the
   supply-chain posture of the code it was built from, the findings and how they were handled.
   `scripts/seed-playbook-templates.py` loads the playbook's scenarios into the console as task
   templates, so an operator picks a scenario instead of copying it out of a document.
5. **One script added for this fork.** `scripts/opencode-llm-bridge.py` adapts a local
   OpenCode server's session API to the Anthropic Messages API the console speaks, so a model
   profile can run its turns inside OpenCode — with OpenCode's provider, key and cost
   accounting. [`docs/LLM-PROVIDERS.md`](docs/LLM-PROVIDERS.md) explains the wiring, the
   allowlist the panel needs for a private model address, and the limits of the emulated tool
   calling.
6. **Local deployment without Compose.** `scripts/run-runner.sh` runs the sandbox runner
   against the host's Docker daemon, so the panel and the runner are host processes and only
   the workers are containers. [`docs/LOCAL-RUN.md`](docs/LOCAL-RUN.md) covers the build, the
   images, the `.env` this mode needs, the traffic-capture chain and what to check after a
   start.
7. **An operator manual.** [`docs/USER-MANUAL.md`](docs/USER-MANUAL.md) is the step-by-step
   book: start the panel, set the admin password, connect the model, write the scope, run a
   task, read and retest the finding, and the settings that matter — with the errors an
   operator actually hits and what each one means. The rebrand had also left the repository
   directory in shell commands as `Chloe Sentinel` (upstream's was `artex`); those are now
   `chloe-sentinel`.
8. **A stack that stays up, and a browser the tasks can use.**
   - `scripts/serve-local.sh` is the watchdog for the local stack (PostgreSQL, panel, runner).
     It judges liveness by the **process**, not by a health probe: while a task runs, the
     panel and the runner are busy and a probe that times out would restart them and kill the
     task's worker mid-flight. It also restores a missing image from its tarball in
     `data/images`, and it keeps every piece of state inside the repository — a `/tmp`
     cleanup once took the database with it.
   - `deploy/systemd/chloe-sentinel-local.service` puts that stack under systemd, so it comes
     back after a reboot.
   - `deploy/docker/Dockerfile.mcp-browser` is the image for the browser MCP: the Playwright
     MCP server, Chromium at the revision the server's own `playwright-core` expects, and the
     `chloe-sentinel-mcp-bridge` / `chloe-sentinel-exec-wrap` binaries the runner needs to
     start and to call it. `skills/browser/SKILL.md` teaches the agents to use it (the
     `mcps:` frontmatter is what unlocks the server for a task).

`CHANGELOG.md` is intentionally left as upstream wrote it: it is the historical release record
of the upstream project and is not rewritten to point at this fork. The translated READMEs,
INSTALL guides and SECURITY policies are upstream's translations, mechanically renamed — they
can lag behind the English originals.

## Licence obligations (AGPL-3.0)

- The upstream `LICENSE` and all upstream copyright notices stay in place. Do not strip them.
- AGPL §13: if you let other users interact with a modified Chloe Sentinel over a network, you
  must offer them the corresponding source of your modified version. Our fork's GitHub repo is
  that source offer for our hosted deployments.
- AGPL §5/§6: keep the same licence, and mark your own modifications. The commit history of
  this fork is the modification record — do not squash away upstream history without saying so
  in the commit message.

## Remotes and branches

| Remote | URL | Push |
|---|---|---|
| `origin` | `https://github.com/dqxorg/chloe-sentinel.git` | yes — this is ours |
| `upstream` | `https://github.com/BaaRai/ARTEX` | disabled (`git remote set-url --push upstream DISABLED`) |

- `main` tracks `origin/main` and is our line of truth.
- Our work goes on feature branches off `main`, named `feature/<topic>` or `fix/<topic>`.
- Upstream branches are mirrored locally as `upstream/<branch>`; do not push to them.

## Syncing from upstream

Upstream is very active (≈100 commits/day at the time of writing) and the rebrand makes every
Go file differ from upstream, so we do **not** merge upstream wholesale. Pick what we need:

```bash
git fetch upstream

# 1. Look at what changed upstream
git log --oneline upstream/main..HEAD            # ours only
git log --oneline HEAD..upstream/main            # upstream only
git log --oneline upstream/main -20               # latest upstream work

# 2a. Take a single upstream commit (preferred)
git cherry-pick -x <sha>

# 2b. Take a range
git cherry-pick -x <sha>..<sha>
```

Conflicts after a cherry-pick are almost always the rename: take upstream's content and
re-apply our naming.

```bash
# ours wins on names, upstream wins on behaviour
git checkout --theirs <file>      # upstream content
grep -rn 'Autumn-27\|artex' <file> # re-apply our naming by hand
```

`rerere` is enabled in this clone, so a repeated conflict is resolved once and reused.

## Known divergences from upstream

- Product identity: everything listed in "What we changed" above.
- `web/public/logo.*` is our own artwork, not upstream's.
- The upstream Discord and X accounts are not ours — we do not link to them.
- The web UI "releases" link points at this fork's releases, which are empty until we publish
  one. Switch it back to upstream releases if we prefer the upstream release feed.
- Upstream `INSTALL.md` / `README.md` quick-start commands now clone this fork and build the
  `chloe-sentinel` binary.

## Local environment

`scripts/` and `install.sh` assume the renamed binaries and env vars. `.env` is git-ignored;
copy `.env.example` and set `POSTGRES_PASSWORD` and `CHLOE_SENTINEL_RUNNER_TOKEN`.
