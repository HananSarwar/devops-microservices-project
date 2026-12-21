# Book Store - Automated, Scalable and Resilient Microservices Deployment

DevOps Lab Project (Fall 2026) - Muhammad Hanan Sarwar (FA23-BSE-069), COMSATS University Islamabad

A microservices web application deployed through a fully automated CI/CD pipeline:
**GitHub -> Jenkins -> Docker / DockerHub -> Selenium -> Kubernetes (Minikube) -> Prometheus / Grafana**.

---

## 1. Application architecture

| Component | Tech | Port | Responsibility |
|---|---|---|---|
| `frontend` | Python Flask + Jinja | 5000 (NodePort 30080) | Web UI: list books, add a book, place an order, view orders |
| `product-service` | Python Flask + SQLAlchemy | 5001 | Book catalogue and stock (`/products`, `/products/<id>/reserve`) |
| `order-service` | Python Flask + SQLAlchemy | 5002 | Places orders; **calls product-service** to reserve stock |
| `postgres` | PostgreSQL 16 | 5432 | Persistent storage (PV + PVC) for products and orders |

```mermaid
flowchart LR
    U[User / Selenium / Locust] -->|NodePort 30080| F[frontend]
    F -->|HTTP| P[product-service]
    F -->|HTTP| O[order-service]
    O -->|reserve stock| P
    P --> DB[(PostgreSQL<br/>PV / PVC)]
    O --> DB
    PR[Prometheus] -. scrape /metrics .-> F & P & O
    G[Grafana] --> PR
```

Every service exposes `/health` (probes) and `/metrics` (Prometheus):
`http_requests_total` (throughput, errors) and `http_request_duration_seconds` (response time).

## 2. Repository layout

```
├── frontend/ product-service/ order-service/   app.py, tests/, Dockerfile, requirements*.txt
├── docker-compose.yml          run everything locally / in the Selenium stage
├── Jenkinsfile                 8-stage CI/CD pipeline
├── k8s/                        Namespace, ConfigMap/Secret, PV/PVC, Deployments, Services, HPA
├── monitoring/                 kube-prometheus-stack values, ServiceMonitor, Grafana dashboard
├── selenium-tests/             functional tests (pytest + Selenium, screenshots on failure)
├── load-tests/                 Locust workload + runner script
└── scripts/                    VM setup, HPA load test, fault-tolerance & rolling-update demos
```

## 3. CI/CD pipeline (Jenkinsfile)

| # | Stage | What happens |
|---|---|---|
| 1 | Code Fetch | Webhook-triggered checkout; prints repo URL, branch, commit and `git status` |
| 2 | Code Build | Inside a `python:3.12-slim` **Docker agent**: venv + dependencies + compile check per service |
| 3 | Unit Testing | `pytest` per service, JUnit XML published in Jenkins; failure stops the pipeline |
| 4 | Docker Images | Build `<user>/bookstore-<svc>:v1.<build>` + `latest`, push to DockerHub |
| 5 | Functional Testing | Start the new images with Docker Compose, run Selenium (headless Chrome); JUnit + HTML report; screenshots of failures archived |
| 6 | Kubernetes Deployment | Render manifests with this build's image tag, `kubectl apply`, wait for rolling update, verify services |
| 7 | Monitoring | Helm install kube-prometheus-stack, apply ServiceMonitor + Grafana dashboard, verify targets are `up` |
| 8 | Cleanup | Wait `CLEANUP_DELAY_MINUTES`, then delete K8s resources (Deployments, Services, HPA, PVC/PV), Prometheus/Grafana, containers and images |

Each stage only runs if the previous one succeeded.

## 4. Server setup (once)

1. Create an Ubuntu VM (2 vCPU / 8 GB / 30 GB, e.g. EC2 `m7i-flex.large`). Open ports 22, 8080, 8000, 3000, 9090.
2. Clone this repo on the VM and run:
   ```bash
   chmod +x scripts/*.sh && ./scripts/setup-vm.sh
   ```
