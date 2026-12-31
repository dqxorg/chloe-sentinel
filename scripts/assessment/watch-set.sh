#!/usr/bin/env bash
# Re-measure the watched addresses and report what changed.
#
# The watch is the recurring half of an external assessment: an address that
# is blocked today is replaced tomorrow, so the state has to be re-measured
# and diffed against the last snapshot.
#
# The script writes one snapshot per run under data/watch/<set>/ and prints
# the difference. It exits 1 when something changed, so the timer can raise
# it, and 0 when nothing did.
set -uo pipefail
cd /home/netra/chloe-sentinel || exit 1

SET="${WATCH_SET:-bahan}"
ADDRESSES="${WATCH_ADDRESSES:-93.185.162.24,101.99.91.180,8.222.202.201}"
STATE="data/watch/${SET}"
LOG="data/logs/watch-${SET}.log"

mkdir -p "$STATE" data/logs
{
  echo "=== $(date -Is) watching ${ADDRESSES} ==="
  python3 scripts/assessment/watch.py --state "$STATE" --addresses "$ADDRESSES"
  echo
} >>"$LOG" 2>&1

tail -40 "$LOG"
