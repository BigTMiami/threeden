# The testing server: runbook

Everything here runs from your Mac, in this folder (`prod/infra/aws/`). The
plan behind it is [docs/dev_plan_infrastructure.md](../../../docs/dev_plan_infrastructure.md);
this page is how to use it.

```
https://testing.threeden.com ─► EC2 t4g.small (Ubuntu 24.04, arm64)
                                 caddy :80 :443 ─► api ─► db (postgres 17)
                                 nightly pg_dump ─► S3
```

## What you need on the Mac

- The AWS CLI, signed in to the account that holds threeden.com
  (`aws sts get-caller-identity` works), region us-east-1.
- [uv](https://docs.astral.sh/uv/), for EC2_AFM (`uv run create_ec2 …`),
  pinned in `pyproject.toml`.
- `jq`, `ssh`, `curl`, `openssl` and `git`, which macOS already has.
- The GitHub CLI (`gh`), signed in: `deploy.sh` asks it whether GitHub's
  checks passed.
- `~/.ssh/threeden-testing.pem`, made by `aws_groundwork.sh`. Another path:
  `export THREEDEN_SSH_KEY=…`.

## Once (each is safe to run again)

```sh
./aws_groundwork.sh testing --check   # what's there; changes nothing
./aws_groundwork.sh testing           # the key pair, security group, role, bucket, budget
./make_secrets.sh testing             # the secrets in Parameter Store
```

## A new server

```sh
./refresh_ami.sh testing                  # the newest Ubuntu image into instances/testing.json
uv run create_ec2 instances/testing.json  # the instance, its Elastic IP, testing.threeden.com
./setup_instance.sh testing --staging     # first time: test certificates (browsers warn)
./setup_instance.sh testing --from 06     # then real ones (06: drops staging; 07 on: as before)
./ssh.sh testing make-account             # the first account (sign-up needs an invite link)
```

`setup_instance.sh` stops at the first step that fails and says which.
Fix it, then carry on with `--from NN`. Every step is safe to run again.
The log is in `logs/setup_testing_<time>.txt`; `--live` shows it all as it
goes. Lines starting `ERROR:` are what the server wrote to stderr: Docker
and apt write progress there too, so read them rather than count them.

To rebuild from a backup (the practice rebuild, step 8.17):

```sh
./backup_now.sh testing
uv run delete_ec2 instances/testing.json
./refresh_ami.sh testing && uv run create_ec2 instances/testing.json
./setup_instance.sh testing --restore latest
```

The practice rebuild (Dec 2, 2026) took 6 minutes from `delete_ec2` to the
end of setup. `delete_ec2` doesn't ask first. The new server gets a new
address, so the Mac may look for the old one for up to 5 minutes.

`--restore latest` takes the newest dump under `testing/db/`, and the
certificate Caddy had, so Let's Encrypt isn't asked again. Let's Encrypt
allows five certificates for one name a week.

## The admin site (once)

See [docs/dev_plan_admin.md](../../../docs/dev_plan_admin.md).

```sh
./admin_setup.sh testing --check   # what's there (the cost-tag look costs a cent)
./admin_setup.sh testing           # its DNS name, a read-only AWS key, cost tags
# then deploy, then:
./ssh.sh testing make-admin tony   # who may sign in at https://admin.testing.threeden.com
```

Make the DNS name before the first deploy that has the admin site. Without
it, Caddy keeps failing to get that site's certificate.

## Updating it

```sh
git push                          # then wait for GitHub's checks
./deploy.sh testing               # the committed code → the site
./deploy.sh testing --rollback    # back to the release before
```

`deploy.sh` refuses, and says why, if something isn't committed
(`--allow-dirty` goes ahead; uncommitted changes are never sent), if the
commit isn't pushed, or if GitHub's checks haven't passed for it
(`--skip-ci` goes ahead). Then, on the server:

| Step | What | If it fails |
|---|---|---|
| `deploy_1_build` | unpacks the code, puts its settings in place, fetches the secrets, builds | the old release is still running |
| `deploy_2_migrate` | a backup to `testing/db/predeploy/`, then the migrations | the old release is still running; some migrations may have run |
| `deploy_3_switch` | starts the new release (the API is down for a few seconds) | `--rollback` |
| `12_check` | HTTPS, the version, HSTS, no server keys from inside | `--rollback` |
| `deploy_4_tidy` | keeps the last 3 releases and their images | the new release is running |

A rollback takes the old release's own settings, and leaves the database as
it is. It names any migrations the old release doesn't have. To undo data
as well, restore the pre-deploy dump (`--restore <key>`, above), which loses
what people did since. The log is `logs/deploy_testing_<time>.txt`.

## Looking after it

```sh
./backup_now.sh testing             # a backup now, and a look in S3 that it arrived
./status.sh testing                 # health, version, disk, backups, certificate expiry
./ssh.sh testing                    # a shell
./ssh.sh testing logs api           # follow a container's log
./ssh.sh testing -- sudo threeden-compose ps
./ssh_allow_my_ip.sh testing        # SSH stopped answering: your address changed
```

On the server:

| What | Where |
|---|---|
| The running release | `/srv/threeden/current` → `releases/<version>-<sha>` (the last 3 kept) |
| Settings | `/srv/threeden/settings.env` (this repo's `env/testing.env`) |
| Settings and secrets together | `/srv/threeden/.env`, mode 600, from `threeden-fetch-secrets` |
| Compose, for the running release | `sudo threeden-compose ps`, `logs -f api`, `exec api …` |
| Backups | `sudo threeden-backup manual` (from the Mac: `./backup_now.sh testing`); nightly at 03:30 UTC (`systemctl list-timers`); the last 3 in `/srv/threeden/backups` |
| Security updates | automatic, with a reboot at 04:30 UTC when one needs it |

## Secrets

In Parameter Store, under `/threeden/testing/`: `POSTGRES_PASSWORD`,
`SESSION_SECRET`, `ACME_EMAIL`. Never in this repo, never printed. To change
one, `aws ssm put-parameter --name /threeden/testing/<NAME> --type SecureString
--overwrite --value file:///dev/stdin` (type it, then Ctrl-D), then deploy.
The database's own password is set when its volume is first made, so a new
`POSTGRES_PASSWORD` also needs the password changed in Postgres.

## The files

| File | What |
|---|---|
| `lib.sh` | shared: settings, logs, SSH, `run_step` |
| `instances/testing.json` | EC2_AFM's settings: t4g.small, IMDSv2, a 20 GB encrypted disk, the Elastic IP and DNS name |
| `env/testing.env` | settings that aren't secret, for these scripts and the server |
| `aws_groundwork.sh`, `make_secrets.sh` | the AWS pieces and secrets, once |
| `admin_setup.sh` | the admin site's DNS name, read-only AWS key and cost tags, once |
| `refresh_ami.sh`, `setup_instance.sh`, `steps/01–12` | a new server |
| `deploy.sh`, `steps/deploy_*` | updating it, and going back |
| `backup_now.sh`, `status.sh`, `ssh.sh`, `ssh_allow_my_ip.sh` | looking after it |
| `server/` | installed on the server: `threeden-compose`, `threeden-fetch-secrets`, `threeden-backup` and its timer |
| `logs/`, `threeden_instances.json` | written as they run; not committed |

ShellCheck checks every script: `make check-infra` from `prod/`, and in CI.
