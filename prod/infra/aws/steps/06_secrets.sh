# shellcheck shell=bash
# Step 06 (on the server, as root): /srv/threeden/.env from settings.env and
# Parameter Store. STAGING=1 (setup_instance.sh --staging) points Caddy at
# Let's Encrypt's staging service, whose certificates browsers warn about,
# but which doesn't use up the real service's limit while setups are tried.
set -euo pipefail

if [[ "${STAGING:-0}" == 1 ]]; then
    echo "ACME_CA=https://acme-staging-v02.api.letsencrypt.org/directory" >/srv/threeden/acme.env
else
    rm -f /srv/threeden/acme.env
fi
threeden-fetch-secrets
