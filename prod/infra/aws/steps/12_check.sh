# shellcheck shell=bash
# Step 12 (on the server, as root): the site answers over HTTPS with the
# version just sent, sends HSTS, and the API's container can't get the
# instance role's keys (IMDSv2, hop limit 1).
set -euo pipefail
home=/srv/threeden
set -a
# shellcheck source=../env/testing.env
source "$home/settings.env"
set +a

# Through Caddy, by name, on this machine. Staging certificates aren't trusted.
curl_opts=(-fsS --max-time 10 --resolve "$SITE_ADDRESS:443:127.0.0.1")
[[ -f "$home/acme.env" ]] && curl_opts+=(-k)
health=""
for try in $(seq 1 24); do
    health="$(curl "${curl_opts[@]}" "https://$SITE_ADDRESS/api/health" 2>/dev/null)" && break
    [[ $try == 24 ]] && { echo "No HTTPS answer from $SITE_ADDRESS after 2 minutes. Caddy's log:" >&2; threeden-compose logs --tail 30 web >&2; exit 1; }
    sleep 5
done
echo "Health: $health"
version="$(echo "$health" | jq -r .version)"
[[ "$(echo "$health" | jq -r .status)" == ok ]] || { echo "Not ok." >&2; exit 1; }
[[ -z "${EXPECTED_VERSION:-}" || "$version" == "$EXPECTED_VERSION" ]] \
    || { echo "Running $version, expected $EXPECTED_VERSION." >&2; exit 1; }
curl "${curl_opts[@]}" -o /dev/null -D - "https://$SITE_ADDRESS/" | grep -qi '^strict-transport-security:' \
    || { echo "No Strict-Transport-Security header." >&2; exit 1; }
echo "HTTPS: ok, version $version, HSTS on."

# IMDSv2 with hop limit 1: the token can't reach a container.
if threeden-compose exec -T api python -c "
import urllib.request
request = urllib.request.Request('http://169.254.169.254/latest/api/token', method='PUT',
                                 headers={'X-aws-ec2-metadata-token-ttl-seconds': '60'})
urllib.request.urlopen(request, timeout=3)
" 2>/dev/null; then
    echo "The API's container got a metadata token: IMDS isn't limited to the host." >&2
    exit 1
fi
echo "IMDS: the API's container can't get the role's keys."
