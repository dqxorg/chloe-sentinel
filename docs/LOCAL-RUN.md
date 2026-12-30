# Running this fork locally

Two ways to run it:

- **the supported way** — `install.sh` / `docker compose up`, everything in
  containers, the panel reachable on <http://localhost:1234>;
- **from a build, without Compose** — the panel and the runner run as processes
  on the host and only the *workers* run as containers. This is what the
  scripts below do, and it is what a development box without Compose usually
  ends up running.

Both give the same console, the same API and the same isolation for the agent:
one worker container per task, Landlock enforced, uid 10001, no host secrets,
and every outbound connection through the task's egress proxy.

---

## 1. From a build, without Compose

### The build

```bash
./build.sh                       # the frontend export + the panel binary
go build -o dist/chloe-sentinel-runner ./cmd/chloe-sentinel-runner
docker build -f Dockerfile.worker        -t chloe-sentinel-worker:local .
docker build -f Dockerfile.egress-proxy -t chloe-sentinel-egress-proxy:local .
```

### The database

The panel needs PostgreSQL. Any instance works; the DSN goes in `.env` as
`CHLOE_SENTINEL_PG_DSN`.

### The panel

```bash
scripts/run-local.sh
```

It reads `.env`, starts the panel on `CHLOE_SENTINEL_BIND_ADDR`
(`127.0.0.1:1234` by default) and points it at the runner. The console is at
<http://localhost:1234>; the first run prints a setup token for `/setup`.

### The runner

```bash
scripts/run-runner.sh
```

It needs the images above and the same `CHLOE_SENTINEL_RUNNER_TOKEN` as the
panel. The panel then starts one worker container per task, with the egress
proxy in front of it.

The panel keeps its key files (`secret.key`, `jwt.key`) next to its own
binary, in `<<SECRET-opaque-23418b4bc9>>`. The runner is told that path so it
can refuse to bind it into a worker; `scripts/run-runner.sh` finds it by
looking for the panel binary under `dist/`.

### Keeping it up, and keeping it off /tmp

`scripts/serve-local.sh` is the one place that starts the stack:

As a service, so it also comes back after a reboot:

```bash
cp deploy/systemd/chloe-sentinel-local.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now chloe-sentinel
systemctl status chloe-sentinel
```

The unit runs the watchdog; systemd restarts the watchdog if it dies, and the
watchdog restarts PostgreSQL, the panel and the runner if *they* die. Fix the
paths in the unit if the repository lives somewhere else.

```bash
scripts/serve-local.sh restart   # postgres, panel, runner
scripts/serve-local.sh watch     # the same, plus a restart if any of them dies
scripts/serve-local.sh stop
```

It keeps **PostgreSQL, the panel and the runner** in the repository's `data/`
directory — `data/pg` for the database, `data/logs` for the logs — never in
`/tmp`. A host that clears `/tmp` on a schedule (a tmpfiles timer, a
housekeeping script) will otherwise take the database and the logs with it,
and the panel comes back against an empty schema.

The database needs one piece of hardening after `initdb`, because the panel's
isolation self-test refuses to start when an agent process can reach the
database without the server's password:

```
# data/pg/data/pg_hba.conf
host    chloe_sentinel  chloe_sentinel  127.0.0.1/32            scram-sha-256
host    chloe_sentinel  chloe_sentinel  ::1/128                 scram-sha-256
```

### The browser MCP

In `CHLOE_SENTINEL_SANDBOX=required` the panel **refuses** to start a stdio
MCP server — it must not run agent-controlled local processes — and says so:
*"configure an administrator MCP runtime profile on the runner; discovery takes
place in a task"*. A browser MCP therefore belongs to the runner:

```bash
cp scripts/mcp-profiles.example.json data/mcp-profiles.json
# in .env:
CHLOE_SENTINEL_MCP_PROFILES_FILE=$PWD/data/mcp-profiles.json
```

The profile names an image, an absolute command inside it and its memory
limit; the runner starts it as a container beside the worker, so the browser
never runs on the panel.

The image needs three things, and the last two are easy to miss:

1. The Playwright MCP server and Chromium.
2. **`chloe-sentinel-mcp-bridge` and `chloe-sentinel-exec-wrap`.** The runner
   starts every MCP container with its own bridge binary
   (`chloe-sentinel-mcp-bridge --serve <name>`), and every exec it runs goes
   through the wrapper. An image without them starts and dies at once: the
   container is "not running" (HTTP 409), or the call exits 127.