3. Open Jenkins at `http://<VM-IP>:8080`, install suggested plugins plus **Docker Pipeline**, **GitHub**, **Pipeline: Stage View**.
4. *Manage Jenkins -> Credentials* -> add **Username with password**, ID `dockerhub-creds` (Docker Hub username + access token).
5. *New Item* -> **Pipeline** -> tick **GitHub hook trigger for GITScm polling** -> *Pipeline script from SCM* -> Git ->
   `https://github.com/HananSarwar/devops-microservices-project.git`, branch `*/main`, script path `Jenkinsfile`.
6. GitHub repo -> *Settings -> Webhooks -> Add webhook*: `http://<VM-IP>:8080/github-webhook/`, content type `application/json`.
7. First build: *Build with Parameters* (`DOCKERHUB_USER` defaults to `hanan418`). Set `CLEANUP_DELAY_MINUTES` long enough for demos
   (or untick `RUN_CLEANUP`).

> After a VM reboot: `sudo -u jenkins -H minikube start`
>
> No cloud VM? The same setup runs on a Windows laptop with WSL2 - see [docs/LOCAL-WSL-SETUP.md](docs/LOCAL-WSL-SETUP.md).

## 5. Demonstrations (run on the VM as `sudo -iu jenkins`, inside the repo)

```bash
./scripts/expose-services.sh                 # app :8000, Grafana :3000, Prometheus :9090 from your browser

# Scalability - gradual load + HPA observation log
./scripts/hpa-load-test.sh
kubectl -n bookstore get hpa -w              # watch replicas change

# Fault tolerance - kill a pod, watch it come back, app stays available
./scripts/fault-tolerance-demo.sh product-service

# Rolling update - zero-downtime deploy of a new version
./scripts/rolling-update-demo.sh v2.0
#   (or re-run the pipeline with APP_VERSION=v2.0 - new image tag => rolling update)

# Performance evaluation with Locust
./load-tests/run-load-test.sh normal         # 20 users
./load-tests/run-load-test.sh high           # 150 users
```

**Before vs after scaling:** run `high` once with autoscaling disabled
(`kubectl -n bookstore delete hpa --all && kubectl -n bookstore scale deploy product-service frontend --replicas=1`),
then re-apply `k8s-rendered/07-hpa.yaml` and run `high` again. Compare the `*_stats.csv` files and the Grafana dashboard
*Book Store - Kubernetes & Application Monitoring*.

## 6. Run locally (no Kubernetes)

```bash
docker compose up -d --build          # http://localhost:5000
cd product-service && pip install -r requirements.txt -r requirements-dev.txt && pytest -v
cd selenium-tests && pip install -r requirements.txt && BASE_URL=http://localhost:5000 pytest
DEMO_FAILURE=1 pytest -k demo_failure  # shows screenshot capture on a failing test
```

## 7. Requirement -> implementation map

| Requirement | Where |
|---|---|
| Webhook, repo/branch/checkout info | `Jenkinsfile` stage 1, `triggers { githubPush() }` |
| Docker as build agent, stop on failure | stage 2 `agent { docker { image 'python:3.12-slim' } }` |
| pytest + published results | stage 3, `*/tests/`, `junit` step |
| Dockerfiles, tags, DockerHub, K8s uses them | `*/Dockerfile`, stage 4, `__IMAGE_TAG__` replaced in stage 6 |
| Selenium, reports, failure screenshots | `selenium-tests/`, stage 5 |
| Separate Deployments + Services | `k8s/04-06` |
| PV / PVC for the database | `k8s/02-postgres-storage.yaml`, `k8s/03-postgres.yaml` |
| HPA + CPU requests/limits | `k8s/07-hpa.yaml`, `resources:` in each Deployment |
| Load generation for HPA | `scripts/hpa-load-test.sh`, `load-tests/` |
| Fault tolerance | probes + replicas, `scripts/fault-tolerance-demo.sh` |
| Rolling updates | `strategy: RollingUpdate (maxUnavailable: 0)`, `scripts/rolling-update-demo.sh` |
| Prometheus + Grafana, dashboards | `monitoring/`, stage 7 |
| Cleanup with delay | stage 8 |

## 8. Credentials used (lab only)

Grafana `admin / admin123`; PostgreSQL `bookstore / bookstore123` (`k8s/01-config.yaml`). Change them for anything beyond the lab.
