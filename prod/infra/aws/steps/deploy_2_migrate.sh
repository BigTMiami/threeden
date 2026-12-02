# shellcheck shell=bash
# Deploy step 2 (on the server, as root): a backup, then the new release's
# migrations. The old release is still the one running.
set -euo pipefail
: "${RELEASE:?}"

threeden-backup predeploy </dev/null
# --no-deps: the database is already running; leave its container alone.
THREEDEN_RELEASE_DIR="/srv/threeden/releases/$RELEASE" \
    threeden-compose run --rm -T --no-deps api alembic upgrade head </dev/null
echo "Migrated for $RELEASE."
