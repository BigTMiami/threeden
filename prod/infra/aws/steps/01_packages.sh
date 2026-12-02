# shellcheck shell=bash
# Step 01 (on the server, as root): wait for first boot to finish, bring the
# system up to date, and add the few tools the other steps use.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
APT=(apt-get -q -y -o DPkg::Lock::Timeout=600 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold)

cloud-init status --wait >/dev/null || true

# Ubuntu's mirrors can list a new package a little before they all have its
# file (404), so a failure gets a fresh list and another try.
# jq: reading JSON; dnsutils: dig (step 09 waits for DNS); unzip: the AWS CLI.
packages() {
    "${APT[@]}" update \
        && "${APT[@]}" upgrade \
        && "${APT[@]}" install ca-certificates curl jq dnsutils unzip
}
tries=5
for try in $(seq 1 "$tries"); do
    packages && break
    [[ $try == "$tries" ]] && { echo "apt failed $tries times: see its messages above." >&2; exit 1; }
    echo "apt failed (try $try of $tries). Trying again in a minute." >&2
    sleep 60
done
hostnamectl set-hostname "threeden-$THREEDEN_ENV"
timedatectl set-timezone UTC
echo "Packages up to date; hostname threeden-$THREEDEN_ENV."
