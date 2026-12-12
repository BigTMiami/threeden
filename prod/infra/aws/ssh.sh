#!/usr/bin/env bash
# A shell on the server, or one command there.
#
#   ./ssh.sh testing                  a shell (as ubuntu; sudo for the rest)
#   ./ssh.sh testing make-account     make an account (asks for each field,
#                                     the password hidden): the first one,
#                                     since sign-up needs an invite link
#   ./ssh.sh testing make-admin <username>   make them a site admin (the admin
#                                     site, docs/dev_plan_admin.md); also
#                                     --remove <username>, or --list
#   ./ssh.sh testing logs [service]   follow the containers' logs (api, web, db)
#   ./ssh.sh testing -- <command>     any command, e.g. -- sudo threeden-compose ps

set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"

load_env "${1:-}"
shift
need aws ssh

find_instance
case "${1:-}" in
    "") remote "$(remote_host)" ;;
    make-account) remote -t "$(remote_host)" sudo threeden-compose exec api python -m app.tools.make_account ;;
    make-admin)
        shift
        [[ $# -ge 1 ]] || die "Say who: ./ssh.sh $ENV_NAME make-admin <username> (or --list)."
        remote "$(remote_host)" sudo threeden-compose exec -T api python -m app.tools.make_admin "$@"
        ;;
    logs) remote -t "$(remote_host)" sudo threeden-compose logs -f --tail 100 "${2:-}" ;;
    --)
        shift
        remote "$(remote_host)" "$@"
        ;;
    *) die "Unknown: $1. Try: make-account, make-admin, logs, or -- <command>." ;;
esac
