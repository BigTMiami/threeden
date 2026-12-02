#!/usr/bin/env bash
# Your committed code → the running site. See README.md, "Updating it".
#
#   ./deploy.sh testing [--allow-dirty] [--skip-ci] [--live] [--no_log]
#   ./deploy.sh testing --rollback [--live] [--no_log]
#
#   --allow-dirty  deploy even with uncommitted changes (they aren't sent)
#   --skip-ci      don't wait for GitHub's checks to have passed
#   --rollback     go back to the release before. Doesn't undo migrations
#   --live         show everything on screen, not just the step names
#   --no_log       no log file (logs/deploy_<env>_<time>.txt by default)
#
# The steps, on the server (steps/deploy_*.sh):
#   1 build      unpack and build; the site keeps running
#   2 migrate    a backup (testing/db/predeploy/ in S3), then the migrations
#   3 switch     start the new release; the API is down for a few seconds
#   12 check     HTTPS, the version, HSTS, and no server keys from inside
#   4 tidy       keep the last 3 releases

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

start_log deploy "$@"
load_env "${1:-}"
shift
need aws git jq ssh curl

ALLOW_DIRTY=0
SKIP_CI=0
ROLLBACK=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --allow-dirty) ALLOW_DIRTY=1 ;;
        --skip-ci) SKIP_CI=1 ;;
        --rollback) ROLLBACK=1 ;;
        --live | --no_log) ;;
        *) die "Unknown option: $1" ;;
    esac
    shift
done

# What run_step says after a failure (instead of setup's "--from").
step_failed_hint() {
    case "$1" in
        deploy_1_build) say "The site is still running the old release. Once it's fixed, deploy again." ;;
        deploy_2_migrate) say "The site is still running the old release, but some migrations may have run. Once it's fixed, deploy again." ;;
        deploy_rollback) say "Look at it with ./status.sh $ENV_NAME and ./ssh.sh $ENV_NAME logs api" ;;
        deploy_4_tidy) say "The new release is running; only the tidying failed." ;;
        *)
            if [[ $ROLLBACK == 1 ]]; then
                say "Look at it with ./status.sh $ENV_NAME and ./ssh.sh $ENV_NAME logs api"
            else
                say "The site has switched to $RELEASE. To go back: ./deploy.sh $ENV_NAME --rollback"
            fi
            ;;
    esac
}

# The site, as a visitor sees it, has this version.
check_from_here() {
    local health
    health="$(curl -fsS --max-time 15 "https://$SITE/api/health")" \
        || die "The site doesn't answer from here: https://$SITE/api/health"
    say "From this Mac: https://$SITE/api/health → $health"
    [[ "$(jq -r .version <<<"$health")" == "$1" ]] || die "That isn't version $1."
}

reach_server() {
    find_instance
    remote -o BatchMode=yes "$(remote_host)" true </dev/null \
        || die "No SSH answer from $HOST_IP. If your address changed: ./ssh_allow_my_ip.sh $ENV_NAME"
}

started=$(date +%s)

# ─── Going back ────────────────────────────────────────────────────────────

if [[ $ROLLBACK == 1 ]]; then
    reach_server
    send_setup_files
    found="$(remote "$(remote_host)" "sudo bash /tmp/threeden-setup/steps/deploy_previous.sh" </dev/null)" \
        || die "Can't roll back: $found"
    RELEASE="$(head -n 1 <<<"$found")"
    migrations="$(tail -n +2 <<<"$found")"
    say "Rolling $SITE back to $RELEASE."
    if [[ -n "$migrations" ]]; then
        say "WARNING: the release being left has migrations that $RELEASE doesn't. They stay:"
        while IFS= read -r migration; do say "    $migration"; done <<<"$migrations"
    fi
    version="${RELEASE%-*}"
    run_step deploy_rollback "RELEASE=$RELEASE"
    run_step 12_check "EXPECTED_VERSION=$version"
    check_from_here "$version"
    say "Rolled back in $(($(date +%s) - started)) seconds."
    exit 0
fi

# ─── Checks on this Mac ────────────────────────────────────────────────────

head_sha="$(git -C "$REPO_DIR" rev-parse HEAD)"
short_sha="$(git -C "$REPO_DIR" rev-parse --short HEAD)"

changes="$(git -C "$REPO_DIR" status --porcelain)"
if [[ -n "$changes" ]]; then
    [[ $ALLOW_DIRTY == 1 ]] || die "Not deploying: there are uncommitted changes. Commit them, or use --allow-dirty (they won't be sent):
$changes"
    say "Note: there are uncommitted changes. They aren't sent: only what's committed is."
fi

git -C "$REPO_DIR" fetch --quiet origin || die "Not deploying: couldn't ask GitHub what's pushed."
[[ -n "$(git -C "$REPO_DIR" branch --remotes --contains "$head_sha")" ]] \
    || die "Not deploying: $short_sha isn't pushed to GitHub. Run: git push"

if [[ $SKIP_CI == 1 ]]; then
    say "Note: not looking at GitHub's checks (--skip-ci)."
else
    need gh
    runs="$(cd "$REPO_DIR" && gh run list --commit "$head_sha" --workflow prod-checks.yml --limit 1 --json status,conclusion)" \
        || die "Not deploying: couldn't ask GitHub about its checks (gh). --skip-ci goes ahead without them."
    ci="$(jq -r 'if length == 0 then "none" elif .[0].status != "completed" then "running" else .[0].conclusion end' <<<"$runs")"
    case "$ci" in
        success) say "GitHub's checks passed for $short_sha." ;;
        running) die "Not deploying: GitHub's checks are still running for $short_sha. Wait, or use --skip-ci." ;;
        none) die "Not deploying: GitHub has no checks for $short_sha. Use --skip-ci to go ahead without them." ;;
        *) die "Not deploying: GitHub's checks didn't pass for $short_sha ($ci). Fix that, or use --skip-ci." ;;
    esac
fi

# ─── Deploy ────────────────────────────────────────────────────────────────

reach_server
RELEASE="$(release_name)"
version="$(committed_version)"
say "Deploying $RELEASE to $SITE ($INSTANCE_ID, $HOST_IP)."
send_setup_files
send_release
run_step deploy_1_build "RELEASE=$RELEASE"
run_step deploy_2_migrate "RELEASE=$RELEASE"
run_step deploy_3_switch "RELEASE=$RELEASE"
run_step 12_check "EXPECTED_VERSION=$version"
run_step deploy_4_tidy
check_from_here "$version"
say "Deployed $RELEASE in $(($(date +%s) - started)) seconds."
