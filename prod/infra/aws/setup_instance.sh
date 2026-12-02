#!/usr/bin/env bash
# A fresh instance (from `uv run create_ec2 instances/<env>.json`) → the
# running site. Each step is steps/NN_*.sh, run on the server as root, and
# safe to run again; the first one that fails stops everything.
#
#   ./setup_instance.sh testing [--restore latest|<s3 key>] [--staging] [--from NN] [--live] [--no_log]
#
#   --restore latest   the newest backup's database and certificate (step 08)
#   --restore <key>    that dump, e.g. testing/db/2026-12-01T0330Z_0.8.4.dump
#   --staging          Let's Encrypt's staging service (browsers warn about
#                      its certificates), for setups expected to be thrown away
#   --from 07          start at step 07, after fixing what stopped a run
#   --live             show everything on screen, not just the step names
#   --no_log           no log file (logs/setup_<env>_<time>.txt by default)
#
# The code sent is what's committed (git archive of prod/ at HEAD), never the
# working folder. The steps:
#   01 packages  02 swap  03 docker  04 awscli  05 folders  06 secrets
#   07 release   08 restore  09 start  10 backup timer  11 unattended upgrades  12 check

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

start_log setup "$@"
load_env "${1:-}"
shift
need aws git jq ssh curl

RESTORE=""
STAGING=0
FROM=01
while [[ $# -gt 0 ]]; do
    case "$1" in
        --restore)
            RESTORE="${2:-}"
            [[ -n "$RESTORE" ]] || die "--restore needs 'latest' or an S3 key."
            shift
            ;;
        --staging) STAGING=1 ;;
        --from)
            FROM="${2:-}"
            [[ "$FROM" =~ ^[0-9][0-9]$ ]] || die "--from needs a step number, like 07."
            shift
            ;;
        --live | --no_log) ;;
        *) die "Unknown option: $1" ;;
    esac
    shift
done

# For the "carry on with --from" hint, if a step fails.
RESUME_OPTIONS=""
[[ "$STAGING" == 1 ]] && RESUME_OPTIONS+=" --staging"
[[ -n "$RESTORE" ]] && RESUME_OPTIONS+=" --restore $(printf '%q' "$RESTORE")"

STEPS=(01_packages 02_swap 03_docker 04_awscli 05_folders 06_secrets
    07_release 08_restore 09_start 10_backup_timer 11_unattended_upgrades 12_check)

started=$(date +%s)
find_instance
RELEASE="$(release_name)"
say "Setting up $INSTANCE_NAME ($INSTANCE_ID, $HOST_IP) as $SITE, release $RELEASE$([[ $STAGING == 1 ]] && echo ', staging certificates')${RESTORE:+, restoring $RESTORE}."
if [[ -n "$(git -C "$REPO_DIR" status --porcelain -- prod)" ]]; then
    say "Note: prod/ has uncommitted changes. They aren't sent: only what's committed is."
fi

# A new instance has a new host key; a run with --from is the same instance.
[[ "$FROM" == 01 ]] && forget_host_keys
wait_for_ssh
send_setup_files

for step in "${STEPS[@]}"; do
    number="${step%%_*}"
    ((10#$number >= 10#$FROM)) || continue
    [[ "$step" == 07_release ]] && send_release
    run_step "$step" "RELEASE=$RELEASE" "STAGING=$STAGING" "RESTORE=$RESTORE" "EXPECTED_VERSION=$(committed_version)"
done

# From outside, as a visitor would see it.
insecure=()
[[ "$STAGING" == 1 ]] && insecure=(-k)
health="$(curl -fsS --max-time 15 ${insecure[@]+"${insecure[@]}"} "https://$SITE/api/health")" \
    || die "The site doesn't answer from here: https://$SITE/api/health"
say "From this Mac: https://$SITE/api/health → $health"
say "Done in $((($(date +%s) - started) / 60)) minutes."
if [[ -z "$RESTORE" ]]; then
    say "A fresh database: make the first account with ./ssh.sh $ENV_NAME make-account"
fi
