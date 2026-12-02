# shellcheck shell=bash
# Shared by the scripts in prod/infra/aws/ (README.md has the runbook).
# Sourced, never run. Written for macOS's bash 3.2: no associative arrays,
# no mapfile, and empty arrays expanded as ${a[@]+"${a[@]}"}.
#
#   load_env testing      the environment's settings: instances/testing.json
#                         (EC2_AFM's) and env/testing.env (ours, not secret)
#   start_log name "$@"   log to logs/, as FamilyFlask's scripts do
#   find_instance         INSTANCE_ID and HOST_IP of the running server
#   remote …              ssh to it
#   run_step NN_name      steps/NN_name.sh on the server, as root

AWS_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROD_DIR="$(cd "$AWS_DIR/../.." && pwd)"
REPO_DIR="$(cd "$PROD_DIR/.." && pwd)"

# The key pair aws_groundwork.sh makes, and a known_hosts file of our own,
# since every rebuild has a new host key (and often the same name).
THREEDEN_SSH_KEY="${THREEDEN_SSH_KEY:-$HOME/.ssh/threeden-testing.pem}"
THREEDEN_KNOWN_HOSTS="${THREEDEN_KNOWN_HOSTS:-$HOME/.ssh/known_hosts_threeden}"

# While logging (start_log), stderr goes only to the log file, so the screen
# gets the message too.
die() {
    if [[ -n "${LOG_FILE:-}" && "${LIVE:-false}" == false ]]; then
        echo "$*" >&3
    fi
    echo "$*" >&2
    exit 1
}

# ─── The environment ───────────────────────────────────────────────────────

# load_env <name>: ENV_NAME, INSTANCE_FILE, ENV_FILE, INSTANCE_NAME, SITE,
# and every value in env/<name>.env (THREEDEN_ENV, AWS_REGION, …).
load_env() {
    ENV_NAME="${1:-}"
    case "$ENV_NAME" in
        "" | -*) die "Which environment? For example: $(basename "$0") testing" ;;
    esac
    INSTANCE_FILE="$AWS_DIR/instances/$ENV_NAME.json"
    ENV_FILE="$AWS_DIR/env/$ENV_NAME.env"
    [[ -f "$INSTANCE_FILE" && -f "$ENV_FILE" ]] \
        || die "No settings for '$ENV_NAME': instances/$ENV_NAME.json and env/$ENV_NAME.env."
    set -a
    # shellcheck source=env/testing.env
    source "$ENV_FILE"
    set +a
    export AWS_REGION AWS_DEFAULT_REGION="$AWS_REGION"
    INSTANCE_NAME="$(jq -r '.Tags[] | select(.Key == "Name") | .Value' "$INSTANCE_FILE")"
    SITE="$(jq -r '.website_name' "$INSTANCE_FILE")"
    [[ -n "$INSTANCE_NAME" && "$SITE" != null ]] || die "instances/$ENV_NAME.json needs a Name tag and website_name."
}

need() {
    local tool
    for tool in "$@"; do
        command -v "$tool" >/dev/null || die "This needs $tool, which isn't installed."
    done
}

# ─── Logs ──────────────────────────────────────────────────────────────────

# start_log <name> "$@": everything goes to logs/<name>_<env>_<time>.txt,
# with "ERROR: " before each stderr line, unless --no_log. --live also shows
# it all on screen. say() always reaches the screen.
start_log() {
    local name="$1" arg
    shift
    LIVE=false
    NO_LOG=false
    LOG_FILE=""
    for arg in "$@"; do
        [[ "$arg" == --live ]] && LIVE=true
        [[ "$arg" == --no_log ]] && NO_LOG=true
    done
    exec 3>&1
    if [[ "$NO_LOG" == false ]]; then
        mkdir -p "$AWS_DIR/logs"
        LOG_FILE="$AWS_DIR/logs/${name}_${1:-none}_$(date +%Y_%m_%d__%H_%M_%S).txt"
        echo "Logging to $LOG_FILE"
        if [[ "$LIVE" == true ]]; then
            exec > >(tee -a "$LOG_FILE") 2> >(sed 's/^/ERROR: /' | tee -a "$LOG_FILE" >&2)
        else
            exec >>"$LOG_FILE" 2> >(sed 's/^/ERROR: /' >>"$LOG_FILE")
        fi
    fi
}

