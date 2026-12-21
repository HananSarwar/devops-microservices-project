# Running the whole project on a Windows laptop (WSL2) - Plan B

Use this when no cloud VM is available. WSL2 gives Windows a real Ubuntu machine,
and that Ubuntu plays the role of the EC2 instance: the same `scripts/setup-vm.sh`,
the same Jenkinsfile, the same Kubernetes / Prometheus / Grafana setup.

| Laptop RAM | `.wslconfig` memory | `MINIKUBE_MEMORY` |
|---|---|---|
| 16 GB or more | 12GB | 6000 |
| 12 GB | 9GB | 4500 |
| 8 GB | 6GB | 3500 (tight - close other apps) |

---

## 1. Install Ubuntu in WSL2  (PowerShell **as Administrator**)

```powershell
wsl --install -d Ubuntu-24.04
```
Restart the laptop if asked. Ubuntu opens and asks for a **username and password** - remember them.

## 2. Give WSL enough memory  (normal PowerShell)

```powershell
notepad "$env:USERPROFILE\.wslconfig"
```
Paste (use the numbers from the table), save, then restart WSL:
```ini
[wsl2]
memory=12GB
processors=4
swap=4GB
```
```powershell
wsl --shutdown
```

## 3. Stop Docker Desktop from interfering

Docker will be installed *inside* Ubuntu (exactly like on the VM). So:
- Docker Desktop -> Settings -> Resources -> WSL integration -> **turn OFF** Ubuntu-24.04
- **Quit Docker Desktop** while working on this (it also frees RAM)

## 4. Check systemd is on  (inside Ubuntu)

```bash
systemctl is-system-running
```
`running` or `degraded` = fine. If it says *System has not been booted with systemd*:
```bash
echo -e "[boot]\nsystemd=true" | sudo tee /etc/wsl.conf
```
then `wsl --shutdown` in PowerShell and open Ubuntu again.

## 5. Run the setup script  (inside Ubuntu)

Clone into the Linux home folder (much faster than /mnt/c):
```bash
cd ~
git clone https://github.com/HananSarwar/devops-microservices-project.git
cd devops-microservices-project
chmod +x scripts/*.sh load-tests/*.sh
MINIKUBE_MEMORY=6000 ./scripts/setup-vm.sh
```
(`get.docker.com` prints a WSL warning and waits 20 seconds - just let it continue.)

At the end it prints the Jenkins initial admin password.

## 6. Open Jenkins from Windows

WSL forwards `localhost` to Windows, so in your normal browser open **http://localhost:8080**,
then follow README section 4 (plugins, `dockerhub-creds`, pipeline job).

## 7. GitHub webhook through ngrok

GitHub cannot reach `localhost`, so ngrok gives Jenkins a temporary public HTTPS address.

1. Sign up free at ngrok.com and copy your **authtoken** from the dashboard.
2. Inside Ubuntu:
   ```bash
   curl -sSL https://ngrok-agent.s3.amazonaws.com/ngrok.asc | sudo tee /etc/apt/trusted.gpg.d/ngrok.asc >/dev/null
   echo "deb https://ngrok-agent.s3.amazonaws.com bookworm main" | sudo tee /etc/apt/sources.list.d/ngrok.list
   sudo apt-get update && sudo apt-get install -y ngrok
   ngrok config add-authtoken <YOUR_TOKEN>
   ngrok http 8080
   ```
3. Copy the `https://....ngrok-free.app` address it shows and add the GitHub webhook:
   `https://....ngrok-free.app/github-webhook/` (content type `application/json`).
4. Keep that ngrok window open. If ngrok is restarted and the address changes, update the webhook.

## 8. Demos and dashboards

Inside Ubuntu, as the jenkins user (`sudo -iu jenkins`, then `cd` to the Jenkins workspace or a clone of the repo):
```bash
./scripts/expose-services.sh
```
Then from Windows open: app **http://localhost:8000**, Grafana **http://localhost:3000**, Prometheus **http://localhost:9090**.
All other demo commands are the same as in README section 5.

## Good to know

- WSL stops when every Ubuntu window is closed - keep one open while the pipeline runs.
- After restarting the laptop: open Ubuntu, then `sudo -u jenkins -H minikube start`.
- `free -h` inside Ubuntu shows how much memory is left.
