#!/usr/bin/env bash
# Minikube (docker driver) NodePorts are only reachable from inside the VM.
# This forwards them on 0.0.0.0 so you can open them from your own browser
# at http://<VM-PUBLIC-IP>:<port>  (open these ports in the security group / NSG).
#
#   frontend   -> 8000      grafana -> 3000      prometheus -> 9090
set -uo pipefail
pkill -f "kubectl.*port-forward" 2>/dev/null || true
nohup kubectl -n bookstore  port-forward --address 0.0.0.0 svc/frontend 8000:5000 >/tmp/pf-frontend.log 2>&1 &
nohup kubectl -n monitoring port-forward --address 0.0.0.0 svc/monitoring-grafana 3000:80 >/tmp/pf-grafana.log 2>&1 &
nohup kubectl -n monitoring port-forward --address 0.0.0.0 svc/monitoring-kube-prometheus-prometheus 9090:9090 >/tmp/pf-prometheus.log 2>&1 &
sleep 2
IP=$(curl -s --max-time 2 http://checkip.amazonaws.com || echo "<VM-PUBLIC-IP>")
echo "Frontend   : http://$IP:8000"
echo "Grafana    : http://$IP:3000   (admin / admin123)"
echo "Prometheus : http://$IP:9090"
