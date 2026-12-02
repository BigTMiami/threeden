# shellcheck shell=bash
# For deploy.sh --rollback (on the server, as root; changes nothing): prints
# the release before the running one, then any migrations only the running
# one has, one a line. Problems go to stdout too, for deploy.sh to show.
set -euo pipefail
home=/srv/threeden
current="$(readlink -f "$home/current")"
mark="$current/.deployed"
[[ -e "$mark" ]] || mark="$current"

previous="$(find "$home/releases" -mindepth 2 -maxdepth 2 -name .deployed ! -newer "$mark" ! -path "$current/*" -printf '%T@ %h\n' \
    | sort -rn | head -n 1 | cut -d' ' -f2-)"
[[ -n "$previous" ]] || {
    echo "There's no release before $(basename "$current") on the server to go back to."
    exit 1
}
name="$(basename "$previous")"
for image in "threeden-api:$name" "threeden-web:$name"; do
    docker image inspect "$image" >/dev/null 2>&1 || {
        echo "The image $image is gone, so $name can't be started."
        exit 1
    }
done
echo "$name"
migrations() {
    find "$1/server/migrations/versions" -name '*.py' -printf '%f\n' | sort
}
comm -13 <(migrations "$previous") <(migrations "$current")
