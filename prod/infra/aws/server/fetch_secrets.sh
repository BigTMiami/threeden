#!/usr/bin/env bash
# On the server, as /usr/local/bin/threeden-fetch-secrets: writes
# /srv/threeden/.env (mode 600), which compose.prod.yaml reads, from
#
#   /srv/threeden/settings.env   the env file from the repo (not secret)
#   Parameter Store, SSM_PATH/*  the secrets, read with the instance's role
#   /srv/threeden/acme.env       ACME_CA, while setup runs with --staging
#
# Run by setup (step 06) and every deploy. Never prints a value.

set -euo pipefail

home=/srv/threeden
set -a
# shellcheck source=../env/testing.env
source "$home/settings.env"
set +a

tmp="$(mktemp "$home/.env.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
chmod 600 "$tmp"
{
    echo "# Written by threeden-fetch-secrets, $(date -u +%Y-%m-%dT%H:%M:%SZ). Don't edit:"
    echo "# change settings.env, Parameter Store's $SSM_PATH/, or acme.env, then run it again."
    cat "$home/settings.env"
    aws ssm get-parameters-by-path --region "$AWS_REGION" --path "$SSM_PATH/" --with-decryption \
        --query 'Parameters[].[Name,Value]' --output text \
        | while IFS=$'\t' read -r name value; do
            echo "${name##*/}=$value"
        done
    if [[ -f "$home/acme.env" ]]; then
        cat "$home/acme.env"
    fi
} >"$tmp"

for name in POSTGRES_PASSWORD SESSION_SECRET ACME_EMAIL; do
    grep -q "^$name=." "$tmp" || {
        echo "$SSM_PATH/$name isn't in Parameter Store. Run ./make_secrets.sh $THREEDEN_ENV on the Mac." >&2
        exit 1
    }
done
mv "$tmp" "$home/.env"
trap - EXIT
if [[ -f "$home/acme.env" ]]; then
    echo "Wrote $home/.env: settings.env, $SSM_PATH/*, and acme.env (Let's Encrypt's staging service)."
else
    echo "Wrote $home/.env: settings.env and $SSM_PATH/*."
fi
