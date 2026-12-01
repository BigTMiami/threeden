# shellcheck shell=bash
# Step 11 (on the server, as root): security updates install themselves, and
# when one needs a reboot it happens at 04:30 UTC. The containers come back
# by themselves (restart: unless-stopped).
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

apt-get -q -y -o DPkg::Lock::Timeout=600 install unattended-upgrades
cat >/etc/apt/apt.conf.d/20auto-upgrades <<'CONF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
CONF
cat >/etc/apt/apt.conf.d/52threeden-reboot <<'CONF'
// 3den (steps/11_unattended_upgrades.sh): reboot for updates that need it, at night.
Unattended-Upgrade::Automatic-Reboot "true";
Unattended-Upgrade::Automatic-Reboot-Time "04:30";
CONF
systemctl enable --now unattended-upgrades >/dev/null 2>&1
echo "Security updates: automatic, with reboots at 04:30 UTC when needed."