3. **The browsers outside `/home/exec`.** The runner mounts `/home/exec` as a
   tmpfs, so browsers installed there disappear at run time. They belong in
   `/opt/ms-playwright`, at the revision the MCP server's own
   `playwright-core` expects — a browser installed by a different Playwright
   version fails to launch ("expected revision X, only Y exists").

`deploy/docker/Dockerfile.mcp-browser` is the image that satisfies all three;
`data/build-mcp-browser-image.sh` builds it and keeps a tarball in
`data/images`, so the watchdog can restore it after a prune. The bridge and
the wrapper are built on the host first (`go build ./cmd/...`), because the Go
build image is not always available offline.

```bash
bash data/build-mcp-browser-image.sh   # image + tarball
cp scripts/mcp-profiles.example.json data/mcp-profiles.json   # then point it at the image
```

```json
{
  "browser": {
    "image": "chloe-sentinel-mcp-browser:local",
    "command": "/usr/local/bin/playwright-mcp",
    "args": ["--headless", "--browser", "chromium"],
    "env": { "PLAYWRIGHT_BROWSERS_PATH": "/opt/ms-playwright" },
    "memory_mib": 2048
  }
}
```

Enable the **browser** row under **System → MCP** as well: the panel needs to
know the server exists, and the runner needs the profile that starts it. The
panel's discovery of a stdio MCP in `required` sandbox mode only happens
*inside a task* ("task-scoped stdio MCP requires task context"), so an empty
tool cache before the first task is expected.

### `.env` for this mode

```
CHLOE_SENTINEL_SANDBOX=required
CHLOE_SENTINEL_RUNNER_URL=http://127.0.0.1:8789
CHLOE_SENTINEL_RUNNER_TOKEN=<the same value the runner uses>
CHLOE_SENTINEL_PG_DSN=postgres://chloe_sentinel:...@localhost:5432/chloe_sentinel?sslmode=disable
```

### Traffic capture

The worker chains its traffic through the panel's recording proxy, so a
finding can be bound to the traffic that produced it. That chain needs the
worker container to reach the panel's recording proxy:

- **with Compose**, the panel is a container on the capture network and the
  chain works as designed;
- **without Compose**, the panel is a process on the host. A container can
  usually reach the host's gateway address, so the recording proxy has to
  listen there as well as on loopback:

  ```
  scripts/run-local.sh -proxy 0.0.0.0:8788
  CHLOE_SENTINEL_CAPTURE_UPSTREAM=<the host address the worker can reach>:8788
  ```

  If the worker cannot reach the panel (a sandbox that blocks container-to-host
  traffic), leave `CHLOE_SENTINEL_CAPTURE_UPSTREAM` empty: the egress proxy
  then dials the target itself, the worker's commands work, and their traffic
  is not recorded by the panel. The panel's own traffic is still captured.

---

## 2. The model

The panel contacts nothing until an LLM profile is configured — see
[`LLM-PROVIDERS.md`](LLM-PROVIDERS.md) for the providers, the environment
profile and the local OpenCode bridge.

---

## 3. What to check after a start

```bash
curl -s http://127.0.0.1:1234/api/health                 # the panel
curl -s -H "authorization: Bearer $CHLOE_SENTINEL_RUNNER_TOKEN" \
     http://127.0.0.1:8789/v1/health                     # the runner: ok, docker, landlock
docker images | grep chloe-sentinel                        # the worker and proxy images
ss -tnp | grep chloe-sentinel                              # no third-party connections
```

A task that proves the whole loop: scope `example.com` in a company, then ask
for the status code of the homepage and let the agent run

```
curl -s -o /dev/null -w %{http_code} https://example.com
```

The task should end `done`, with the fact carrying the command and its raw
output, and `data/egress-audit/<task>/egress.jsonl` showing the connection
the proxy allowed.

---

## 4. Notes for a locked-down host

- **Docker inside the box**: the daemon may need `--storage-driver=vfs` and
  `--iptables=false` when the kernel modules are missing.
- **Container images that install packages with apt** fail on a host whose
  container network alters HTTP content (the repository signature no longer
  verifies). Copying the CA bundle into the runtime stage instead of installing
  `ca-certificates` works around it.
- **Keep the disk free**: the worker image is ~700 MB on disk and the build
  cache is several GB; a full disk stops the panel mid-migration.
