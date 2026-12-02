# shellcheck shell=bash
# Deploy step 1 (on the server, as root): unpack the release deploy.sh sent,
# put its settings in place, and build its images. The running site isn't
# touched.
set -euo pipefail
: "${RELEASE:?}"
home=/srv/threeden
dir="$home/releases/$RELEASE"

if [[ "$(readlink -f "$home/current")" == "$dir" ]]; then
    # The same commit, so the same files: don't delete what's running.
    echo "$RELEASE is already the running release: building it again."
else
    rm -rf "$dir"
    mkdir -p "$dir"
    tar -xf /tmp/threeden-release.tar -C "$dir" --strip-components=1
fi
rm -f /tmp/threeden-release.tar
bash "$(dirname "$0")/deploy_install.sh" "$dir"
THREEDEN_RELEASE_DIR="$dir" threeden-compose build --quiet
echo "Built $RELEASE."
