#!/usr/bin/env bash
# Run Chloe Sentinel from a build, against a PostgreSQL you already have.
#
# build.sh writes the binary under dist/ (one directory per target) with the
# Next.js export embedded (-tags embedui), so this starts the panel and its
# web console in one process.
#
# Environment (all optional):
#   CHLOE_SENTINEL_PG_DSN     database to use; the .env value wins, then this default
#   CHLOE_SENTINEL_BIND_ADDR  listen address for the console; default 127.0.0.1:1234
#   CHLOE_SENTINEL_DATA_DIR   runtime data directory; default ./data
#   CHLOE_SENTINEL_BIN        the binary to run; default the one build.sh produced
#
# Unlike install.sh, this assumes Docker is not involved: agent commands then
# run in the degraded mode the sandbox setting allows, so use it on a host you
# are willing to lose. See docs/PLAYBOOK.md section 0.4.
set -euo pipefail

cd "$(cd "$(dirname "$0")/.." && pwd)"

if [ -z "${CHLOE_SENTINEL_BIN:-}" ]; then
  BIN="$(find dist -maxdepth 2 -type f -perm -u+x -name 'chloe-sentinel*' 2>/dev/null | sort | head -1)"
  if [ -z "$BIN" ]; then
    echo "no binary under dist/; run ./build.sh first" >&2
    exit 1
  fi
else
  BIN="$CHLOE_SENTINEL_BIN"
fi

if [ -f ./.env ]; then
  set -a
  . ./.env
  set +a
fi

export CHLOE_SENTINEL_PG_DSN="${CHLOE_SENTINEL_PG_DSN:-postgres://chloe_sentinel@localhost:<<SECRET-opaque-short-f45c9a1e53>>?sslmode=disable}"

exec "$BIN" \
  -addr "${CHLOE_SENTINEL_BIND_ADDR:-127.0.0.1:1234}" \
  -data "${CHLOE_SENTINEL_DATA_DIR:-./data}" \
  "$@"
