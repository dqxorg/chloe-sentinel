#!/usr/bin/env bash
# Watchdog for the local Chloe Sentinel stack: PostgreSQL, the panel and the
# runner. Each one is restarted if it is not answering.
#
#   scripts/serve-local.sh watch      # run the watchdog in the foreground
#   scripts/serve-local.sh restart    # restart everything once
#   scripts/serve-local.sh stop       # stop everything
#
# Everything it touches lives in the repository (data/pg, data/logs), never in
# /tmp, so a /tmp cleanup cannot take the stack with it.
set -uo pipefail
cd "$(cd "$(dirname "$0")/.." && pwd)" || exit 1

PGROOT="$PWD/data/pg"
LOCAL_HOST="127.0.0.1"
PANEL_PORT=1234
RUNNER_PORT=8789
LOGDIR="$PWD/data/logs"
PGBIN=/usr/lib/postgresql/16/bin
PORT=55432
mkdir -p "$LOGDIR"

pg_up() {
  PGPASSWORD="$(sed -n 's/^CHLOE_SENTINEL_PG_DSN=.*chloe_sentinel:\([^@]*\)@.*/\1/p' .env | head -1)" \
    psql -h 127.0.0.1 -p "$PORT" -U chloe_sentinel -d chloe_sentinel -tAc "select 1" >/dev/null 2>&1
}

start_pg() {
  chown -R postgres:postgres "$PGROOT" 2>/dev/null || true
  su postgres -c "$PGBIN/pg_ctl -D '$PGROOT/data' -o '-p $PORT -k $PGROOT' -l '$PGROOT/server.log' start" >>"$LOGDIR/watchdog.log" 2>&1
  echo "$(date -Is) started postgres" >> "$LOGDIR/watchdog.log"
}

panel_up() { curl -fsS -m 5 "http://$LOCAL_HOST:$PANEL_PORT/api/health" >/dev/null 2>&1; }
runner_up() {
  local token
  token=$(sed -n 's/^CHLOE_SENTINEL_RUNNER_TOKEN=//p' .env | head -1)
  curl -fsS -m 8 -H "authorization: Bearer $token" "http://$LOCAL_HOST:$RUNNER_PORT/v1/health" >/dev/null 2>&1
}

start_panel() {
  nohup ./scripts/run-local.sh -proxy 0.0.0.0:8788 >>"$LOGDIR/panel.log" 2>&1 &
  echo "$(date -Is) started the panel (pid $!)" >> "$LOGDIR/watchdog.log"
}

start_runner() {
  nohup ./scripts/run-runner.sh >>"$LOGDIR/runner.log" 2>&1 &
  echo "$(date -Is) started the runner (pid $!)" >> "$LOGDIR/watchdog.log"
}

stop_all() {
  for pat in 'chloe-sentinel-linux-amd6[4]' 'dist/chloe-sentinel-runner'; do
    for pid in $(pgrep -f "$pat" 2>/dev/null); do kill "$pid" 2>/dev/null; done
  done
  su postgres -c "$PGBIN/pg_ctl -D '$PGROOT/data' stop" >/dev/null 2>&1
  echo "$(date -Is) stopped" >> "$LOGDIR/watchdog.log"
}

case "${1:-restart}" in
  stop) stop_all ;;
  watch)
    echo "$(date -Is) watchdog started" >> "$LOGDIR/watchdog.log"
    while true; do
      pg_up    || start_pg
      panel_up || start_panel
      runner_up || start_runner
      sleep 20
    done
    ;;
  *)
    stop_all
    sleep 2
    start_pg; sleep 3
    start_panel
    start_runner
    sleep 12
    ;;
esac
