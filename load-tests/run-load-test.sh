#!/usr/bin/env bash
# Runs a Locust load test and saves CSV + HTML results for the report.
#
#   ./run-load-test.sh normal  [URL]   ->  20 users for 3 minutes
#   ./run-load-test.sh high    [URL]   -> 150 users for 5 minutes
#   ./run-load-test.sh <name> [URL] <users> <spawn-rate> <duration>
#
# URL defaults to the frontend NodePort on Minikube.
set -euo pipefail
cd "$(dirname "$0")"

PROFILE="${1:-normal}"
HOST="${2:-http://$(minikube ip):30080}"
case "$PROFILE" in
  normal) USERS=20;  RATE=5;  TIME=3m ;;
  high)   USERS=150; RATE=10; TIME=5m ;;
  *)      USERS="${3:?users}"; RATE="${4:?spawn rate}"; TIME="${5:?duration}" ;;
esac

if [ ! -d .venv ]; then
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi

STAMP=$(date +%Y%m%d-%H%M%S)
OUT="results/${PROFILE}-${STAMP}"
mkdir -p results
echo "Load test '${PROFILE}': ${USERS} users, spawn ${RATE}/s, ${TIME} against ${HOST}"
.venv/bin/locust -f locustfile.py --headless \
  -u "$USERS" -r "$RATE" -t "$TIME" --host "$HOST" \
  --csv "$OUT" --html "${OUT}.html" --only-summary
echo "Results: ${OUT}_stats.csv and ${OUT}.html"
