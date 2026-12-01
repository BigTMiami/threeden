# shellcheck shell=bash
# Step 10 (on the server, as root): the nightly backup (server/backup.sh) at
# 03:30 UTC, through a systemd timer.
set -euo pipefail
src=/tmp/threeden-setup

install -m 644 "$src/server/threeden-backup.service" /etc/systemd/system/threeden-backup.service
install -m 644 "$src/server/threeden-backup.timer" /etc/systemd/system/threeden-backup.timer
systemctl daemon-reload
systemctl enable --now threeden-backup.timer
systemctl list-timers threeden-backup.timer --no-pager
