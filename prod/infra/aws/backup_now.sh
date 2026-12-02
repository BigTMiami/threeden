#!/usr/bin/env bash
# A backup now: the database (dumped and checked on the server) and Caddy's
# certificate, to S3. Then looks in S3 from here, to see that both arrived.
#
#   ./backup_now.sh testing
#
# The same work as the nightly timer's (server/backup.sh). To put one back:
# ./setup_instance.sh testing --restore latest (or the key this prints).

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
[[ $# -le 1 ]] || die "Unknown option: $2"
need aws jq ssh

find_instance
echo "Backing up $INSTANCE_NAME ($SITE)…"
# stdin closed: the server's docker compose exec would read it.
output="$(remote "$(remote_host)" sudo threeden-backup manual </dev/null)" \
    || die "The backup failed on the server. Its messages are above."
echo "$output"

key="$(sed -n "s|^Backed up (manual): s3://$BACKUP_BUCKET/\([^,]*\),.*|\1|p" <<<"$output")"
[[ -n "$key" ]] || die "The server didn't say where the backup went."

# in_s3 <key> <least bytes>: there, encrypted, and not tiny.
in_s3() {
    local head size encryption
    head="$(aws s3api head-object --bucket "$BACKUP_BUCKET" --key "$1" --output json)" \
        || die "Not in S3: s3://$BACKUP_BUCKET/$1"
    size="$(jq -r .ContentLength <<<"$head")"
    encryption="$(jq -r '.ServerSideEncryption // "none"' <<<"$head")"
    [[ "$size" -ge "$2" ]] || die "s3://$BACKUP_BUCKET/$1 is only $size bytes."
    [[ "$encryption" != none ]] || die "s3://$BACKUP_BUCKET/$1 isn't encrypted."
    echo "  $1: $size bytes, encrypted ($encryption), $(jq -r .LastModified <<<"$head")"
}

echo "In S3, seen from here:"
in_s3 "$key" 1000
in_s3 "$THREEDEN_ENV/caddy/caddy_data.tar.gz" 1000
