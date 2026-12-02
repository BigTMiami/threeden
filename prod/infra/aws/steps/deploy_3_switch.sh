# shellcheck shell=bash
# Deploy step 3 (on the server, as root): make the new release current and
# start it. The API is down for a few seconds.
#
# Each release that has been switched to has a .deployed file, whose time
# says when. A rollback uses them to find the release before.
set -euo pipefail
: "${RELEASE:?}"
home=/srv/threeden
dir="$home/releases/$RELEASE"
old="$(readlink -f "$home/current")"

# Setup's first release (step 07) has no .deployed file yet.
[[ -e "$old/.deployed" ]] || touch -r "$old" "$old/.deployed"
ln -sfn "$dir" "$home/current.new"
mv -T "$home/current.new" "$home/current"
touch "$dir/.deployed"
threeden-compose up -d --wait --remove-orphans </dev/null
threeden-compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Image}}' </dev/null
