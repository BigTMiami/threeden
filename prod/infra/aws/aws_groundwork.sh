#!/usr/bin/env bash
# The AWS pieces the server needs, made once (docs/dev_plan_infrastructure.md,
# step 8.11). Safe to run again: what exists is left as it is.
#
#   ./aws_groundwork.sh testing --check   say what's there and what's missing; change nothing
#   ./aws_groundwork.sh testing           make what's missing (asks first)
#
# What it makes, from env/testing.env:
#   1. Key pair KEY_PAIR (ed25519). Its private key goes to THREEDEN_SSH_KEY
#      (~/.ssh/threeden-testing.pem, mode 600) and nowhere else.
#   2. Security group SECURITY_GROUP in the default VPC: 80 and 443 (TCP,
#      and UDP for HTTP/3) from anywhere; 22 from this Mac's address only.
#   3. Role INSTANCE_ROLE, for the server itself, and its instance profile:
#      read SSM_PATH/* in Parameter Store; put, get and list objects under
#      THREEDEN_ENV/ in BACKUP_BUCKET. Nothing else.
#   4. Bucket BACKUP_BUCKET: public access blocked, encrypted (SSE-S3),
#      HTTPS only, dumps deleted after 35 days (pre-deploy ones after 14).
#   5. Budget BUDGET_NAME: BUDGET_USD a month for the whole account, emailing
#      you at 80% spent and when the forecast passes 100%. The email address
#      is asked for (or THREEDEN_BUDGET_EMAIL), and kept only in AWS.
#
# It never deletes or changes anything that already exists, except adding a
# missing rule to the security group.

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
CHECK=false
[[ "${2:-}" == --check ]] && CHECK=true
need aws jq curl

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
MISSING=()

note() { printf '  %-14s %s\n' "$1" "$2"; }

# ─── Look ──────────────────────────────────────────────────────────────────

key_pair_exists() {
    aws ec2 describe-key-pairs --key-names "$KEY_PAIR" >/dev/null 2>&1
}
role_exists() {
    aws iam get-role --role-name "$INSTANCE_ROLE" >/dev/null 2>&1
}
profile_has_role() {
    aws iam get-instance-profile --instance-profile-name "$INSTANCE_ROLE" \
        --query 'InstanceProfile.Roles[].RoleName' --output text 2>/dev/null | grep -qx "$INSTANCE_ROLE"
}
bucket_exists() {
    aws s3api head-bucket --bucket "$BACKUP_BUCKET" >/dev/null 2>&1
}
budget_exists() {
    aws budgets describe-budget --account-id "$ACCOUNT" --budget-name "$BUDGET_NAME" >/dev/null 2>&1
}

echo "Account $ACCOUNT, $AWS_REGION, environment '$ENV_NAME':"
if key_pair_exists; then
    if [[ -f "$THREEDEN_SSH_KEY" ]]; then note "key pair" "$KEY_PAIR: there, and $THREEDEN_SSH_KEY"; else
        note "key pair" "$KEY_PAIR: there, but $THREEDEN_SSH_KEY is missing on this Mac!"
    fi
else
    note "key pair" "$KEY_PAIR: missing"
    MISSING+=(key)
fi
GROUP_ID="$(security_group_id)"
if [[ -n "$GROUP_ID" ]]; then note "security grp" "$SECURITY_GROUP: there ($GROUP_ID)"; else
    note "security grp" "$SECURITY_GROUP: missing"
    MISSING+=(group)
fi
if role_exists && profile_has_role; then note "role" "$INSTANCE_ROLE: there, with its instance profile"; else
    note "role" "$INSTANCE_ROLE (or its instance profile): missing"
    MISSING+=(role)
fi
if bucket_exists; then note "bucket" "$BACKUP_BUCKET: there"; else
    note "bucket" "$BACKUP_BUCKET: missing"
    MISSING+=(bucket)
fi
if budget_exists; then note "budget" "$BUDGET_NAME: there"; else
    note "budget" "$BUDGET_NAME (\$$BUDGET_USD a month, whole account): missing"
    MISSING+=(budget)
fi

