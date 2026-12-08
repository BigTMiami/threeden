#!/usr/bin/env bash
# Storage for the group's files on the server: an S3 bucket, and a user whose
# key can reach only that bucket (step 15.3, docs/dev_plan_files.md, "Making
# the bucket"). Safe to run again.
#
#   ./files_setup.sh testing --check   say what's there and what's missing; change nothing
#   ./files_setup.sh testing           make what's missing (asks first)
#
# What it makes, from env/testing.env:
#   1. Bucket FILES_BUCKET:
#        - public access blocked, and per-file permissions (ACLs) off;
#        - encrypted (SSE-S3), HTTPS only;
#        - versioning on, with old versions deleted after 30 days and
#          unfinished uploads after a day (the 30-day "undo");
#        - CORS: browsers on https://SITE_ADDRESS may upload and download;
#        - tagged Project=threeden.
#   2. IAM user FILES_USER, which may only add, read and delete files under
#      FILES_PREFIX in that bucket (and list there). It can't delete the old
#      versions that versioning keeps.
#   3. Its access key, saved in Parameter Store as
#      SSM_PATH/FILES_ACCESS_KEY_ID and SSM_PATH/FILES_SECRET_ACCESS_KEY. It's
#      never shown or written to disk; deploys pass it to the API.
#
# It never deletes anything. A bucket setting that differs from the list
# above is set again (only this script sets them).

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
CHECK=false
[[ "${2:-}" == --check ]] && CHECK=true
[[ $# -le 2 ]] || die "Unknown option: $3"
need aws jq

[[ -n "${FILES_BUCKET:-}" && -n "${FILES_PREFIX:-}" && -n "${FILES_USER:-}" && -n "${SITE_ADDRESS:-}" ]] \
    || die "env/$ENV_NAME.env needs FILES_BUCKET, FILES_PREFIX, FILES_USER and SITE_ADDRESS."
[[ "$FILES_PREFIX" == */ ]] || die "FILES_PREFIX should end with a slash, like testing/."

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
SITE="https://$SITE_ADDRESS"
MISSING=()
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

note() { printf '  %-14s %s\n' "$1" "$2"; }

# ─── What each setting should be ──────────────────────────────────────────

jq -n '{BlockPublicAcls: true, IgnorePublicAcls: true, BlockPublicPolicy: true, RestrictPublicBuckets: true}' \
    >"$TMP/public.json"
jq -n '{Rules: [{ApplyServerSideEncryptionByDefault: {SSEAlgorithm: "AES256"}, BucketKeyEnabled: true}]}' \
    >"$TMP/encryption.json"
jq -n --arg bucket "$FILES_BUCKET" '{
    Version: "2012-10-17",
    Statement: [{Sid: "HTTPSOnly", Effect: "Deny", Principal: "*", Action: "s3:*",
        Resource: ["arn:aws:s3:::\($bucket)", "arn:aws:s3:::\($bucket)/*"],
        Condition: {Bool: {"aws:SecureTransport": "false"}}}]
}' >"$TMP/bucket_policy.json"
jq -n '{Rules: [
    {ID: "old-versions-30-days", Status: "Enabled", Filter: {Prefix: ""},
     NoncurrentVersionExpiration: {NoncurrentDays: 30},
     Expiration: {ExpiredObjectDeleteMarker: true}},
    {ID: "unfinished-uploads-1-day", Status: "Enabled", Filter: {Prefix: ""},
     AbortIncompleteMultipartUpload: {DaysAfterInitiation: 1}}
]}' >"$TMP/lifecycle.json"
jq -n --arg site "$SITE" '{CORSRules: [{
    AllowedOrigins: [$site], AllowedMethods: ["GET", "HEAD", "PUT", "POST"],
    AllowedHeaders: ["*"], ExposeHeaders: ["ETag"], MaxAgeSeconds: 3600
}]}' >"$TMP/cors.json"
jq -n --arg bucket "$FILES_BUCKET" --arg prefix "$FILES_PREFIX" '{
    Version: "2012-10-17",
    Statement: [
        {Sid: "Files", Effect: "Allow", Action: ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"],
         Resource: "arn:aws:s3:::\($bucket)/\($prefix)*"},
        {Sid: "List", Effect: "Allow", Action: "s3:ListBucket",
         Resource: "arn:aws:s3:::\($bucket)",
         Condition: {StringLike: {"s3:prefix": ["\($prefix)*"]}}}
    ]
}' >"$TMP/user_policy.json"

# ─── Look ──────────────────────────────────────────────────────────────────

