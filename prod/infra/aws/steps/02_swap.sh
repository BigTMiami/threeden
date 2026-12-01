# shellcheck shell=bash
# Step 02 (on the server, as root): a 2 GB swap file, so building an image
# while Postgres runs doesn't run out of memory (a t4g.small has 2 GB).
set -euo pipefail

if ! swapon --show=NAME --noheadings | grep -qx /swapfile; then
    if [[ ! -f /swapfile ]]; then
        fallocate -l 2G /swapfile
        chmod 600 /swapfile
        mkswap /swapfile >/dev/null
    fi
    swapon /swapfile
fi
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
# Swap only when memory is really short.
echo 'vm.swappiness = 10' >/etc/sysctl.d/99-threeden.conf
sysctl -q -p /etc/sysctl.d/99-threeden.conf
free -h | sed -n '1p;3p'