# A line for the screen (and the log).
say() {
    if [[ -n "${LOG_FILE:-}" && "${LIVE:-false}" == false ]]; then
        echo "$*" >&3
    fi
    echo "$*"
}

# ─── The server ────────────────────────────────────────────────────────────

# find_instance: INSTANCE_ID and HOST_IP of the one running instance with
# this environment's Name tag.
find_instance() {
    local found
    found="$(aws ec2 describe-instances \
        --filters "Name=tag:Name,Values=$INSTANCE_NAME" Name=instance-state-name,Values=running \
        --query 'Reservations[].Instances[].[InstanceId,PublicIpAddress]' --output text)"
    [[ -n "$found" ]] || die "No running instance named '$INSTANCE_NAME'. Make one: uv run create_ec2 instances/$ENV_NAME.json"
    [[ "$(echo "$found" | wc -l | tr -d ' ')" == 1 ]] || die "More than one running instance named '$INSTANCE_NAME':
$found"
    # shellcheck disable=SC2034  # INSTANCE_ID: for the scripts that source this
    read -r INSTANCE_ID HOST_IP <<<"$found"
}

ssh_options() {
    SSH_OPTS=(
        -i "$THREEDEN_SSH_KEY" -o IdentitiesOnly=yes
        -o UserKnownHostsFile="$THREEDEN_KNOWN_HOSTS" -o StrictHostKeyChecking=accept-new
        -o ConnectTimeout=10 -o ServerAliveInterval=30
    )
}

# remote [ssh options] <command>: run on the server as SSH_USER (ubuntu).
remote() {
    ssh_options
    # shellcheck disable=SC2029  # the command is built here on purpose
    ssh "${SSH_OPTS[@]}" "$@"
}

remote_host() {
    echo "$SSH_USER@$HOST_IP"
}

# forget_host_keys: a new instance has a new host key, under the same IP
# (sometimes) and the same name (always).
forget_host_keys() {
    touch "$THREEDEN_KNOWN_HOSTS"
    ssh-keygen -R "$HOST_IP" -f "$THREEDEN_KNOWN_HOSTS" >/dev/null 2>&1 || true
    ssh-keygen -R "$SITE" -f "$THREEDEN_KNOWN_HOSTS" >/dev/null 2>&1 || true
    rm -f "$THREEDEN_KNOWN_HOSTS.old"
}

# wait_for_ssh: a new instance takes a minute or two to answer.
wait_for_ssh() {
    local tries=0
    until remote -o BatchMode=yes "$(remote_host)" true 2>/dev/null; do
        tries=$((tries + 1))
        [[ $tries -lt 30 ]] || die "No SSH answer from $HOST_IP after 5 minutes. Is port 22 open to you? ./ssh_allow_my_ip.sh $ENV_NAME"
        sleep 10
    done
}

# What to do after a failed step, for setup_instance.sh. deploy.sh has its own.
step_failed_hint() {
    say "Once it's fixed: ./setup_instance.sh $ENV_NAME${RESUME_OPTIONS:-} --from ${1%%_*}"
}

