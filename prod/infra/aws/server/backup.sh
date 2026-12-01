#!/usr/bin/env bash
# On the server, as /usr/local/bin/threeden-backup: a database dump to S3,
# checked before it goes, plus Caddy's certificate folder.
#
#   threeden-backup            nightly (the systemd timer, 03:30 UTC)
#   threeden-backup manual     backup_now.sh from the Mac
#   threeden-backup predeploy  deploy.sh, before changing anything
#
#   s3://BACKUP_BUCKET/<env>/db/2026-12-01T0330Z_0.8.4.dump       nightly, manual
#   s3://BACKUP_BUCKET/<env>/db/predeploy/…                        predeploy
#   s3://BACKUP_BUCKET/<env>/caddy/caddy_data.tar.gz               the certificate
#
# The bucket deletes dumps after 35 days (pre-deploy ones after 14). The
# last 3 dumps also stay in /srv/threeden/backups.

set -euo pipefail

home=/srv/threeden
kind="${1:-nightly}"
set -a
# shellcheck source=../env/testing.env
source "$home/settings.env"
set +a

version="$(jq -r .version "$home/current/shared/version.json")"
name="$(date -u +%Y-%m-%dT%H%MZ)_$version.dump"
case "$kind" in
    nightly | manual) key="$THREEDEN_ENV/db/$name" ;;
    predeploy) key="$THREEDEN_ENV/db/predeploy/$name" ;;
    *)
        echo "Usage: threeden-backup [nightly|manual|predeploy]" >&2
        exit 2
        ;;
esac

mkdir -p "$home/backups"
chmod 700 "$home/backups"
file="$home/backups/$name"
threeden-compose exec -T db pg_dump -U threeden -Fc threeden >"$file"
# A dump that can't be read fails here, loudly, not on the day it's needed.
threeden-compose exec -T db pg_restore --list <"$file" >/dev/null
size="$(stat -c %s "$file")"
[[ "$size" -gt 1000 ]] || {
    echo "The dump is only $size bytes: not uploading it." >&2
    exit 1
}
aws s3 cp --only-show-errors --region "$AWS_REGION" "$file" "s3://$BACKUP_BUCKET/$key"

# The certificate and its key, so a rebuild puts them back instead of asking
# Let's Encrypt again (five certificates per name per week).
certs="$home/backups/caddy_data.tar.gz"
threeden-compose exec -T web tar -czf - -C /data . >"$certs"
aws s3 cp --only-show-errors --region "$AWS_REGION" "$certs" "s3://$BACKUP_BUCKET/$THREEDEN_ENV/caddy/caddy_data.tar.gz"

# Keep the last 3 dumps here.
find "$home/backups" -name '*.dump' -printf '%T@ %p\n' | sort -rn | tail -n +4 | cut -d' ' -f2- | xargs -r rm -f

echo "Backed up ($kind): s3://$BACKUP_BUCKET/$key, $((size / 1024)) KB, checked; and the certificate."
