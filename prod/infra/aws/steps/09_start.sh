# shellcheck shell=bash
# Step 09 (on the server, as root): wait until public DNS points the site's
# name at this server (after a rebuild the old address lingers for up to 5
# minutes, and Let's Encrypt checks the name), migrate, then start it all.
set -euo pipefail
home=/srv/threeden
set -a
# shellcheck source=../env/testing.env
source "$home/settings.env"
set +a

token="$(curl -fsS -X PUT http://169.254.169.254/latest/api/token -H 'X-aws-ec2-metadata-token-ttl-seconds: 60')"
mine="$(curl -fsS -H "X-aws-ec2-metadata-token: $token" http://169.254.169.254/latest/meta-data/public-ipv4)"
for try in $(seq 1 60); do
    seen="$(dig +short @1.1.1.1 "$SITE_ADDRESS" A | tail -n 1)"
    [[ "$seen" == "$mine" ]] && break
    [[ $try == 60 ]] && { echo "After 10 minutes, public DNS still says $SITE_ADDRESS is '$seen', not $mine." >&2; exit 1; }
    sleep 10
done
echo "DNS: $SITE_ADDRESS is $mine."

threeden-compose run --rm -T api alembic upgrade head </dev/null
threeden-compose up -d --wait --remove-orphans
threeden-compose ps --format 'table {{.Service}}\t{{.Status}}\t{{.Ports}}'
