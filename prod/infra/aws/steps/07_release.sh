# shellcheck shell=bash
# Step 07 (on the server, as root): unpack the release setup_instance.sh sent
# (/tmp/threeden-release.tar, prod/ at HEAD) into releases/RELEASE, build its
# images, and make it current. Keeps the last 3 releases.
set -euo pipefail
: "${RELEASE:?}"
home=/srv/threeden
dir="$home/releases/$RELEASE"

rm -rf "$dir"
mkdir -p "$dir"
tar -xf /tmp/threeden-release.tar -C "$dir" --strip-components=1
rm -f /tmp/threeden-release.tar
THREEDEN_RELEASE_DIR="$dir" threeden-compose build --quiet
ln -sfn "$dir" "$home/current.new"
mv -T "$home/current.new" "$home/current"

# The last 3 releases stay (for --rollback); never the current one.
current="$(readlink -f "$home/current")"
find "$home/releases" -mindepth 1 -maxdepth 1 -type d -printf '%T@ %p\n' | sort -rn | tail -n +4 | cut -d' ' -f2- \
    | while read -r old; do [[ "$old" == "$current" ]] || rm -rf "$old"; done
echo "Release $RELEASE built and current."
docker image ls --format '{{.Repository}}:{{.Tag}} {{.Size}}' | grep '^threeden-'