# same FILE: reads JSON on stdin; true if it matches FILE (key order ignored).
same() { [[ "$(jq -S . 2>/dev/null)" == "$(jq -S . "$1")" ]]; }

bucket_state() {
    local out
    if out="$(aws s3api head-bucket --bucket "$FILES_BUCKET" 2>&1)"; then echo mine
    elif [[ "$out" == *"(404)"* ]]; then echo missing
    elif [[ "$out" == *"(403)"* ]]; then echo taken
    else die "Couldn't look for the bucket: $out"
    fi
}
public_ok() {
    aws s3api get-public-access-block --bucket "$FILES_BUCKET" \
        --query PublicAccessBlockConfiguration --output json 2>/dev/null | same "$TMP/public.json"
}
ownership_ok() {
    [[ "$(aws s3api get-bucket-ownership-controls --bucket "$FILES_BUCKET" \
        --query 'OwnershipControls.Rules[0].ObjectOwnership' --output text 2>/dev/null)" == BucketOwnerEnforced ]]
}
encryption_ok() {
    # Only the parts we set: AWS adds its own (such as BlockedEncryptionTypes).
    aws s3api get-bucket-encryption --bucket "$FILES_BUCKET" --output json \
        --query 'ServerSideEncryptionConfiguration.{Rules: Rules[].{ApplyServerSideEncryptionByDefault: ApplyServerSideEncryptionByDefault, BucketKeyEnabled: BucketKeyEnabled}}' \
        2>/dev/null | same "$TMP/encryption.json"
}
policy_ok() {
    aws s3api get-bucket-policy --bucket "$FILES_BUCKET" --query Policy --output text 2>/dev/null \
        | same "$TMP/bucket_policy.json"
}
versioning_ok() {
    [[ "$(aws s3api get-bucket-versioning --bucket "$FILES_BUCKET" --query Status --output text 2>/dev/null)" == Enabled ]]
}
lifecycle_ok() {
    aws s3api get-bucket-lifecycle-configuration --bucket "$FILES_BUCKET" \
        --query '{Rules: Rules}' --output json 2>/dev/null | same "$TMP/lifecycle.json"
}
cors_ok() {
    aws s3api get-bucket-cors --bucket "$FILES_BUCKET" --output json 2>/dev/null | same "$TMP/cors.json"
}
tag_ok() {
    [[ "$(aws s3api get-bucket-tagging --bucket "$FILES_BUCKET" \
        --query "TagSet[?Key=='Project'].Value" --output text 2>/dev/null)" == threeden ]]
}
user_exists() {
    aws iam get-user --user-name "$FILES_USER" >/dev/null 2>&1
}
user_policy_ok() {
    aws iam get-user-policy --user-name "$FILES_USER" --policy-name files \
        --query PolicyDocument --output json 2>/dev/null | same "$TMP/user_policy.json"
}
parameter_exists() {
    aws ssm get-parameter --name "$SSM_PATH/$1" >/dev/null 2>&1
}

echo "Account $ACCOUNT, $AWS_REGION, environment '$ENV_NAME', bucket $FILES_BUCKET:"

STATE="$(bucket_state)"
case "$STATE" in
    taken) die "The name $FILES_BUCKET belongs to another AWS account. Pick another FILES_BUCKET in env/$ENV_NAME.env." ;;
    missing)
        note "bucket" "$FILES_BUCKET: missing"
        MISSING+=(bucket)
        ;;
    mine) note "bucket" "$FILES_BUCKET: there" ;;
esac

# check NAME TEST WHAT: one bucket setting (all missing if there's no bucket).
check() {
    if [[ "$STATE" == mine ]] && "$2"; then note "$1" "$3"; else
        note "$1" "missing or different (should be: $3)"
        MISSING+=("$1")
    fi
}
check "public access" public_ok "all blocked"
check "ownership" ownership_ok "bucket owner only (ACLs off)"
check "encryption" encryption_ok "SSE-S3"
check "HTTPS only" policy_ok "plain HTTP refused"
check "versioning" versioning_ok "on"
check "lifecycle" lifecycle_ok "old versions gone after 30 days, unfinished uploads after 1"
check "CORS" cors_ok "uploads and downloads from $SITE"
check "tag" tag_ok "Project=threeden"

if user_exists; then note "user" "$FILES_USER: there"; else
    note "user" "$FILES_USER: missing"
    MISSING+=(user)
fi
if user_exists && user_policy_ok; then note "permissions" "only ${FILES_PREFIX}* in $FILES_BUCKET"; else
    note "permissions" "missing or different"
    MISSING+=(permissions)
