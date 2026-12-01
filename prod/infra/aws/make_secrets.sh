#!/usr/bin/env bash
# The server's secrets, in Parameter Store as SecureString under SSM_PATH
# (docs/dev_plan_infrastructure.md, "Secrets"). Never overwrites one that
# exists, and never prints a value.
#
#   ./make_secrets.sh testing
#
#   POSTGRES_PASSWORD  32 random letters and digits (no URL escaping needed)
#   SESSION_SECRET     64 random letters and digits
#   ACME_EMAIL         asked for (or THREEDEN_ACME_EMAIL): where Let's Encrypt
#                      sends certificate warnings. Kept only in AWS.
#
# To change one: aws ssm put-parameter --name … --type SecureString --overwrite,
# then ./deploy.sh testing (it fetches them again).

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
need aws

# head stops tr once it has enough, which pipefail would count as a failure
# (and set -e would then end the script, silently), so not here.
random_text() {
    (
        set +o pipefail
        LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c "$1"
    )
}

exists() {
    aws ssm get-parameter --name "$SSM_PATH/$1" --query Parameter.Name --output text >/dev/null 2>&1
}

put() {
    # The value goes in on stdin's file descriptor, not the command line, so
    # it doesn't show in `ps` while this runs.
    aws ssm put-parameter --name "$SSM_PATH/$1" --type SecureString \
        --description "3den $ENV_NAME: $2" --value "file:///dev/stdin" >/dev/null
    echo "  $SSM_PATH/$1: made"
}

echo "Secrets for '$ENV_NAME' in Parameter Store ($AWS_REGION):"
for name in POSTGRES_PASSWORD SESSION_SECRET ACME_EMAIL; do
    if exists "$name"; then
        echo "  $SSM_PATH/$name: there already (left as it is)"
        continue
    fi
    case "$name" in
        POSTGRES_PASSWORD) random_text 32 | put "$name" "the database password" ;;
        SESSION_SECRET) random_text 64 | put "$name" "the API's SESSION_SECRET (not used by the code yet)" ;;
        ACME_EMAIL)
            email="${THREEDEN_ACME_EMAIL:-}"
            [[ -n "$email" ]] || read -r -p "  Email for Let's Encrypt's certificate warnings: " email
            [[ "$email" == *@*.* ]] || die "That doesn't look like an email address."
            printf '%s' "$email" | put "$name" "Let's Encrypt's contact address"
            ;;
    esac
done
