#!/usr/bin/env bash
# What the admin site needs in AWS (docs/dev_plan_admin.md). Safe to run again.
#
#   ./admin_setup.sh testing --check   say what's there and what's missing; change nothing
#                                      (its look at the cost tags is a Cost Explorer
#                                      question: one cent)
#   ./admin_setup.sh testing           make what's missing (asks first)
#
# What it makes, from env/testing.env:
#   1. A DNS name, ADMIN_ADDRESS (admin.testing.threeden.com), pointing at
#      the same server as SITE_ADDRESS. Caddy gets its certificate on the
#      next deploy. Make this BEFORE deploying a release with the admin site,
#      or Caddy keeps failing to get that certificate.
#   2. IAM user ADMIN_USER, which may only READ: the list of backups in
#      BACKUP_BUCKET (THREEDEN_ENV/db/), the email numbers from SES, the
#      instance's type and start time, and the costs (Cost Explorer: a cent
#      per question; the server asks about twice a day).
#   3. Its access key, saved in Parameter Store as
#      SSM_PATH/ADMIN_AWS_ACCESS_KEY_ID and SSM_PATH/ADMIN_AWS_SECRET_ACCESS_KEY.
#      Never shown or written to disk; deploys pass it to the API and worker.
#   4. Tags on the instance, its disk and its address: Project=threeden and
#      Environment=THREEDEN_ENV, so costs can be split.
#   5. The Project and Environment tags turned on for cost reports (Billing,
#      "cost allocation tags"). Free. AWS only knows a tag a day or so after
#      it's first used, so this step may have to wait for a second run.
#
# It never deletes anything.

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
CHECK=false
[[ "${2:-}" == --check ]] && CHECK=true
[[ $# -le 2 ]] || die "Unknown option: $3"
need aws jq

[[ -n "${ADMIN_ADDRESS:-}" && -n "${ADMIN_USER:-}" && -n "${BACKUP_BUCKET:-}" ]] \
    || die "env/$ENV_NAME.env needs ADMIN_ADDRESS, ADMIN_USER and BACKUP_BUCKET."

ZONE_NAME="$(jq -r '.dns_name' "$INSTANCE_FILE")"
MISSING=()
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

note() { printf '  %-14s %s\n' "$1" "$2"; }

jq -n --arg bucket "$BACKUP_BUCKET" --arg prefix "$THREEDEN_ENV/db/" '{
    Version: "2012-10-17",
    Statement: [
        {Sid: "Backups", Effect: "Allow", Action: "s3:ListBucket",
         Resource: "arn:aws:s3:::\($bucket)",
         Condition: {StringLike: {"s3:prefix": ["\($prefix)*"]}}},
        {Sid: "Email", Effect: "Allow",
         Action: ["ses:GetSendStatistics", "ses:GetSendQuota"], Resource: "*"},
        {Sid: "Instance", Effect: "Allow", Action: "ec2:DescribeInstances", Resource: "*"},
        {Sid: "Cost", Effect: "Allow", Action: "ce:GetCostAndUsage", Resource: "*"}
    ]
}' >"$TMP/user_policy.json"

# ─── Look ──────────────────────────────────────────────────────────────────

same() { [[ "$(jq -S . 2>/dev/null)" == "$(jq -S . "$1")" ]]; }

find_instance
ZONE_ID="$(aws route53 list-hosted-zones-by-name --dns-name "$ZONE_NAME" \
    --query "HostedZones[?Name=='$ZONE_NAME.'].Id | [0]" --output text)"
[[ -n "$ZONE_ID" && "$ZONE_ID" != None ]] || die "No Route 53 zone for $ZONE_NAME."
ZONE_ID="${ZONE_ID##*/}"

dns_value() {
    aws route53 list-resource-record-sets --hosted-zone-id "$ZONE_ID" \
        --query "ResourceRecordSets[?Name=='$1.' && Type=='A'].ResourceRecords[0].Value | [0]" \
        --output text
}
user_exists() { aws iam get-user --user-name "$ADMIN_USER" >/dev/null 2>&1; }
user_policy_ok() {
    aws iam get-user-policy --user-name "$ADMIN_USER" --policy-name admin-read \
        --query PolicyDocument --output json 2>/dev/null | same "$TMP/user_policy.json"
}
parameter_exists() { aws ssm get-parameter --name "$SSM_PATH/$1" >/dev/null 2>&1; }
tagged_resources() {
    # The instance, its disks and its Elastic IP.
    local volumes allocation
    volumes="$(aws ec2 describe-instances --instance-ids "$INSTANCE_ID" \
        --query 'Reservations[].Instances[].BlockDeviceMappings[].Ebs.VolumeId' --output text)"
    allocation="$(aws ec2 describe-addresses --filters "Name=instance-id,Values=$INSTANCE_ID" \
        --query 'Addresses[].AllocationId' --output text)"
    # shellcheck disable=SC2086  # one word per id
    echo "$INSTANCE_ID" $volumes $allocation
}
tags_ok() {
    local resource
    for resource in $(tagged_resources); do
        [[ "$(aws ec2 describe-tags --filters "Name=resource-id,Values=$resource" \
            "Name=key,Values=Project,Environment" --query 'length(Tags)' --output text)" == 2 ]] \
            || return 1
    done
}
cost_tags_ok() {
    [[ "$(aws ce list-cost-allocation-tags --tag-keys Project Environment --status Active \
        --query 'length(CostAllocationTags)' --output text 2>/dev/null)" == 2 ]]
}

echo "Environment '$ENV_NAME', instance $INSTANCE_ID ($HOST_IP), zone $ZONE_NAME:"

ADMIN_DNS="$(dns_value "$ADMIN_ADDRESS")"
if [[ "$ADMIN_DNS" == "$HOST_IP" ]]; then note "DNS" "$ADMIN_ADDRESS → $HOST_IP"; else
    note "DNS" "$ADMIN_ADDRESS: ${ADMIN_DNS/None/missing} (should be $HOST_IP)"
    MISSING+=(dns)
fi
if user_exists; then note "user" "$ADMIN_USER: there"; else
    note "user" "$ADMIN_USER: missing"
    MISSING+=(user)
fi
if user_exists && user_policy_ok; then note "permissions" "read-only: backups, SES, EC2, costs"; else
    note "permissions" "missing or different"
    MISSING+=(permissions)
fi
if parameter_exists ADMIN_AWS_ACCESS_KEY_ID && parameter_exists ADMIN_AWS_SECRET_ACCESS_KEY; then
    note "key" "$SSM_PATH/ADMIN_AWS_ACCESS_KEY_ID and ADMIN_AWS_SECRET_ACCESS_KEY: there"
else
    note "key" "$SSM_PATH/ADMIN_AWS_ACCESS_KEY_ID and ADMIN_AWS_SECRET_ACCESS_KEY: missing"
    MISSING+=(key)
fi
if tags_ok; then note "tags" "Project=threeden, Environment=$THREEDEN_ENV"; else
    note "tags" "missing on the instance, its disk or its address"
    MISSING+=(tags)
fi
if cost_tags_ok; then note "cost tags" "Project and Environment on in Billing"; else
    note "cost tags" "not on in Billing yet"
    MISSING+=(cost-tags)
fi

if [[ ${#MISSING[@]} -eq 0 ]]; then
    echo "Nothing missing."
    exit 0
fi
if [[ "$CHECK" == true ]]; then
    echo "Missing: ${MISSING[*]}. Run without --check to make them."
    exit 0
fi

# ─── Make ──────────────────────────────────────────────────────────────────

read -r -p "Make what's missing (${MISSING[*]})? [y/N] " answer
[[ "$answer" == [yY]* ]] || die "Nothing changed."

# 1. The DNS name.
if [[ "$ADMIN_DNS" != "$HOST_IP" ]]; then
    jq -n --arg name "$ADMIN_ADDRESS" --arg ip "$HOST_IP" '{Changes: [{Action: "UPSERT",
        ResourceRecordSet: {Name: $name, Type: "A", TTL: 300, ResourceRecords: [{Value: $ip}]}}]}' \
        >"$TMP/dns.json"
    aws route53 change-resource-record-sets --hosted-zone-id "$ZONE_ID" \
        --change-batch "file://$TMP/dns.json" >/dev/null
    echo "  DNS: $ADMIN_ADDRESS → $HOST_IP"
fi

# 2. The read-only user.
if ! user_exists; then
    aws iam create-user --user-name "$ADMIN_USER" \
        --tags Key=Project,Value=threeden Key=Environment,Value="$THREEDEN_ENV" >/dev/null
    echo "  user $ADMIN_USER: made"
fi
user_policy_ok || {
    aws iam put-user-policy --user-name "$ADMIN_USER" --policy-name admin-read \
        --policy-document "file://$TMP/user_policy.json"
    echo "  user $ADMIN_USER: may only read backups' list, SES, EC2 and costs"
}

# 3. Its key, straight into Parameter Store. Never printed.
if ! (parameter_exists ADMIN_AWS_ACCESS_KEY_ID && parameter_exists ADMIN_AWS_SECRET_ACCESS_KEY); then
    keys="$(aws iam list-access-keys --user-name "$ADMIN_USER" --query 'length(AccessKeyMetadata)' --output text)"
    [[ "$keys" -lt 2 ]] || die "$ADMIN_USER already has 2 access keys. Delete an unused one in IAM, then run this again."
    read -r key_id secret < <(aws iam create-access-key --user-name "$ADMIN_USER" \
        --query 'AccessKey.[AccessKeyId, SecretAccessKey]' --output text)
    put() {
        aws ssm put-parameter --name "$SSM_PATH/$1" --type SecureString --overwrite \
            --description "3den $ENV_NAME: $2" --value "file:///dev/stdin" >/dev/null
        echo "  $SSM_PATH/$1: made"
    }
    printf '%s' "$key_id" | put ADMIN_AWS_ACCESS_KEY_ID "read-only access key id for the admin site ($ADMIN_USER)"
    printf '%s' "$secret" | put ADMIN_AWS_SECRET_ACCESS_KEY "read-only secret access key for the admin site ($ADMIN_USER)"
    unset key_id secret
fi

# 4. Tags, for splitting costs.
tags_ok || {
    # shellcheck disable=SC2046  # one argument per resource id
    aws ec2 create-tags --resources $(tagged_resources) \
        --tags Key=Project,Value=threeden Key=Environment,Value="$THREEDEN_ENV"
    echo "  tags: Project=threeden, Environment=$THREEDEN_ENV"
}

# 5. Those tags in cost reports.
cost_tags_ok || {
    if aws ce update-cost-allocation-tags-status --cost-allocation-tags-status \
        TagKey=Project,Status=Active TagKey=Environment,Status=Active >/dev/null 2>&1; then
        echo "  cost tags: on"
    else
        echo "  cost tags: AWS doesn't know these tags yet. Run this again tomorrow."
    fi
}

echo "Done. Check with: ./admin_setup.sh $ENV_NAME --check"
echo "The API gets the key, and Caddy the new name, on the next deploy."
