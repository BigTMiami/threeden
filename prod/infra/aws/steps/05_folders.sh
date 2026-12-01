# shellcheck shell=bash
# Step 05 (on the server, as root): /srv/threeden, its settings, and the
# server's own scripts (from /tmp/threeden-setup, which setup_instance.sh sent).
#
#   /srv/threeden/settings.env   env/<env>.env from the repo
#   /srv/threeden/releases/      one folder per release (07)
#   /srv/threeden/backups/       the last 3 dumps (backup.sh)
#   /usr/local/bin/threeden-compose, threeden-fetch-secrets, threeden-backup
set -euo pipefail
src=/tmp/threeden-setup

install -d -m 755 /srv/threeden /srv/threeden/releases
install -d -m 700 /srv/threeden/backups
install -m 644 "$src/env/$THREEDEN_ENV.env" /srv/threeden/settings.env
install -m 755 "$src/server/threeden-compose" /usr/local/bin/threeden-compose
install -m 755 "$src/server/fetch_secrets.sh" /usr/local/bin/threeden-fetch-secrets
install -m 755 "$src/server/backup.sh" /usr/local/bin/threeden-backup
ls -l /srv/threeden /usr/local/bin/threeden-*
