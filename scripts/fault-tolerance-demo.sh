#!/usr/bin/env bash
# Demonstrates self-healing: deletes a running pod and shows Kubernetes
# creating a replacement while the application stays available.
#   ./scripts/fault-tolerance-demo.sh [deployment]     (default: product-service)
set -euo pipefail
NS=bookstore
APP="${1:-product-service}"
URL="${URL:-http://$(minikube ip):30080}"

echo "== Pods before failure"
kubectl -n "$NS" get pods -l app="$APP" -o wide
VICTIM=$(kubectl -n "$NS" get pods -l app="$APP" -o jsonpath='{.items[0].metadata.name}')

echo; echo "== Simulating crash: force-deleting $VICTIM"
kubectl -n "$NS" delete pod "$VICTIM" --grace-period=0 --force

echo; echo "== Checking the application while Kubernetes recovers (20 requests)"
ok=0; fail=0
for i in $(seq 1 20); do
  code=$(curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$URL/" || echo 000)
  if [ "$code" = "200" ]; then ok=$((ok+1)); else fail=$((fail+1)); fi
  sleep 0.5
done
echo "Successful responses: $ok   Failed: $fail"

echo; echo "== Waiting for the deployment to be fully available again"
kubectl -n "$NS" rollout status deployment/"$APP" --timeout=120s
echo; echo "== Pods after recovery (note the new pod name and AGE)"
kubectl -n "$NS" get pods -l app="$APP" -o wide
echo; echo "== Recent events"
kubectl -n "$NS" get events --sort-by=.lastTimestamp | grep -i "$APP" | tail -8 || true
