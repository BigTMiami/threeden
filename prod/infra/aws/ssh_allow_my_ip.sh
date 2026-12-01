#!/usr/bin/env bash
# Points the security group's SSH rule at this Mac's current public address
# (and only that one). Run it when SSH stops answering because your address
# changed, or from the laptop somewhere else.
#
#   ./ssh_allow_my_ip.sh testing

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
need aws curl

group="$(security_group_id)"
[[ -n "$group" ]] || die "No security group $SECURITY_GROUP. Run ./aws_groundwork.sh $ENV_NAME first."
allow_ssh_from_my_ip "$group"
