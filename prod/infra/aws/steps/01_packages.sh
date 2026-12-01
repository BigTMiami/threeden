# shellcheck shell=bash
# Step 01 (on the server, as root): wait for first boot to finish, bring the
# system up to date, and add the few tools the other steps use.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
APT=(apt-get -q -y -o DPkg::Lock::Timeout=600 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

cloud-init status --wait >/dev/null || true
"${APT[@]}" update
"${APT[@]}" upgrade
# jq: reading JSON; dnsutils: dig (step 09 waits for DNS); unzip: the AWS CLI.
"${APT[@]}" install ca-certificates curl jq dnsutils unzip
hostnamectl set-hostname "threeden-$THREEDEN_ENV"
timedatectl set-timezone UTC
echo "Packages up to date; hostname threeden-$THREEDEN_ENV."
