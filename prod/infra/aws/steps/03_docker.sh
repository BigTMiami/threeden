# shellcheck shell=bash
# Step 03 (on the server, as root): Docker Engine and the Compose plugin, from
# Docker's own apt repository (Ubuntu's docker.io lags behind).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
APT=(apt-get -q -y -o DPkg::Lock::Timeout=600)

if ! command -v docker >/dev/null; then
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    codename="$(. /etc/os-release && echo "$VERSION_CODENAME")"
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $codename stable" \
        >/etc/apt/sources.list.d/docker.list
    "${APT[@]}" update
    "${APT[@]}" install docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi

# Every container's log capped (compose.prod.yaml caps ours too).
want='{"log-driver": "json-file", "log-opts": {"max-size": "10m", "max-file": "3"}}'
if [[ "$(cat /etc/docker/daemon.json 2>/dev/null)" != "$want" ]]; then
    echo "$want" >/etc/docker/daemon.json
    systemctl restart docker
fi
systemctl enable --now docker >/dev/null 2>&1
usermod -aG docker ubuntu
docker --version
docker compose version
