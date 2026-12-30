#!/usr/bin/env bash
# Watchdog for the local Chloe Sentinel stack: PostgreSQL, the panel and the
# runner.
#
#   scripts/serve-local.sh restart   # postgres, panel, runner (once)
#   scripts/serve-local.sh watch     # the same, and keep them alive
#   scripts/serve-local.sh stop      # stop everything
#
# Liveness is judged by the *process*, not by a health probe: while a task is
# running, the panel and the runner are busy, and a probe that times out during
# a long exec would otherwise restart the runner and kill the task's worker
# mid-flight. A process that is alive but wedged is restarted only after it has
# failed several probes in a row.
#
# Everything it touches lives in the repository (data/pg, data/logs, data/images),
# never in /tmp, so a /tmp cleanup cannot take the stack with it.
set -uo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1

PGROOT="$PWD/data/pg"
LOGDIR="$PWD/data/logs"
PGBIN=/usr/lib/postgresql/16/bin
PORT=55432
LOCAL_HOST="127.0.0.1"
PANEL_PORT=1234
RUNNER_PORT=8789
PANEL_PATTERN='chloe-sentinel-linux-amd6[4]'
RUNNER_PATTERN='dist/chloe-sentinel-runner'
mkdir -p "$LOGDIR"

# ---------------------------------------------------------------- PostgreSQL
pg_up() {
  PGPASSWORD="$(sed -n 's/^CHLOE_SENTINEL_PG_DSN=.*chloe_sentinel:\([^@]*\)@.*/\1/p' .env | head -1)" \
    psql -h "$LOCAL_HOST" -p "$PORT" -U chloe_sentinel -d chloe_sentinel -tAc "select 1" >/dev/null 2>&1
}

start_pg() {
  chown -R postgres:postgres "$PGROOT" 2>/dev/null || true
  su postgres -c "$PGBIN/pg_ctl -D '$PGROOT/data' -o '-p $PORT -k $PGROOT' -l '$PGROOT/server.log' start" >>"$LOGDIR/watchdog.log" 2>&1
  echo "$(date -Is) started postgres" >> "$LOGDIR/watchdog.log"
}

# ---------------------------------------------------------------- the panel
panel_proc() { pgrep -f "$PANEL_PATTERN" >/dev/null 2>&1; }
panel_up() { curl -fsS -m 10 "http://$LOCAL_HOST:$PANEL_PORT/api/health" >/dev/null 2>&1; }

start_panel() {
  for pid in $(pgrep -f "$PANEL_PATTERN" 2>/dev/null); do kill "$pid" 2>/dev/null; done
  sleep 1
  nohup ./scripts/run-local.sh -proxy 0.0.0.0:8788 >>"$LOGDIR/panel.log" 2>&1 &
  echo "$(date -Is) started the panel (pid $!)" >> "$LOGDIR/watchdog.log"
}

# ---------------------------------------------------------------- the runner
runner_proc() { pgrep -f "$RUNNER_PATTERN" >/dev/null 2>&1; }
runner_up() {
  local token
  token=$(sed -n 's/^CHLOE_SENTINEL_RUNNER_TOKEN=//p' .env | head -1)
  curl -fsS -m 15 -H "authorization: Bearer $token" "http://$LOCAL_HOST:$RUNNER_PORT/v1/health" >/dev/null 2>&1
}

start_runner() {
  for pid in $(pgrep -f "$RUNNER_PATTERN" 2>/dev/null); do kill "$pid" 2>/dev/null; done
  sleep 1
  nohup ./scripts/run-runner.sh >>"$LOGDIR/runner.log" 2>&1 &
  echo "$(date -Is) started the runner (pid $!)" >> "$LOGDIR/watchdog.log"
}

# ---------------------------------------------------------------- the images
# A host somewhere else runs a periodic cleanup that can delete the Docker
# images this stack depends on (a `docker image prune -a` removes anything not
# used by a running container). The images are therefore kept as tarballs under
# data/images, and a missing one is restored from there.
IMAGES="chloe-sentinel-worker:local chloe-sentinel-egress-proxy:local chloe-sentinel-mcp-browser:local"

restore_images() {
  local img tar
  for img in $IMAGES; do
    docker image inspect "$img" >/dev/null 2>&1 && continue
    tar="data/images/$(echo "$img" | tr ':/' '__').tar"
    if [ -f "$tar" ]; then
      if docker load -i "$tar" >>"$LOGDIR/watchdog.log" 2>&1; then
        echo "$(date -Is) restored $img from its tarball" >> "$LOGDIR/watchdog.log"
      else
        echo "$(date -Is) could not restore $img from $tar" >> "$LOGDIR/watchdog.log"
      fi
    else
      echo "$(date -Is) MISSING $img and no tarball to restore it from" >> "$LOGDIR/watchdog.log"
    fi
  done
}

stop_all() {
  for pat in "$PANEL_PATTERN" "$RUNNER_PATTERN"; do
    for pid in $(pgrep -f "$pat" 2>/dev/null); do kill "$pid" 2>/dev/null; done
  done
  su postgres -c "$PGBIN/pg_ctl -D '$PGROOT/data' stop" >/dev/null 2>&1
  echo "$(date -Is) stopped" >> "$LOGDIR/watchdog.log"
}

case "${1:-restart}" in
  stop) stop_all ;;
  watch)
    echo "$(date -Is) watchdog started" >> "$LOGDIR/watchdog.log"
    pg_fail=0
    panel_fail=0
    runner_fail=0
    while true; do
      restore_images
      # PostgreSQL: it is not busy in the way the panel is, but a probe can
      # still time out under load, so it is restarted only after several
      # failures in a row.
      if pg_up; then
        pg_fail=0
      else
        pg_fail=$((pg_fail + 1))
        [ "$pg_fail" -ge 3 ] && { pg_fail=0; start_pg; }
      fi
      # The panel and the runner: alive is enough; a probe that fails while
      # they are busy must not restart them.
      if panel_proc; then
        if panel_up; then panel_fail=0; else panel_fail=$((panel_fail + 1)); fi
        [ "$panel_fail" -ge 6 ] && { panel_fail=0; start_panel; }
      else
        panel_fail=0
        start_panel
      fi
      if runner_proc; then
        if runner_up; then runner_fail=0; else runner_fail=$((runner_fail + 1)); fi
        [ "$runner_fail" -ge 6 ] && { runner_fail=0; start_runner; }
      else
        runner_fail=0
        start_runner
      fi
      sleep 20
    done
    ;;
  *)
    stop_all
    sleep 2
    restore_images
    start_pg
    sleep 3
    start_panel
    start_runner
    sleep 12
    ;;
esac
