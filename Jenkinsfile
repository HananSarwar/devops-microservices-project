// =============================================================================
//  Book Store - CI/CD pipeline
//  GitHub -> Build -> Unit tests -> Docker images (DockerHub) -> Selenium tests
//         -> Kubernetes (Minikube) -> Prometheus/Grafana -> Cleanup
//
//  Jenkins requirements
//    Plugins     : Git, GitHub, Pipeline, Docker Pipeline, JUnit, Pipeline: Stage View
//    Credentials : "dockerhub-creds" (Username + Password / access token for Docker Hub)
//    Agent tools : docker (+ compose plugin), kubectl, minikube, helm, python3-venv,
//                  google-chrome  (see scripts/setup-vm.sh)
// =============================================================================
pipeline {
    agent any

    parameters {
        string(name: 'DOCKERHUB_USER', defaultValue: 'hanan418',
               description: 'Docker Hub username that the images are pushed to')
        string(name: 'APP_VERSION', defaultValue: 'v1.0',
               description: 'Version label shown in the app footer (change it to demo a rolling update)')
        string(name: 'CLEANUP_DELAY_MINUTES', defaultValue: '30',
               description: 'Minutes to wait before cleanup - time for verification, demos and screenshots')
        booleanParam(name: 'RUN_CLEANUP', defaultValue: true,
                     description: 'Untick to leave the application and monitoring running')
    }

    triggers {
        githubPush()          // GitHub webhook -> http://<server>:8080/github-webhook/
    }

    options {
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '10'))
        timeout(time: 3, unit: 'HOURS')
    }

    environment {
        DOCKERHUB_USER       = "${params.DOCKERHUB_USER}"
        APP_VERSION          = "${params.APP_VERSION}"
        IMAGE_TAG            = "v1.${BUILD_NUMBER}"
        IMAGE_PREFIX         = "${params.DOCKERHUB_USER}"      // used by docker-compose.yml
        SERVICES             = 'product-service order-service frontend'
        K8S_NAMESPACE        = 'bookstore'
        COMPOSE_PROJECT_NAME = 'bookstore-ft'
        FRONTEND_PORT        = '5050'                           // functional-test port on the host
    }

    stages {

        // ---------------------------------------------------------------------
        stage('1. Code Fetch') {
            steps {
                script {
                    def scmVars = checkout scm
                    env.GIT_COMMIT_SHORT = scmVars.GIT_COMMIT.take(7)
                    echo "Repository : ${scmVars.GIT_URL}"
                    echo "Branch     : ${scmVars.GIT_BRANCH}"
                    echo "Commit     : ${scmVars.GIT_COMMIT}"
                    echo "Image tag  : ${env.IMAGE_TAG}"
                    if (params.DOCKERHUB_USER == 'CHANGE_ME') {
                        error('Set the DOCKERHUB_USER parameter (Build with Parameters) or its default in the Jenkinsfile')
                    }
                }
                sh '''
                    echo "------------ Repository information ------------"
                    git remote -v
                    git log -1 --date=iso --pretty=format:"Last commit : %h by %an on %ad%nMessage     : %s"
                    echo
                    echo "------------ Checkout status ------------"
                    git status
                    echo "------------ Workspace ------------"
                    ls -la
                '''
            }
        }

        // ---------------------------------------------------------------------
        stage('2. Code Build') {
            agent {
                docker {
                    image 'python:3.12-slim'      // Docker is the build agent
                    reuseNode true
                }
            }
            environment {
                HOME = "${WORKSPACE}"
                PIP_DISABLE_PIP_VERSION_CHECK = '1'
            }
            steps {
                sh '''
                    set -e
                    python --version
                    for svc in $SERVICES; do
                        echo "==================== Building $svc ===================="
                        cd "$WORKSPACE/$svc"
                        python -m venv .venv
                        . .venv/bin/activate
                        pip install --no-cache-dir -r requirements.txt -r requirements-dev.txt
                        python -m compileall -q -x '/\\.venv/' .
                        python -c "import app; print('import OK:', app.SERVICE_NAME)"
                        deactivate
                    done
                    echo "All microservices built successfully"
                '''
            }
            post {
                failure { echo 'Build failed - later stages will not run.' }
            }
        }

        // ---------------------------------------------------------------------
        stage('3. Unit Testing') {
            agent {
                docker {
                    image 'python:3.12-slim'
                    reuseNode true
                }
            }
            environment {
                HOME = "${WORKSPACE}"
            }
            steps {
                sh '''
                    mkdir -p "$WORKSPACE/reports/unit"
                    rc=0
                    for svc in $SERVICES; do
                        echo "==================== Testing $svc ===================="
                        cd "$WORKSPACE/$svc"
                        . .venv/bin/activate
                        python -m pytest tests -v --junitxml="$WORKSPACE/reports/unit/${svc}.xml" || rc=1
                        deactivate
                    done
                    exit $rc
                '''
            }
            post {
                always {
                    junit testResults: 'reports/unit/*.xml'
                }
                failure { echo 'Unit tests failed - images will not be built.' }
            }
        }

        // ---------------------------------------------------------------------
        stage('4. Docker Image Creation') {
            steps {
                sh '''
                    set -e
                    for svc in $SERVICES; do
                        IMAGE="$DOCKERHUB_USER/bookstore-$svc"
                        echo "==================== $IMAGE:$IMAGE_TAG ===================="
                        docker build \
                            --label "jenkins.build=$BUILD_NUMBER" \
                            --label "git.commit=$GIT_COMMIT_SHORT" \
                            -t "$IMAGE:$IMAGE_TAG" -t "$IMAGE:latest" "./$svc"
                    done
                    docker images | grep bookstore
                '''
                withCredentials([usernamePassword(credentialsId: 'dockerhub-creds',
                                                  usernameVariable: 'DH_USER',
                                                  passwordVariable: 'DH_PASS')]) {
                    sh '''
                        set -e
                        echo "$DH_PASS" | docker login -u "$DH_USER" --password-stdin
                        for svc in $SERVICES; do
                            docker push "$DOCKERHUB_USER/bookstore-$svc:$IMAGE_TAG"
                            docker push "$DOCKERHUB_USER/bookstore-$svc:latest"
                        done
                        docker logout
                    '''
                }
                echo "Images pushed: https://hub.docker.com/u/${env.DOCKERHUB_USER}"
            }
        }

        // ---------------------------------------------------------------------
        stage('5. Functional Testing (Selenium)') {
            steps {
                sh '''
                    set -e
                    echo "Starting the application from the new images with Docker Compose..."
                    docker compose down -v --remove-orphans || true
                    docker compose up -d --no-build
                    for i in $(seq 1 60); do
                        if curl -sf "http://localhost:$FRONTEND_PORT/" > /dev/null; then echo "Application is up"; break; fi
                        sleep 2
                    done
                    curl -sf "http://localhost:$FRONTEND_PORT/" > /dev/null

                    cd selenium-tests
                    python3 -m venv .venv
                    . .venv/bin/activate
                    pip install -q -r requirements.txt
                    mkdir -p reports
                    BASE_URL="http://localhost:$FRONTEND_PORT" python -m pytest \
                        --junitxml=reports/functional-results.xml \
                        --html=reports/functional-report.html --self-contained-html
                '''
            }
            post {
                always {
                    junit testResults: 'selenium-tests/reports/functional-results.xml', allowEmptyResults: true
                    archiveArtifacts artifacts: 'selenium-tests/reports/**', allowEmptyArchive: true
                    sh '''
                        docker compose logs --no-color > compose-logs.txt 2>&1 || true
                        docker compose down -v --remove-orphans || true
                    '''
                    archiveArtifacts artifacts: 'compose-logs.txt', allowEmptyArchive: true
                }
                failure { echo 'Functional tests failed - see the archived screenshots. Deployment skipped.' }
            }
        }

        // ---------------------------------------------------------------------
        stage('6. Kubernetes Deployment') {
            steps {
                sh '''
                    set -e
                    echo "Cluster: $(kubectl config current-context)"
                    kubectl get nodes -o wide

                    # Put the image name / tag / version of this build into the manifests
                    rm -rf k8s-rendered && mkdir k8s-rendered
                    for f in k8s/*.yaml; do
                        sed -e "s|__DOCKERHUB_USER__|$DOCKERHUB_USER|g" \
                            -e "s|__IMAGE_TAG__|$IMAGE_TAG|g" \
                            -e "s|__APP_VERSION__|$APP_VERSION|g" \
                            "$f" > "k8s-rendered/$(basename "$f")"
                    done
                    echo "Images used by the deployment:"
                    grep -h "image:" k8s-rendered/*.yaml

                    kubectl apply -f k8s-rendered/

                    # Rolling update: wait until every deployment is fully rolled out
                    for d in postgres product-service order-service frontend; do
                        kubectl -n $K8S_NAMESPACE rollout status deployment/$d --timeout=300s
                    done

                    echo "------------ Deployed resources ------------"
                    kubectl -n $K8S_NAMESPACE get deployments,pods,services,hpa,pvc -o wide
                    kubectl get pv postgres-pv

                    echo "------------ Service-to-service connectivity ------------"
                    for target in product-service:5001 order-service:5002; do
                        kubectl -n $K8S_NAMESPACE exec deploy/frontend -- python -c \
                          "import urllib.request; print('$target', urllib.request.urlopen('http://$target/health', timeout=5).read().decode())"
                    done

                    URL="http://$(minikube ip):30080"
                    echo "------------ Frontend check: $URL ------------"
                    for i in $(seq 1 30); do curl -sf "$URL/" > /dev/null && break; sleep 3; done
                    curl -sf "$URL/" | grep -o 'id="app-version">[^<]*' | sed 's/.*>/Running version: /'
                '''
            }
        }

        // ---------------------------------------------------------------------
        stage('7. Monitoring (Prometheus / Grafana)') {
            steps {
                sh '''
                    set -e
                    helm repo add prometheus-community https://prometheus-community.github.io/helm-charts --force-update
                    helm repo update prometheus-community

                    helm upgrade --install monitoring prometheus-community/kube-prometheus-stack \
                        --namespace monitoring --create-namespace \
                        -f monitoring/kube-prometheus-values.yaml \
                        --wait --timeout 15m

                    # Scrape the application's /metrics endpoints
                    kubectl apply -f monitoring/servicemonitor.yaml

                    # Load the Book Store dashboard into Grafana
                    kubectl -n monitoring create configmap bookstore-dashboard \
                        --from-file=monitoring/dashboards/bookstore-dashboard.json \
                        --dry-run=client -o yaml | kubectl apply -f -
                    kubectl -n monitoring label configmap bookstore-dashboard grafana_dashboard=1 --overwrite

                    kubectl -n monitoring get pods,svc

                    echo "Waiting for Prometheus to discover the application targets..."
                    PROM="http://$(minikube ip):30900"
                    for i in $(seq 1 20); do
                        COUNT=$(curl -sG "$PROM/api/v1/query" --data-urlencode 'query=count(up{namespace="bookstore"} == 1)' \
                                | python3 -c "import sys,json; r=json.load(sys.stdin)['data']['result']; print(r[0]['value'][1] if r else 0)" || echo 0)
                        echo "Healthy application targets: $COUNT"
                        [ "$COUNT" -ge 3 ] && break
                        sleep 15
                    done
                    curl -sG "$PROM/api/v1/query" --data-urlencode 'query=up{namespace="bookstore"}' \
                        | python3 -c "import sys,json; [print(r['metric'].get('pod'), '-> up =', r['value'][1]) for r in json.load(sys.stdin)['data']['result']]" || true

                    echo "Grafana    : http://$(minikube ip):30300  (admin / admin123)"
                    echo "Prometheus : $PROM"
                    echo "From your browser run scripts/expose-services.sh on the VM first."
                '''
            }
        }

        // ---------------------------------------------------------------------
        stage('8. Cleanup') {
            when { expression { return params.RUN_CLEANUP } }
            steps {
                echo "Application and monitoring stay up for ${params.CLEANUP_DELAY_MINUTES} minute(s) for verification..."
                sleep(time: params.CLEANUP_DELAY_MINUTES.toInteger(), unit: 'MINUTES')
                sh '''
                    echo "------------ Removing Kubernetes application resources ------------"
                    kubectl delete -f k8s-rendered/07-hpa.yaml --ignore-not-found
                    kubectl delete -f k8s-rendered/06-frontend.yaml -f k8s-rendered/05-order-service.yaml \
                                   -f k8s-rendered/04-product-service.yaml -f k8s-rendered/03-postgres.yaml --ignore-not-found
                    kubectl delete -f k8s-rendered/02-postgres-storage.yaml --ignore-not-found
                    kubectl delete -f k8s-rendered/01-config.yaml --ignore-not-found
                    kubectl -n $K8S_NAMESPACE delete pod load-generator --ignore-not-found
                    kubectl delete -f k8s-rendered/00-namespace.yaml --ignore-not-found --timeout=180s || true
                    minikube ssh -- sudo rm -rf /data/bookstore-postgres || true

                    echo "------------ Removing Prometheus and Grafana ------------"
                    kubectl delete -f monitoring/servicemonitor.yaml --ignore-not-found || true
                    # Delete operator-managed objects while the operator still runs, so their finalizers get cleared
                    kubectl -n monitoring delete prometheus,alertmanager --all --ignore-not-found --timeout=120s || true
                    helm uninstall monitoring --namespace monitoring --wait --timeout 5m || true
                    # Safety net: clear any finalizers left behind so the namespace cannot hang in "Terminating"
                    for r in $(kubectl -n monitoring get prometheus,alertmanager,servicemonitor,podmonitor,prometheusrule -o name 2>/dev/null); do
                        kubectl -n monitoring patch "$r" --type=merge -p '{"metadata":{"finalizers":null}}' || true
                    done
                    kubectl delete namespace monitoring --ignore-not-found --timeout=180s || true
                    kubectl get crd -o name | grep monitoring.coreos.com | xargs -r kubectl delete --timeout=120s || true

                    echo "------------ Removing Docker containers and images ------------"
                    docker compose down -v --remove-orphans || true
                    docker ps -aq --filter "name=bookstore" | xargs -r docker rm -f
                    for svc in $SERVICES; do
                        docker images -q "$DOCKERHUB_USER/bookstore-$svc" | sort -u | xargs -r docker rmi -f
                    done
                    docker image prune -f

                    echo "------------ Remaining resources ------------"
                    kubectl get all -A | grep -E "bookstore|monitoring" || echo "No application or monitoring resources left"
                    docker images | grep bookstore || echo "No application images left"
                '''
            }
        }
    }

    post {
        success {
            echo "Pipeline finished successfully. Images: ${env.DOCKERHUB_USER}/bookstore-*:${env.IMAGE_TAG}"
        }
        failure {
            echo 'Pipeline failed. Check the stage logs, test reports and archived screenshots.'
        }
        always {
            sh 'docker logout > /dev/null 2>&1 || true'
        }
    }
}
