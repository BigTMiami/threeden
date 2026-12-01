# shellcheck shell=bash
# Step 08 (on the server, as root): with RESTORE (setup_instance.sh --restore
# latest|<s3 key>), put a backup's database and certificate back before
# anything else starts. Without it, a fresh database.
set -euo pipefail
home=/srv/threeden
set -a
# shellcheck source=../env/testing.env
source "$home/settings.env"
set +a

if [[ -z "${RESTORE:-}" ]]; then
    echo "No --restore: starting with an empty database."
    exit 0
fi

key="$RESTORE"
if [[ "$RESTORE" == latest ]]; then
    key="$(aws s3api list-objects-v2 --bucket "$BACKUP_BUCKET" --prefix "$THREEDEN_ENV/db/" \
        --query 'sort_by(Contents, &LastModified)[-1].Key' --output text)"
    [[ "$key" == *.dump ]] || { echo "No backups under s3://$BACKUP_BUCKET/$THREEDEN_ENV/db/." >&2; exit 1; }
fi
dump="$home/backups/restore.dump"
aws s3 cp --only-show-errors "s3://$BACKUP_BUCKET/$key" "$dump"

# The database: only Postgres running, then the dump in place of whatever's there.
threeden-compose up -d --wait db
threeden-compose exec -T db pg_restore -U threeden -d threeden --clean --if-exists --no-owner <"$dump"
rm -f "$dump"
echo "Restored the database from s3://$BACKUP_BUCKET/$key."

# The certificate, so Let's Encrypt isn't asked again.
certs="$home/backups/caddy_data.tar.gz"
if aws s3 cp --only-show-errors "s3://$BACKUP_BUCKET/$THREEDEN_ENV/caddy/caddy_data.tar.gz" "$certs" 2>/dev/null; then
    threeden-compose run --rm --no-deps -T --entrypoint sh web -c 'rm -rf /data/* && tar -xzf - -C /data' <"$certs"
    rm -f "$certs"
    echo "Restored Caddy's certificate folder."
else
    echo "No certificate backup: Caddy will ask Let's Encrypt for one."
fi
