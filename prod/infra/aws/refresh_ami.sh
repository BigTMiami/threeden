#!/usr/bin/env bash
# Writes the newest Ubuntu 24.04 arm64 AMI into instances/<env>.json, from
# Canonical's public Parameter Store entry (its ami_alias). Run before
# create_ec2, so a new server starts from the latest image.
#
#   ./refresh_ami.sh testing

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
need aws jq

alias_name="$(jq -r .ami_alias "$INSTANCE_FILE")"
old="$(jq -r .ami "$INSTANCE_FILE")"
new="$(aws ssm get-parameter --name "$alias_name" --query Parameter.Value --output text)"
[[ "$new" == ami-* ]] || die "No AMI from $alias_name (got '$new')."
image="$(aws ec2 describe-images --image-ids "$new" --query 'Images[0].Name' --output text)"

if [[ "$new" == "$old" ]]; then
    echo "instances/$ENV_NAME.json already has the newest: $new ($image)."
    exit 0
fi
updated="$(jq --indent 4 --arg ami "$new" '.ami = $ami' "$INSTANCE_FILE")"
printf '%s\n' "$updated" >"$INSTANCE_FILE"
echo "instances/$ENV_NAME.json: $old → $new ($image)."