fi
if parameter_exists FILES_ACCESS_KEY_ID && parameter_exists FILES_SECRET_ACCESS_KEY; then
    note "key" "$SSM_PATH/FILES_ACCESS_KEY_ID and FILES_SECRET_ACCESS_KEY: there"
else
    note "key" "$SSM_PATH/FILES_ACCESS_KEY_ID and FILES_SECRET_ACCESS_KEY: missing"
    MISSING+=(key)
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

# 1. The bucket and its settings.
if [[ "$STATE" == missing ]]; then
    # us-east-1 takes no LocationConstraint.
    if [[ "$AWS_REGION" == us-east-1 ]]; then
        aws s3api create-bucket --bucket "$FILES_BUCKET" >/dev/null
    else
        aws s3api create-bucket --bucket "$FILES_BUCKET" \
            --create-bucket-configuration "LocationConstraint=$AWS_REGION" >/dev/null
    fi
    echo "  bucket $FILES_BUCKET: made"
fi
public_ok || {
    aws s3api put-public-access-block --bucket "$FILES_BUCKET" \
        --public-access-block-configuration "file://$TMP/public.json"
    echo "  public access: blocked"
}
ownership_ok || {
    aws s3api put-bucket-ownership-controls --bucket "$FILES_BUCKET" \
        --ownership-controls 'Rules=[{ObjectOwnership=BucketOwnerEnforced}]'
    echo "  ownership: bucket owner only"
}
encryption_ok || {
    aws s3api put-bucket-encryption --bucket "$FILES_BUCKET" \
        --server-side-encryption-configuration "file://$TMP/encryption.json"
    echo "  encryption: SSE-S3"
}
policy_ok || {
    aws s3api put-bucket-policy --bucket "$FILES_BUCKET" --policy "file://$TMP/bucket_policy.json"
    echo "  HTTPS only: set"
}
versioning_ok || {
    aws s3api put-bucket-versioning --bucket "$FILES_BUCKET" --versioning-configuration Status=Enabled
    echo "  versioning: on"
}
lifecycle_ok || {
    aws s3api put-bucket-lifecycle-configuration --bucket "$FILES_BUCKET" \
        --lifecycle-configuration "file://$TMP/lifecycle.json" >/dev/null
    echo "  lifecycle: old versions 30 days, unfinished uploads 1 day"
}
cors_ok || {
    aws s3api put-bucket-cors --bucket "$FILES_BUCKET" --cors-configuration "file://$TMP/cors.json"
    echo "  CORS: $SITE"
}
tag_ok || {
    aws s3api put-bucket-tagging --bucket "$FILES_BUCKET" \
        --tagging "TagSet=[{Key=Project,Value=threeden},{Key=environment,Value=$THREEDEN_ENV}]"
    echo "  tag: Project=threeden"
}

# 2. The user that may only reach the files.
if ! user_exists; then
    aws iam create-user --user-name "$FILES_USER" \
        --tags Key=Project,Value=threeden Key=environment,Value="$THREEDEN_ENV" >/dev/null
    echo "  user $FILES_USER: made"
fi
user_policy_ok || {
    aws iam put-user-policy --user-name "$FILES_USER" --policy-name files \
        --policy-document "file://$TMP/user_policy.json"
    echo "  user $FILES_USER: may reach only ${FILES_PREFIX}* in $FILES_BUCKET"
}

# 3. Its key, straight into Parameter Store. Held only in this script's
#    memory; never printed.
if ! (parameter_exists FILES_ACCESS_KEY_ID && parameter_exists FILES_SECRET_ACCESS_KEY); then
    keys="$(aws iam list-access-keys --user-name "$FILES_USER" --query 'length(AccessKeyMetadata)' --output text)"
    [[ "$keys" -lt 2 ]] || die "$FILES_USER already has 2 access keys. Delete an unused one in IAM, then run this again."
    read -r key_id secret < <(aws iam create-access-key --user-name "$FILES_USER" \
        --query 'AccessKey.[AccessKeyId, SecretAccessKey]' --output text)
    put() {
        aws ssm put-parameter --name "$SSM_PATH/$1" --type SecureString --overwrite \
            --description "3den $ENV_NAME: $2" --value "file:///dev/stdin" >/dev/null
        echo "  $SSM_PATH/$1: made"
    }
    printf '%s' "$key_id" | put FILES_ACCESS_KEY_ID "access key id for the files bucket ($FILES_USER)"
    printf '%s' "$secret" | put FILES_SECRET_ACCESS_KEY "secret access key for the files bucket ($FILES_USER)"
    unset key_id secret
fi

echo "Done. Check with: ./files_setup.sh $ENV_NAME --check"
echo "The API gets the key on the next deploy."
