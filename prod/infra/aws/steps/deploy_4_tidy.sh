# shellcheck shell=bash
# Deploy step 4 (on the server, as root): keep the last 3 deployed releases
# and their images. Remove the rest, with any that never got as far as running.
set -euo pipefail
home=/srv/threeden
current="$(basename "$(readlink -f "$home/current")")"

keep="$(find "$home/releases" -mindepth 2 -maxdepth 2 -name .deployed -printf '%T@ %h\n' \
    | sort -rn | head -n 3 | cut -d' ' -f2- | xargs -r -n1 basename)"
keep="$(printf '%s\n%s\n' "$keep" "$current" | sort -u)"

for dir in "$home"/releases/*/; do
    name="$(basename "$dir")"
    grep -qxF -- "$name" <<<"$keep" || { rm -rf "$dir"; echo "Removed release $name."; }
done
docker image ls --format '{{.Repository}}:{{.Tag}}' | grep -E '^threeden-(api|web):' | while IFS= read -r image; do
    grep -qxF -- "${image#*:}" <<<"$keep" && continue
    if docker image rm "$image" >/dev/null; then echo "Removed image $image."; fi
done
docker image prune -f >/dev/null
docker builder prune -f --filter until=336h >/dev/null
echo "Kept: $(tr '\n' ' ' <<<"$keep")"
