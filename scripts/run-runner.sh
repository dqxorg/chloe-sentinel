#!/usr/bin/env bash
# Run the sandbox runner locally, against the host's Docker daemon.
#
# The panel and the runner both run on this host, so the task workspace and the
# audit directory are the same paths for both and the runner's binds land in
# the worker where the panel expects them.
#
# Before this, the images the runner creates containers from must exist:
#
#   docker build -f Dockerfile.worker        -t chloe-sentinel-worker:local .
#   docker build -f Dockerfile.egress-proxy -t chloe-sentinel-egress-proxy:local .
#
# Environment (all optional):
#   CHLOE_SENTINEL_RUNNER_ADDR        listen address for the runner API; default 127.0.0.1:8789
#   DOCKER_SOCK                       docker socket; default /var/run/docker.sock
#   CHLOE_SENTINEL_WORKSPACE_ROOT     task workspaces; default <repo>/data/tasks
#   CHLOE_SENTINEL_AUDIT_ROOT         egress audit trail; default <repo>/data/egress-audit
#   CHLOE_SENTINEL_HOST_KEYS_ROOT     the panel's key dir, so extra binds can be refused
#   CHLOE_SENTINEL_WORKER_IMAGE       worker image; default chloe-sentinel-worker:local
#   CHLOE_SENTINEL_EGRESS_PROXY_IMAGE egress proxy image; default chloe-sentinel-egress-proxy:local
#   CHLOE_SENTINEL_CAPTURE_UPSTREAM   the recording proxy the worker chains to. Set it
#                                     only when a worker container can actually reach the
#                                     panel's recording proxy (Docker Compose does this
#                                     over the capture network). Left empty, the egress
#                                     proxy dials the target itself and the worker's
#                                     traffic is not recorded by the panel.
set -euo pipefail

cd "$(cd "$(dirname "$0")/.." && pwd)"

if [ -f ./.env ]; then
  set -a
  . ./.env
  set +a
fi

export CHLOE_SENTINEL_RUNNER_ADDR="${CHLOE_SENTINEL_RUNNER_ADDR:-127.0.0.1:8789}"
export DOCKER_SOCK="${DOCKER_SOCK:-/var/run/docker.sock}"
export CHLOE_SENTINEL_WORKSPACE_ROOT="${CHLOE_SENTINEL_WORKSPACE_ROOT:-$PWD/data/tasks}"
export CHLOE_SENTINEL_AUDIT_ROOT="${CHLOE_SENTINEL_AUDIT_ROOT:-$PWD/data/egress-audit}"
export CHLOE_SENTINEL_WORKER_IMAGE="${CHLOE_SENTINEL_WORKER_IMAGE:-chloe-sentinel-worker:local}"
export CHLOE_SENTINEL_EGRESS_PROXY_IMAGE="${CHLOE_SENTINEL_EGRESS_PROXY_IMAGE:-chloe-sentinel-egress-proxy:local}"
export CHLOE_SENTINEL_CAPTURE_UPSTREAM="${CHLOE_SENTINEL_CAPTURE_UPSTREAM:-}"

# The panel keeps its keys next to its own binary, not in the repo root, so the
# runner looks there to know which paths it must refuse to bind into a worker.
if [ -z "${CHLOE_SENTINEL_HOST_KEYS_ROOT:-}" ]; then
  panel_bin="$(find dist -maxdepth 3 -type f -perm -u+x -name 'chloe-sentinel' 2>/dev/null | sort | head -1)"
  if [ -n "$panel_bin" ]; then
    keys_dir="$(cd "$(dirname "$panel_bin")" && pwd)/keys"
    export CHLOE_SENTINEL_HOST_KEYS_ROOT="$keys_dir"
  else
    export CHLOE_SENTINEL_HOST_KEYS_ROOT="$PWD/keys"
  fi
fi

mkdir -p "$CHLOE_SENTINEL_WORKSPACE_ROOT" "$CHLOE_SENTINEL_AUDIT_ROOT"

exec ./dist/chloe-sentinel-runner "$@"
