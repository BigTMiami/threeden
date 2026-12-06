#!/usr/bin/env bash
# Email for the server: Amazon SES sending as threeden.com (step 9.6,
# docs/dev_plan_notifications.md, "Email on the testing server"). Safe to
# run again: what exists is left as it is.
#
#   ./ses_setup.sh testing --check   say what's there and what's missing; change nothing
#   ./ses_setup.sh testing           make what's missing (asks first)
#
# What it makes, from env/testing.env:
#   1. MAIL_DOMAIN (threeden.com) as an SES sending domain, with Easy DKIM
#      (2048-bit keys that AWS keeps and rotates).
#   2. Its three DKIM records in Route 53, so inboxes can check our emails
#      really came from us.
#   3. The MAIL FROM domain MAIL_FROM_DOMAIN (mail.threeden.com), with its MX
#      record (bounces go back to SES) and SPF record (SES may send for it).
#   4. DMARC: _dmarc.MAIL_DOMAIN, "p=none" (inboxes just report for now).
#   5. IAM user SES_USER, which may only send email as MAIL_DOMAIN.
#   6. Its SMTP password, made from a new access key, saved in Parameter
#      Store as SSM_PATH/SMTP_USERNAME and SSM_PATH/SMTP_PASSWORD. It's never
#      shown or written to disk; deploys pass it to the worker.
#
# Already account-wide, so only checked: SES production access (sending to
# anyone), and the suppression list for bounces and complaints.
#
# It never deletes or changes anything that already exists.

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
CHECK=false
[[ "${2:-}" == --check ]] && CHECK=true
need aws jq python3

[[ -n "${MAIL_DOMAIN:-}" && -n "${MAIL_FROM_DOMAIN:-}" && -n "${SES_USER:-}" ]] \
    || die "env/$ENV_NAME.env needs MAIL_DOMAIN, MAIL_FROM_DOMAIN and SES_USER."

ACCOUNT="$(aws sts get-caller-identity --query Account --output text)"
IDENTITY_ARN="arn:aws:ses:$AWS_REGION:$ACCOUNT:identity/$MAIL_DOMAIN"
MX_VALUE="10 feedback-smtp.$AWS_REGION.amazonses.com"
SPF_VALUE='"v=spf1 include:amazonses.com ~all"'
DMARC_VALUE='"v=DMARC1; p=none;"'
MISSING=()

note() { printf '  %-14s %s\n' "$1" "$2"; }

ZONE_ID="$(aws route53 list-hosted-zones-by-name --dns-name "$MAIL_DOMAIN" \
    --query "HostedZones[?Name=='$MAIL_DOMAIN.'].Id" --output text | sed 's|/hostedzone/||')"
[[ -n "$ZONE_ID" && "$ZONE_ID" != None ]] || die "No Route 53 hosted zone for $MAIL_DOMAIN."

# ─── Look ──────────────────────────────────────────────────────────────────

identity_json() {
    aws sesv2 get-email-identity --email-identity "$MAIL_DOMAIN" --output json 2>/dev/null
}
# record_value NAME TYPE: the record's values, one per line (empty if none).
record_value() {
    aws route53 list-resource-record-sets --hosted-zone-id "$ZONE_ID" \
        --query "ResourceRecordSets[?Name=='$1.' && Type=='$2'].ResourceRecords[].Value" --output text
}
user_exists() {
    aws iam get-user --user-name "$SES_USER" >/dev/null 2>&1
}
policy_exists() {
    aws iam get-user-policy --user-name "$SES_USER" --policy-name send-email >/dev/null 2>&1
}
parameter_exists() {
    aws ssm get-parameter --name "$SSM_PATH/$1" >/dev/null 2>&1
}

echo "Account $ACCOUNT, $AWS_REGION, environment '$ENV_NAME', domain $MAIL_DOMAIN:"

# shellcheck disable=SC2016  # the backticks are JMESPath's, not the shell's
read -r production suppressed < <(aws sesv2 get-account \
    --query '[ProductionAccessEnabled, join(`,`, SuppressionAttributes.SuppressedReasons)]' --output text)
if [[ "$production" == True ]]; then note "SES" "can send to anyone (production access)"; else
    note "SES" "still in the sandbox: ask AWS for production access in the SES console first"
    die "Can't go on until SES has production access."
fi
note "suppression" "${suppressed:-none} (account-wide)"