# run_step <name> [NAME=value …]: steps/<name>.sh on the server, as root,
# with THREEDEN_ENV and these values in its environment. Stops everything on
# failure, saying what to do about it (step_failed_hint).
run_step() {
    local step="$1" command="sudo env" pair
    shift
    for pair in "THREEDEN_ENV=$THREEDEN_ENV" "$@"; do
        command+=" $(printf '%q' "$pair")"
    done
    # Run as a file with stdin closed: fed through stdin (bash -s), a command
    # that reads stdin (docker compose run) would swallow the rest of the step.
    command+=" bash /tmp/threeden-setup/steps/$step.sh"
    say "── $step"
    # The step's stderr is kept apart, then logged after its output, so that a
    # failure's message is in the right place and can be shown on screen.
    local errors status=0
    errors="$(mktemp "${TMPDIR:-/tmp}/threeden-step.XXXXXX")"
    remote "$(remote_host)" "$command" </dev/null 2>"$errors" || status=$?
    cat "$errors" >&2
    if [[ $status -ne 0 ]]; then
        say "FAILED at step $step${LOG_FILE:+ (the log: $LOG_FILE)}. Its last messages:"
        tail -n 5 "$errors" | sed 's/^/    /' | while IFS= read -r line; do say "$line"; done
        rm -f "$errors"
        step_failed_hint "$step"
        exit 1
    fi
    rm -f "$errors"
}

# The release being sent: "<version>-<short sha>" of what's committed (HEAD).
release_name() {
    local version
    version="$(git -C "$REPO_DIR" show HEAD:prod/shared/version.json | jq -r .version)"
    echo "$version-$(git -C "$REPO_DIR" rev-parse --short HEAD)"
}

committed_version() {
    git -C "$REPO_DIR" show HEAD:prod/shared/version.json | jq -r .version
}

# send_release: `git archive` of prod/ at HEAD, to /tmp/threeden-release.tar
# on the server (steps/07_release.sh unpacks it). Nothing uncommitted or
# git-ignored goes.
send_release() {
    git -C "$REPO_DIR" archive --format=tar HEAD prod \
        | remote "$(remote_host)" "cat > /tmp/threeden-release.tar"
}

# send_setup_files: server/, steps/ and the env file, to /tmp/threeden-setup.
send_setup_files() {
    tar -C "$AWS_DIR" -czf - server steps "env/$ENV_NAME.env" \
        | remote "$(remote_host)" "rm -rf /tmp/threeden-setup && mkdir -p /tmp/threeden-setup && tar -xzf - -C /tmp/threeden-setup"
}

# ─── Security group ────────────────────────────────────────────────────────

security_group_id() {
    aws ec2 describe-security-groups --filters "Name=group-name,Values=$SECURITY_GROUP" \
        --query 'SecurityGroups[0].GroupId' --output text 2>/dev/null | grep -v '^None$' || true
}

my_ip() {
    curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]'
}

# allow_ssh_from_my_ip <group id>: port 22 from this Mac's address only,
# replacing whatever address it allowed before.
allow_ssh_from_my_ip() {
    local group="$1" ip old
    ip="$(my_ip)"
    [[ "$ip" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || die "Couldn't find this Mac's public address (got '$ip')."
    # shellcheck disable=SC2016  # `22` is JMESPath's, not the shell's
    old="$(aws ec2 describe-security-groups --group-ids "$group" \
        --query 'SecurityGroups[0].IpPermissions[?FromPort==`22`].IpRanges[].CidrIp' --output text)"
    if [[ "$old" == "$ip/32" ]]; then
        say "SSH: already allowed from $ip only."
        return
    fi
    local cidr
    for cidr in $old; do
        aws ec2 revoke-security-group-ingress --group-id "$group" --protocol tcp --port 22 --cidr "$cidr" >/dev/null
    done
    aws ec2 authorize-security-group-ingress --group-id "$group" --ip-permissions \
        "[{\"IpProtocol\":\"tcp\",\"FromPort\":22,\"ToPort\":22,\"IpRanges\":[{\"CidrIp\":\"$ip/32\",\"Description\":\"ssh_allow_my_ip.sh $(date +%Y-%m-%d)\"}]}]" >/dev/null
    say "SSH: allowed from $ip only${old:+ (was: $old)}."
}
