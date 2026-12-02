# shellcheck shell=bash
# On the server, as root, from the other deploy steps: puts a release's own
# settings and server scripts in place, and fetches the secrets again. What's
# used is what was committed with that release, so a rollback gets its own.
#
#   bash deploy_install.sh /srv/threeden/releases/<version>-<sha>
set -euo pipefail
dir="${1:?which release folder}"
src="$dir/infra/aws"

[[ -f "$src/env/$THREEDEN_ENV.env" ]] || {
    echo "$(basename "$dir") has no settings for $THREEDEN_ENV." >&2
    exit 1
}
install -m 644 "$src/env/$THREEDEN_ENV.env" /srv/threeden/settings.env
install -m 755 "$src/server/threeden-compose" /usr/local/bin/threeden-compose
install -m 755 "$src/server/fetch_secrets.sh" /usr/local/bin/threeden-fetch-secrets
install -m 755 "$src/server/backup.sh" /usr/local/bin/threeden-backup
install -m 644 "$src/server/threeden-backup.service" /etc/systemd/system/threeden-backup.service
install -m 644 "$src/server/threeden-backup.timer" /etc/systemd/system/threeden-backup.timer
systemctl daemon-reload
systemctl try-restart threeden-backup.timer
threeden-fetch-secrets
