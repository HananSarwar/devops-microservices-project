#!/usr/bin/env bash
# Demonstrates Horizontal Pod Autoscaling.
# Starts a load-generator pod inside the cluster that GRADUALLY increases the
# number of parallel request loops against product-service (1 -> 3 -> 7 -> 15 -> 31),
# while recording HPA and pod counts every 15 s to results/hpa-observation-*.log
#
#   ./scripts/hpa-load-test.sh            (about 6 minutes of load, then scale-down watch)
set -euo pipefail
NS=bookstore
STEP_SECONDS="${STEP_SECONDS:-60}"
LOG_DIR="$(dirname "$0")/../load-tests/results"
mkdir -p "$LOG_DIR"
LOG="$LOG_DIR/hpa-observation-$(date +%Y%m%d-%H%M%S).log"

kubectl -n "$NS" delete pod load-generator --ignore-not-found --wait=true >/dev/null

echo "Starting load generator (step every ${STEP_SECONDS}s)..."
kubectl -n "$NS" run load-generator --image=busybox:1.36 --restart=Never -- /bin/sh -c "
  for level in 1 2 4 8 16; do
    echo \"\$(date +%T) adding \$level request loops\"
    i=0
    while [ \$i -lt \$level ]; do
      (while true; do wget -q -O /dev/null http://product-service:5001/products; done) &
      i=\$((i+1))
    done
    sleep ${STEP_SECONDS}
  done
  sleep ${STEP_SECONDS}
  echo done"

echo "Recording HPA status to $LOG  (Ctrl+C to stop early)"
END=$(( $(date +%s) + STEP_SECONDS * 6 + 30 ))
while [ "$(date +%s)" -lt "$END" ]; do
  {
    echo "===== $(date '+%F %T') ====="
    kubectl -n "$NS" get hpa
    kubectl -n "$NS" top pods -l app=product-service 2>/dev/null || true
    echo "product-service pods: $(kubectl -n "$NS" get pods -l app=product-service --no-headers | grep -c Running)"
  } | tee -a "$LOG"
  sleep 15
done

echo "Stopping load generator..."
kubectl -n "$NS" delete pod load-generator --ignore-not-found
echo "Load stopped. Watch scale-down with:  kubectl -n $NS get hpa -w"
echo "Observation log: $LOG"
