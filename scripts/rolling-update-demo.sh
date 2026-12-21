#!/usr/bin/env bash
# Demonstrates a zero-downtime rolling update of the frontend.
# While the update runs, a background loop requests the app every 0.3 s and
# records the HTTP code and the version shown in the page footer.
#
#   ./scripts/rolling-update-demo.sh v2.0                 -> changes APP_VERSION only
#   ./scripts/rolling-update-demo.sh v2.0 <image:tag>     -> also rolls out a new image
set -euo pipefail
NS=bookstore
NEW_VERSION="${1:-v2.0}"
NEW_IMAGE="${2:-}"
URL="${URL:-http://$(minikube ip):30080}"
LOG="$(dirname "$0")/../load-tests/results/rolling-update-$(date +%Y%m%d-%H%M%S).log"
mkdir -p "$(dirname "$LOG")"

echo "Current version: $(curl -s "$URL/" | grep -o 'id="app-version">[^<]*' | cut -d'>' -f2)"

( while true; do
    body=$(curl -s --max-time 2 -w '\n%{http_code}' "$URL/" || printf '\n000')
    code=$(echo "$body" | tail -1)
    ver=$(echo "$body" | grep -o 'id="app-version">[^<]*' | cut -d'>' -f2)
    echo "$(date +%T) HTTP $code version=${ver:-?}"
    sleep 0.3
  done ) > "$LOG" &
PROBE=$!
trap 'kill $PROBE 2>/dev/null || true' EXIT

echo "Rolling out $NEW_VERSION ..."
if [ -n "$NEW_IMAGE" ]; then
  kubectl -n "$NS" set image deployment/frontend frontend="$NEW_IMAGE"
fi
kubectl -n "$NS" set env deployment/frontend APP_VERSION="$NEW_VERSION"
kubectl -n "$NS" rollout status deployment/frontend --timeout=180s
sleep 3
kill $PROBE 2>/dev/null || true

total=$(wc -l < "$LOG"); errors=$(grep -vc 'HTTP 200' "$LOG" || true)
echo
echo "Requests during rollout: $total   non-200 responses: $errors"
echo "Versions seen:"; grep -o 'version=.*' "$LOG" | sort | uniq -c
echo
kubectl -n "$NS" rollout history deployment/frontend
echo "Full log: $LOG"
echo "Roll back with:  kubectl -n $NS rollout undo deployment/frontend"