IDENTITY="$(identity_json || true)"
DKIM_TOKENS=()
if [[ -n "$IDENTITY" ]]; then
    note "domain" "$MAIL_DOMAIN: there, DKIM $(jq -r '.DkimAttributes.Status' <<<"$IDENTITY"), verified $(jq -r '.VerifiedForSendingStatus' <<<"$IDENTITY")"
    while read -r token; do DKIM_TOKENS+=("$token"); done < <(jq -r '.DkimAttributes.Tokens[]' <<<"$IDENTITY")
else
    note "domain" "$MAIL_DOMAIN: missing"
    MISSING+=("domain")
fi

dkim_missing=0
for token in ${DKIM_TOKENS[@]+"${DKIM_TOKENS[@]}"}; do
    [[ "$(record_value "${token}._domainkey.$MAIL_DOMAIN" CNAME)" == "${token}.dkim.amazonses.com" ]] \
        || dkim_missing=$((dkim_missing + 1))
done
if [[ ${#DKIM_TOKENS[@]} -eq 0 ]]; then
    note "DKIM records" "missing (made after the domain)"
    MISSING+=("DKIM records")
elif [[ $dkim_missing -gt 0 ]]; then
    note "DKIM records" "$dkim_missing of 3 missing"
    MISSING+=("DKIM records")
else
    note "DKIM records" "there (3 CNAMEs)"
fi

mail_from=""
[[ -z "$IDENTITY" ]] || mail_from="$(jq -r '.MailFromAttributes.MailFromDomain // empty' <<<"$IDENTITY")"
if [[ "$mail_from" == "$MAIL_FROM_DOMAIN" ]]; then
    note "MAIL FROM" "$MAIL_FROM_DOMAIN: $(jq -r '.MailFromAttributes.MailFromDomainStatus' <<<"$IDENTITY")"
else
    note "MAIL FROM" "$MAIL_FROM_DOMAIN: missing"
    MISSING+=("MAIL FROM")
fi
if [[ "$(record_value "$MAIL_FROM_DOMAIN" MX)" == "$MX_VALUE" && "$(record_value "$MAIL_FROM_DOMAIN" TXT)" == "$SPF_VALUE" ]]; then
    note "MX and SPF" "there"
else
    note "MX and SPF" "missing"
    MISSING+=("MX and SPF")
fi
if [[ -n "$(record_value "_dmarc.$MAIL_DOMAIN" TXT)" ]]; then
    note "DMARC" "there: $(record_value "_dmarc.$MAIL_DOMAIN" TXT)"
else
    note "DMARC" "missing"
    MISSING+=("DMARC")
fi

if user_exists && policy_exists; then note "user" "$SES_USER: there, may send as $MAIL_DOMAIN"; else
    note "user" "$SES_USER: missing"
    MISSING+=("user")
fi
if parameter_exists SMTP_USERNAME && parameter_exists SMTP_PASSWORD; then
    note "password" "$SSM_PATH/SMTP_USERNAME and SMTP_PASSWORD: there"
else
    note "password" "$SSM_PATH/SMTP_USERNAME and SMTP_PASSWORD: missing"
    MISSING+=("password")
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

# upsert NAME TYPE VALUE...: one Route 53 record (TTL 1800), made or replaced.
upsert() {
    local name="$1" type="$2"
    shift 2
    local records
    records="$(printf '%s\n' "$@" | jq -R '{Value: .}' | jq -s .)"
    jq -n --arg name "$name" --arg type "$type" --argjson records "$records" \
        '{Changes: [{Action: "UPSERT", ResourceRecordSet: {Name: $name, Type: $type, TTL: 1800, ResourceRecords: $records}}]}' \
        >"$TMP/change.json"
    aws route53 change-resource-record-sets --hosted-zone-id "$ZONE_ID" \
        --change-batch "file://$TMP/change.json" >/dev/null
    echo "  record $type $name: made"
}
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# 1. The domain.
if [[ -z "$IDENTITY" ]]; then
    aws sesv2 create-email-identity --email-identity "$MAIL_DOMAIN" \
        --dkim-signing-attributes NextSigningKeyLength=RSA_2048_BIT >/dev/null
    echo "  domain $MAIL_DOMAIN: made"
    IDENTITY="$(identity_json)"
    DKIM_TOKENS=()
    while read -r token; do DKIM_TOKENS+=("$token"); done < <(jq -r '.DkimAttributes.Tokens[]' <<<"$IDENTITY")
fi

# 2. DKIM.
for token in "${DKIM_TOKENS[@]}"; do
    name="${token}._domainkey.$MAIL_DOMAIN"
    [[ "$(record_value "$name" CNAME)" == "${token}.dkim.amazonses.com" ]] \
        || upsert "$name" CNAME "${token}.dkim.amazonses.com"
done

# 3. MAIL FROM, and its records.
if [[ "$(jq -r '.MailFromAttributes.MailFromDomain // empty' <<<"$IDENTITY")" != "$MAIL_FROM_DOMAIN" ]]; then
    aws sesv2 put-email-identity-mail-from-attributes --email-identity "$MAIL_DOMAIN" \
        --mail-from-domain "$MAIL_FROM_DOMAIN" --behavior-on-mx-failure USE_DEFAULT_VALUE
    echo "  MAIL FROM $MAIL_FROM_DOMAIN: set"
fi
[[ "$(record_value "$MAIL_FROM_DOMAIN" MX)" == "$MX_VALUE" ]] || upsert "$MAIL_FROM_DOMAIN" MX "$MX_VALUE"
[[ "$(record_value "$MAIL_FROM_DOMAIN" TXT)" == "$SPF_VALUE" ]] || upsert "$MAIL_FROM_DOMAIN" TXT "$SPF_VALUE"

# 4. DMARC.
[[ -n "$(record_value "_dmarc.$MAIL_DOMAIN" TXT)" ]] || upsert "_dmarc.$MAIL_DOMAIN" TXT "$DMARC_VALUE"

# 5. The user that may only send.
if ! user_exists; then
    aws iam create-user --user-name "$SES_USER" \
        --tags Key=project,Value=threeden Key=environment,Value="$THREEDEN_ENV" >/dev/null
    echo "  user $SES_USER: made"
fi
if ! policy_exists; then
    jq -n --arg arn "$IDENTITY_ARN" '{
        Version: "2012-10-17",
        Statement: [{Sid: "SendAsTheDomainOnly", Effect: "Allow", Action: "ses:SendRawEmail", Resource: $arn}]
    }' >"$TMP/policy.json"
    aws iam put-user-policy --user-name "$SES_USER" --policy-name send-email \
        --policy-document "file://$TMP/policy.json"
    echo "  user $SES_USER: may send as $MAIL_DOMAIN, nothing else"
fi

# 6. The SMTP password: a new access key, turned into SES's SMTP password
#    (AWS's documented recipe), straight into Parameter Store. Held only in
#    this script's memory; never printed.
if ! (parameter_exists SMTP_USERNAME && parameter_exists SMTP_PASSWORD); then
    keys="$(aws iam list-access-keys --user-name "$SES_USER" --query 'length(AccessKeyMetadata)' --output text)"
    [[ "$keys" -lt 2 ]] || die "$SES_USER already has 2 access keys. Delete an unused one in IAM, then run this again."
    read -r key_id secret < <(aws iam create-access-key --user-name "$SES_USER" \
        --query 'AccessKey.[AccessKeyId, SecretAccessKey]' --output text)
    smtp_password="$(printf '%s' "$secret" | AWS_REGION="$AWS_REGION" python3 -c '
import base64, hashlib, hmac, os, sys
def sign(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256).digest()
signature = ("AWS4" + sys.stdin.read()).encode()
for part in ("11111111", os.environ["AWS_REGION"], "ses", "aws4_request", "SendRawEmail"):
    signature = sign(signature, part)
print(base64.b64encode(bytes([0x04]) + signature).decode())
')"
    unset secret
    put() {
        aws ssm put-parameter --name "$SSM_PATH/$1" --type SecureString --overwrite \
            --description "3den $ENV_NAME: $2" --value "file:///dev/stdin" >/dev/null
        echo "  $SSM_PATH/$1: made"
    }
    printf '%s' "$key_id" | put SMTP_USERNAME "SES SMTP user name ($SES_USER's access key)"
    printf '%s' "$smtp_password" | put SMTP_PASSWORD "SES SMTP password, made from $SES_USER's access key"
    unset smtp_password
fi

echo "Done. Verification usually takes a few minutes (AWS allows up to 72 hours)."
echo "Check with: ./ses_setup.sh $ENV_NAME --check"
