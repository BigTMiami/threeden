# shellcheck shell=bash
# deploy.sh --rollback (on the server, as root): make RELEASE, the one before,
# current again and start it, with its own settings. Migrations stay.
set -euo pipefail
: "${RELEASE:?}"
home=/srv/threeden
dir="$home/releases/$RELEASE"
left="$(readlink -f "$home/current")"
[[ -d "$dir" && "$left" != "$dir" ]] || { echo "Can't go back to $RELEASE." >&2; exit 1; }

bash "$(dirname "$0")/deploy_install.sh" "$dir"
ln -sfn "$dir" "$home/current.new"
mv -T "$home/current.new" "$home/current"
# Not somewhere a later rollback should land.
rm -f "$left/.deployed"
threeden-compose up -d --wait --remove-orphans </dev/null
threeden-compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Image}}' </dev/null
echo "Went back from $(basename "$left") to $RELEASE."
