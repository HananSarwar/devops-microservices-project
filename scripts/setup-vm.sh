#!/usr/bin/env bash
# =============================================================================
#  One-time setup of the CI/CD server (Ubuntu 22.04 / 24.04 VM - AWS EC2 or Azure)
#  Installs: Java 21, Jenkins, Docker (+compose), kubectl, Minikube, Helm,
#            Google Chrome (headless Selenium), Python venv
#  Then starts Minikube *as the jenkins user* so the pipeline can use kubectl.
#
#  Recommended VM: 2 vCPU / 8 GB RAM / 30 GB disk  (e.g. EC2 m7i-flex.large)
#  Open inbound ports: 22, 8080 (Jenkins), 8000 (app), 3000 (Grafana), 9090 (Prometheus)
#
#  Usage:  chmod +x setup-vm.sh && ./setup-vm.sh
# =============================================================================
set -euo pipefail

MINIKUBE_CPUS="${MINIKUBE_CPUS:-2}"
MINIKUBE_MEMORY="${MINIKUBE_MEMORY:-4800}"   # MB - leaves room for Jenkins on an 8 GB VM

echo ">>> Base packages"
sudo apt-get update -y
sudo apt-get install -y ca-certificates curl wget gnupg git unzip conntrack \
     fontconfig python3 python3-pip python3-venv

echo ">>> Java for Jenkins (21, or 25 on newer Ubuntu)"
sudo apt-get install -y openjdk-21-jre || sudo apt-get install -y openjdk-25-jre
java -version

echo ">>> Jenkins (LTS)"
sudo mkdir -p /etc/apt/keyrings
sudo wget -q -O /etc/apt/keyrings/jenkins-keyring.asc \
     https://pkg.jenkins.io/debian-stable/jenkins.io-2026.key
echo "deb [signed-by=/etc/apt/keyrings/jenkins-keyring.asc] https://pkg.jenkins.io/debian-stable binary/" \
     | sudo tee /etc/apt/sources.list.d/jenkins.list > /dev/null
sudo apt-get update -y
sudo apt-get install -y jenkins

echo ">>> Docker Engine + compose plugin"
# A real Docker Engine is needed (a systemd service), not just a docker CLI.
# On WSL, Docker Desktop leaves CLI shortcuts that point into /mnt/wsl/docker-desktop -
# remove those so they don't hide the engine we install.
for f in /usr/bin/docker /usr/local/bin/docker /usr/local/bin/docker-compose \
         /usr/local/lib/docker/cli-plugins/* /usr/local/libexec/docker/cli-plugins/*; do
    if [ -L "$f" ] && readlink "$f" | grep -q docker-desktop; then
        echo "Removing Docker Desktop shortcut: $f"
        sudo rm -f "$f"
    fi
done
hash -r
if ! systemctl list-unit-files docker.service --no-legend 2>/dev/null | grep -q docker.service; then
    # Docker's official script; on very new Ubuntu releases it may not be supported yet,
    # so fall back to Ubuntu's own packages.
    if ! curl -fsSL https://get.docker.com | sudo sh; then
        echo ">>> get.docker.com failed - installing Ubuntu's docker.io packages instead"
        sudo apt-get install -y docker.io docker-compose-v2 docker-buildx || \
        sudo apt-get install -y docker.io docker-compose-plugin docker-buildx-plugin
    fi
fi
docker compose version || echo "WARNING: docker compose plugin missing - the Selenium stage needs it"
sudo usermod -aG docker jenkins
sudo usermod -aG docker "$USER"
sudo systemctl enable --now docker

echo ">>> kubectl"
KVER=$(curl -fsSL https://dl.k8s.io/release/stable.txt)
curl -fsSLo /tmp/kubectl "https://dl.k8s.io/release/${KVER}/bin/linux/amd64/kubectl"
sudo install -m 0755 /tmp/kubectl /usr/local/bin/kubectl

echo ">>> Minikube"
curl -fsSLo /tmp/minikube https://storage.googleapis.com/minikube/releases/latest/minikube-linux-amd64
sudo install -m 0755 /tmp/minikube /usr/local/bin/minikube

echo ">>> Helm"
curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash

echo ">>> Google Chrome (headless, for Selenium)"
if ! command -v google-chrome > /dev/null; then
    wget -q -O /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
    sudo apt-get install -y /tmp/chrome.deb || sudo apt-get install -f -y
fi
google-chrome --version

echo ">>> Restart Jenkins so it picks up the docker group"
sudo systemctl restart jenkins

echo ">>> Start Minikube as the jenkins user"
sudo -u jenkins -H minikube start --driver=docker \
     --cpus="$MINIKUBE_CPUS" --memory="$MINIKUBE_MEMORY" --disk-size=15g
sudo -u jenkins -H minikube addons enable metrics-server
sudo -u jenkins -H kubectl get nodes

cat <<EOF

=====================================================================
 Setup complete.
   Jenkins URL      : http://$(curl -s --max-time 2 http://checkip.amazonaws.com || echo '<VM-PUBLIC-IP>'):8080
   Initial password : $(sudo cat /var/lib/jenkins/secrets/initialAdminPassword 2>/dev/null || echo 'see /var/lib/jenkins/secrets/initialAdminPassword')

 Run kubectl / minikube / demo scripts as the jenkins user:
   sudo -iu jenkins
 Log out and back in once so your own user can run docker.
=====================================================================
EOF