if [[ ${#MISSING[@]} -eq 0 ]]; then
    echo "Nothing to make."
    exit 0
fi
if [[ "$CHECK" == true ]]; then
    echo "(--check: nothing changed)"
    exit 0
fi
[[ " ${MISSING[*]} " == *" key "* && -e "$THREEDEN_SSH_KEY" ]] \
    && die "$THREEDEN_SSH_KEY exists, but AWS has no key pair $KEY_PAIR. Move the file aside first."
if [[ " ${MISSING[*]} " == *" budget "* ]]; then
    BUDGET_EMAIL="${THREEDEN_BUDGET_EMAIL:-}"
    if [[ -z "$BUDGET_EMAIL" ]]; then
        read -r -p "Email for the budget alerts: " BUDGET_EMAIL
    fi
    [[ "$BUDGET_EMAIL" == *@*.* ]] || die "That doesn't look like an email address."
fi
read -r -p "Make what's missing (${MISSING[*]})? [y/N] " answer
[[ "$answer" == [yY]* ]] || die "Nothing changed."

# ─── Make ──────────────────────────────────────────────────────────────────

if [[ " ${MISSING[*]} " == *" key "* ]]; then
    mkdir -p "$(dirname "$THREEDEN_SSH_KEY")"
    (
        umask 077
        aws ec2 create-key-pair --key-name "$KEY_PAIR" --key-type ed25519 \
            --tag-specifications "ResourceType=key-pair,Tags=[{Key=Project,Value=threeden}]" \
            --query KeyMaterial --output text >"$THREEDEN_SSH_KEY"
    )
    chmod 600 "$THREEDEN_SSH_KEY"
    echo "Made key pair $KEY_PAIR; its private key is $THREEDEN_SSH_KEY."
fi

if [[ " ${MISSING[*]} " == *" group "* ]]; then
    VPC="$(aws ec2 describe-vpcs --filters Name=is-default,Values=true --query 'Vpcs[0].VpcId' --output text)"
    [[ "$VPC" == vpc-* ]] || die "No default VPC in $AWS_REGION."
    GROUP_ID="$(aws ec2 create-security-group --group-name "$SECURITY_GROUP" --vpc-id "$VPC" \
        --description "3den $ENV_NAME: HTTPS from anywhere, SSH from one address" \
        --tag-specifications "ResourceType=security-group,Tags=[{Key=Project,Value=threeden}]" \
        --query GroupId --output text)"
    echo "Made security group $SECURITY_GROUP ($GROUP_ID)."
fi
# The web ports, each added if it isn't there yet.
for rule in tcp:80 tcp:443 udp:443; do
    protocol="${rule%%:*}"
    port="${rule##*:}"
    has="$(aws ec2 describe-security-groups --group-ids "$GROUP_ID" \
        --query "SecurityGroups[0].IpPermissions[?IpProtocol=='$protocol' && FromPort==\`$port\`].IpRanges[].CidrIp" --output text)"
    if [[ "$has" != *0.0.0.0/0* ]]; then
        aws ec2 authorize-security-group-ingress --group-id "$GROUP_ID" \
            --protocol "$protocol" --port "$port" --cidr 0.0.0.0/0 >/dev/null
        echo "Opened $protocol $port to anywhere."
    fi
done
# SSH from this Mac, if there's no SSH rule yet. (Moving it to a new address
# later is ssh_allow_my_ip.sh's job.)
# shellcheck disable=SC2016  # `22` is JMESPath's, not the shell's
if [[ -z "$(aws ec2 describe-security-groups --group-ids "$GROUP_ID" \
    --query 'SecurityGroups[0].IpPermissions[?FromPort==`22`].IpRanges[].CidrIp' --output text)" ]]; then
    allow_ssh_from_my_ip "$GROUP_ID"
fi

if [[ " ${MISSING[*]} " == *" role "* ]]; then
    if ! role_exists; then
        aws iam create-role --role-name "$INSTANCE_ROLE" \
            --description "3den $ENV_NAME server: its secrets and its backups, nothing else" \
            --tags Key=Project,Value=threeden \
            --assume-role-policy-document '{
                "Version": "2012-10-17",
                "Statement": [{"Effect": "Allow", "Principal": {"Service": "ec2.amazonaws.com"}, "Action": "sts:AssumeRole"}]
            }' >/dev/null
        echo "Made role $INSTANCE_ROLE."
    fi
    # SecureString parameters use the account's aws/ssm key, whose own policy
    # lets Parameter Store decrypt for anyone allowed to read them, so no KMS
    # permission is needed here.
    aws iam put-role-policy --role-name "$INSTANCE_ROLE" --policy-name threeden-server \
        --policy-document "{
            \"Version\": \"2012-10-17\",
            \"Statement\": [
                {\"Sid\": \"Secrets\", \"Effect\": \"Allow\",
                 \"Action\": [\"ssm:GetParametersByPath\", \"ssm:GetParameters\", \"ssm:GetParameter\"],
                 \"Resource\": [\"arn:aws:ssm:$AWS_REGION:$ACCOUNT:parameter$SSM_PATH\",
                                \"arn:aws:ssm:$AWS_REGION:$ACCOUNT:parameter$SSM_PATH/*\"]},
                {\"Sid\": \"BackupObjects\", \"Effect\": \"Allow\",
                 \"Action\": [\"s3:PutObject\", \"s3:GetObject\"],
                 \"Resource\": \"arn:aws:s3:::$BACKUP_BUCKET/$THREEDEN_ENV/*\"},
                {\"Sid\": \"BackupList\", \"Effect\": \"Allow\",
                 \"Action\": \"s3:ListBucket\",
                 \"Resource\": \"arn:aws:s3:::$BACKUP_BUCKET\",
                 \"Condition\": {\"StringLike\": {\"s3:prefix\": [\"$THREEDEN_ENV/*\"]}}}
            ]
        }"
    if ! aws iam get-instance-profile --instance-profile-name "$INSTANCE_ROLE" >/dev/null 2>&1; then
        aws iam create-instance-profile --instance-profile-name "$INSTANCE_ROLE" \
            --tags Key=Project,Value=threeden >/dev/null
    fi
    if ! profile_has_role; then
        aws iam add-role-to-instance-profile --instance-profile-name "$INSTANCE_ROLE" --role-name "$INSTANCE_ROLE"
    fi
    echo "Role $INSTANCE_ROLE: its policy and instance profile are in place."
fi

if [[ " ${MISSING[*]} " == *" bucket "* ]]; then
    # us-east-1 takes no LocationConstraint.
    if [[ "$AWS_REGION" == us-east-1 ]]; then
        aws s3api create-bucket --bucket "$BACKUP_BUCKET" >/dev/null
    else
        aws s3api create-bucket --bucket "$BACKUP_BUCKET" \
            --create-bucket-configuration "LocationConstraint=$AWS_REGION" >/dev/null
    fi
    aws s3api put-public-access-block --bucket "$BACKUP_BUCKET" --public-access-block-configuration \
        BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
    aws s3api put-bucket-ownership-controls --bucket "$BACKUP_BUCKET" \
        --ownership-controls 'Rules=[{ObjectOwnership=BucketOwnerEnforced}]'
    aws s3api put-bucket-encryption --bucket "$BACKUP_BUCKET" --server-side-encryption-configuration \
        '{"Rules": [{"ApplyServerSideEncryptionByDefault": {"SSEAlgorithm": "AES256"}}]}'
    aws s3api put-bucket-policy --bucket "$BACKUP_BUCKET" --policy "{
        \"Version\": \"2012-10-17\",
        \"Statement\": [{\"Sid\": \"HTTPSOnly\", \"Effect\": \"Deny\", \"Principal\": \"*\", \"Action\": \"s3:*\",
            \"Resource\": [\"arn:aws:s3:::$BACKUP_BUCKET\", \"arn:aws:s3:::$BACKUP_BUCKET/*\"],
            \"Condition\": {\"Bool\": {\"aws:SecureTransport\": \"false\"}}}]
    }"
    # Where two rules match, S3 uses the shorter: pre-deploy dumps go at 14 days.
    aws s3api put-bucket-lifecycle-configuration --bucket "$BACKUP_BUCKET" --lifecycle-configuration "{
        \"Rules\": [
            {\"ID\": \"dumps-35-days\", \"Status\": \"Enabled\", \"Filter\": {\"Prefix\": \"$THREEDEN_ENV/db/\"},
             \"Expiration\": {\"Days\": 35}},
            {\"ID\": \"predeploy-14-days\", \"Status\": \"Enabled\", \"Filter\": {\"Prefix\": \"$THREEDEN_ENV/db/predeploy/\"},
             \"Expiration\": {\"Days\": 14}},
            {\"ID\": \"unfinished-uploads\", \"Status\": \"Enabled\", \"Filter\": {\"Prefix\": \"\"},
             \"AbortIncompleteMultipartUpload\": {\"DaysAfterInitiation\": 7}}
        ]
    }"
    aws s3api put-bucket-tagging --bucket "$BACKUP_BUCKET" --tagging 'TagSet=[{Key=Project,Value=threeden}]'
    echo "Made bucket $BACKUP_BUCKET: private, encrypted, HTTPS only, dumps kept 35 days."
fi

if [[ " ${MISSING[*]} " == *" budget "* ]]; then
    aws budgets create-budget --account-id "$ACCOUNT" --budget "{
        \"BudgetName\": \"$BUDGET_NAME\",
        \"BudgetLimit\": {\"Amount\": \"$BUDGET_USD\", \"Unit\": \"USD\"},
        \"TimeUnit\": \"MONTHLY\", \"BudgetType\": \"COST\"
    }" --notifications-with-subscribers "[
        {\"Notification\": {\"NotificationType\": \"ACTUAL\", \"ComparisonOperator\": \"GREATER_THAN\",
                            \"Threshold\": 80, \"ThresholdType\": \"PERCENTAGE\"},
         \"Subscribers\": [{\"SubscriptionType\": \"EMAIL\", \"Address\": \"$BUDGET_EMAIL\"}]},
        {\"Notification\": {\"NotificationType\": \"FORECASTED\", \"ComparisonOperator\": \"GREATER_THAN\",
                            \"Threshold\": 100, \"ThresholdType\": \"PERCENTAGE\"},
         \"Subscribers\": [{\"SubscriptionType\": \"EMAIL\", \"Address\": \"$BUDGET_EMAIL\"}]}
    ]"
    echo "Made budget $BUDGET_NAME: \$$BUDGET_USD a month, alerts by email."
fi

echo "Done. Next: ./make_secrets.sh $ENV_NAME"
