#!/usr/bin/env bash
# How the server is: health and version, containers, disk and memory, the
# last backup and the next one, and when the certificate expires.
#
#   ./status.sh testing

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
need aws ssh curl openssl

find_instance
echo "$INSTANCE_NAME: $INSTANCE_ID at $HOST_IP ($SITE)"
echo "From here: $(curl -fsS --max-time 10 "https://$SITE/api/health" 2>&1 || true)"
expiry="$(echo | openssl s_client -connect "$SITE:443" -servername "$SITE" 2>/dev/null \
    | openssl x509 -noout -enddate -issuer 2>/dev/null | tr '\n' ' ' || true)"
if [[ -z "$expiry" ]]; then expiry="unreadable"; fi
echo "Certificate: $expiry"
echo

remote "$(remote_host)" 'sudo bash -s' <<'ON_SERVER'
set -uo pipefail
set -a; source /srv/threeden/settings.env; set +a
echo "Release: $(basename "$(readlink -f /srv/threeden/current)")"
threeden-compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
echo
df -h / | tail -n 1 | awk '{print "Disk: " $3 " used of " $2 " (" $5 ")"}'
free -h | awk '/Mem:/ {print "Memory: " $3 " used of " $2} /Swap:/ {print "Swap: " $3 " used of " $2}'
uptime -p | sed 's/^/Up: /'
[[ -f /var/run/reboot-required ]] && echo "A reboot is waiting (04:30 UTC)."
echo
latest="$(aws s3api list-objects-v2 --bucket "$BACKUP_BUCKET" --prefix "$THREEDEN_ENV/db/" \
    --query 'sort_by(Contents, &LastModified)[-1].[Key, LastModified, Size]' --output text 2>/dev/null)"
echo "Last backup: ${latest:-none yet}"
systemctl list-timers threeden-backup.timer --no-pager | sed -n 2p | awk '{print "Next backup: " $1, $2, $3, $4}'
journalctl -u threeden-backup --since -2days --no-pager -o cat 2>/dev/null | grep -E '^Backed up|rror' | tail -n 2
ON_SERVER
