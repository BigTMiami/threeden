# shellcheck shell=bash
# Step 04 (on the server, as root): AWS CLI v2, from AWS (Ubuntu's is v1),
# for the secrets (Parameter Store) and backups (S3). It uses the instance's
# role through IMDSv2: no keys on the server.
set -euo pipefail

if ! /usr/local/bin/aws --version >/dev/null 2>&1; then
    work="$(mktemp -d)"
    curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-$(uname -m).zip" -o "$work/awscli.zip"
    unzip -q "$work/awscli.zip" -d "$work"
    "$work/aws/install" --update
    rm -rf "$work"
fi
/usr/local/bin/aws --version
# The role works: who am I?
/usr/local/bin/aws sts get-caller-identity --query Arn --output text
