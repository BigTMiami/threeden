# 3den: infrastructure plan (Cycle 8, the testing server)

Status: **draft, waiting for your OK** (written Nov 30, 2026). This is
Cycle 8 of [dev_plan_2.md](dev_plan_2.md), moved into its own document
because it has more moving parts than the other cycles. Step numbers stay
8.x.

**Done when:** `https://testing.threeden.com` serves 3den from one EC2
instance; only people with an invite link can make an account; the iPhone
app's Release build talks to it over cellular; `./deploy.sh testing`
updates it from your Mac; the whole server can be deleted and rebuilt
from the scripts plus the S3 backups, with nothing lost; and the database
can be put back as it was at any minute of the last 7 days (Phase H, on
hold since Dec 4).

Background: [infrastructure_review.md](infrastructure_review.md) (the
hosting options), [architecture.md](architecture.md) §8 and §11, and your
FamilyFlask scripts (`FamilyFlask/deployment/`), whose pattern this plan
follows.

**Who does each step:** 🧑 **You** and 🤖 **Claude**, as in dev_plan_2.md.
Claude asks before running anything that creates, changes or deletes AWS
resources or costs money. Read-only AWS calls (listing, describing) it runs
when it needs them. Progress: change ⬜ to ✅.

File paths are relative to `prod/` unless they say otherwise.

---

## Decisions (Nov 30)

| # | Question | Answer |
|---|---|---|
| 1 | Domain | **testing.threeden.com**. threeden.com is already registered in Route 53 in your AWS account |
| 2 | How code reaches the server | **`deploy.sh` run from your Mac**, like FamilyFlask's `deploy_app.sh`. No deploys from GitHub Actions; CI stays checks-only |
| 3 | Database | **Postgres in a container on the instance**, with nightly dumps to S3. *Dec 4: the pilot stays on it too, not RDS, with continuous backups by wal-g (Phase H; "Before the pilot")* |
| 4 | IMDSv2 | **Required, hop limit 1** (option A below), set in EC2_AFM's settings |
| 5 | Keeping it private | **Invite-only sign-up**: you need a group's invite link to make an account |
| – | Changes to EC2_AFM | **You add three settings** (`metadata_options`, `root_volume`, `tracking_file`), from [ec2_afm_requirements.md](ec2_afm_requirements.md) |
| – | Running EC2_AFM | Its own small uv project, `prod/infra/aws/pyproject.toml` (`uv run create_ec2 …`), kept apart from the API's `server/pyproject.toml` |

---

## What gets built

```
                      ┌──────────── EC2 t4g.small, Ubuntu 24.04 (arm64) ────────────┐
 browser / iPhone ──► │ caddy :80 :443 ──► api (uvicorn, 2 workers) ──► db (postgres 17) │
 testing.threeden.com │   └─ web files, shared/version.json                         │
 (Route 53 A record   │                                                              │
  → Elastic IP)       │ systemd timer: nightly pg_dump ──────────────────────────────┼──► S3 (backups)
                      └──────────────────────────────────────────────────────────────┘
 your Mac: create_ec2 · setup_instance.sh · deploy.sh · backup_now.sh  ──ssh (your IP only)──►
                     Parameter Store (/threeden/testing/*) ──► the server's .env
```

The same three containers as on your Mac (`compose.yaml`), with production
settings: no `--reload`, no source folder mounted in, no dev packages, real
HTTPS, and only Caddy reachable from outside.

**Monthly cost, roughly (us-east-1):**

| Item | About |
|---|---|
| t4g.small (2 vCPU, 2 GB), on-demand | $12.30 |
| 20 GB gp3 disk | $1.60 |
| Public IPv4 (the Elastic IP) | $3.65 |
| S3 backups (well under 1 GB) | under $0.10 |
| Route 53 zone for threeden.com (already paying) | $0.50 |
| Parameter Store (standard), data out under 100 GB | free |
| **Total** | **about $18** |

Step 8.10 adds an AWS Budgets alert at $30 a month, so a forgotten instance
or a runaway bill emails you.

---

## How it's run: the scripts

This follows your FamilyFlask pattern: create with EC2_AFM, set up with a
script that runs small step scripts over SSH, deploy with a second script,
log everything. With Docker the step list is much shorter: no nginx,
certbot, Redis, venv, pip or systemd units for the app.

```
prod/infra/aws/
  pyproject.toml, uv.lock  EC2_AFM, pinned to a commit (uv run create_ec2 …)
  README.md              the runbook: every command below, with examples
  lib.sh                 shared: SSH options, the key path, logging, run_step
  instances/testing.json EC2_AFM settings (AMI, t4g.small, key, security group,
                         role, Elastic IP, testing.threeden.com)
  env/testing.env        settings that aren't secret (APP_ENV, SIGNUP_MODE,
                         SITE_ADDRESS, backup bucket)
  aws_groundwork.sh      one-time, safe to re-run: key pair, security group,
                         IAM role, S3 bucket, budget alert, account defaults
  refresh_ami.sh         writes the newest Ubuntu 24.04 arm64 AMI into
                         instances/testing.json
  make_secrets.sh        creates the secrets in Parameter Store (never
                         overwrites one that exists)
  ssh_allow_my_ip.sh     points the SSH rule at your current address
  setup_instance.sh      a fresh instance → the running site
  deploy.sh              your committed code → the running site
  backup_now.sh          a backup now, from the Mac
  status.sh              health, version, disk, last backup, certificate expiry
  ssh.sh                 a shell on the server
  steps/                 one script per setup step, run on the server
    01_packages.sh  02_swap.sh  03_docker.sh  04_awscli.sh  05_folders.sh
    06_secrets.sh   07_release.sh  08_restore.sh  09_start.sh
    10_backup_timer.sh  11_unattended_upgrades.sh  12_check.sh
  server/                files copied to the server: backup.sh,
                         threeden-backup.service and .timer, fetch_secrets.sh
  logs/                  setup_testing_<time>.txt, deploy_testing_<time>.txt
                         (not committed)
```

### Commands

```sh
cd prod/infra/aws

# Once (and safe to repeat)
./aws_groundwork.sh testing
./make_secrets.sh testing

# A new server
./refresh_ami.sh testing
uv run create_ec2 instances/testing.json
./setup_instance.sh testing [--restore latest|<s3 key>] [--staging] [--from 07] [--live] [--no_log]

# Updating it
./deploy.sh testing [--allow-dirty] [--skip-ci] [--rollback] [--live] [--no_log]

# Looking after it
./status.sh testing
./backup_now.sh testing
./ssh.sh testing
./ssh_allow_my_ip.sh testing
uv run delete_ec2 instances/testing.json
```

EC2_AFM comes from `prod/infra/aws/pyproject.toml`, a uv project of its
own. It's kept out of `server/pyproject.toml`, which is the API's and goes
into its Docker image. `pyproject.toml` names a release tag (`@v0.16.0`)
and `uv.lock` pins its commit. After a new EC2_AFM release, change the tag,
then `uv lock --upgrade-package ec2-afm && uv sync`. The
`create_ec2` already on your PATH (pyenv) keeps serving FamilyFlask.

`--live`, `--no_log` and the `logs/` files with `ERROR:` in front of stderr
lines work as in FamilyFlask. `--from 07` restarts a setup at step 07 after
a fix, since every step is safe to run again.

### What's kept from FamilyFlask, and what's changed

**Kept:** EC2_AFM's settings files, Elastic IP and Route 53 record; one
small script per step; logs with `ERROR:` lines; `--restore` from S3; a site
check at the end; secrets in Parameter Store.

**Changed, from what the FamilyFlask scripts taught:**

- **Stop on the first error.** Every script runs with `set -euo pipefail`,
  and `setup_instance.sh` stops at the failing step and names it. (FamilyFlask's
  setup carried on after a failed step.)
- **Steps are files, not heredocs.** `lib.sh`'s `run_step` sends
  `steps/NN_name.sh` over SSH (`ssh … 'sudo bash -s' < step`), with the
  settings passed as variables. The steps can then be checked with
  ShellCheck (`make check-infra`, in a container, added to CI).
- **Safe to run twice.** No appending to `/etc/environment` or `.bashrc` on
  every run, no `ln -s` that fails the second time.
- **One SSH line.** The key path and options live in `lib.sh`
  (`THREEDEN_SSH_KEY`, default `~/.ssh/threeden-testing.pem`), not in each
  script.
- **The host key.** Each rebuild has a new SSH host key under the same name,
  so after `create_ec2` the scripts run `ssh-keygen -R testing.threeden.com`
  before connecting.
- **The check knows the version.** The last step compares `/api/health`'s
  `version` with `shared/version.json`, so "the site is up" also means "the
  new code is running".
- **Deploy what's committed.** `deploy.sh` sends `git archive HEAD` of
  `prod/`, not the working folder, so nothing uncommitted or ignored reaches
  the server.

### Changes to EC2_AFM (you, step 8.3)

EC2_AFM covers almost everything. Three small additions, fully specified in
[ec2_afm_requirements.md](ec2_afm_requirements.md). Without them, nothing
changes, so FamilyFlask is unaffected:

| Setting | Why |
|---|---|
| `metadata_options` (passed to AWS as `MetadataOptions`) | IMDSv2 required, hop limit 1 (below) |
| `root_volume`: `{"size_gb": 20, "volume_type": "gp3", "encrypted": true}` | The Ubuntu AMI's root disk is **8 GB**, too small for Docker images, three releases and backups. Also FamilyFlask audit item 22 (unencrypted disk) |
| `tracking_file` (and `EC2_AFM_TRACKING_FILE`) | EC2_AFM writes `familyflask_instances.json` in the current folder. Here it's `threeden_instances.json` |

The tracking file holds IP addresses and is git-ignored either way, since
architecture.md §8 plans for the repo to be public.

---

## The server

- **OS:** Ubuntu 24.04 LTS, arm64, as in FamilyFlask. The AMI comes from
  Canonical's public Parameter Store entry
  (`/aws/service/canonical/ubuntu/server/24.04/stable/current/arm64/hvm/ebs-gp3/ami-id`),
  so `refresh_ami.sh` always picks the newest.
- **Why arm64 (t4g):** about 20% cheaper than t3, and the Macs are arm64
  too, so images behave the same in both places.
- **Swap:** a 2 GB swap file, so building an image while Postgres runs
  doesn't run out of memory.
- **Unattended upgrades:** security updates install themselves, with a
  reboot at 04:30 (UTC) when one is needed. The containers come back by
  themselves (`restart: unless-stopped`).
- **Folders:**

  ```
  /srv/threeden/
    .env                       mode 600, written from Parameter Store
    releases/0.8.0-bb5624d/    prod/ from git archive (the last 3 kept)
    current -> releases/…      what's running
    backups/                   the last 3 dumps, also in S3
  ```

  The Docker volumes are `threeden_pgdata` (the database) and
  `threeden_caddy_data` (the HTTPS certificate).

### The security group (`threeden-testing`)

| Port | From | For |
|---|---|---|
| 443 (TCP and UDP) | anywhere | HTTPS (UDP for HTTP/3) |
| 80 | anywhere | Let's Encrypt's check and the redirect to HTTPS |
| 22 | **your current IP only** | SSH. `ssh_allow_my_ip.sh` swaps the rule when your address changes (or from the laptop elsewhere) |

Postgres (5432) and the API (8000) aren't published at all. EC2_AFM picks
security groups by name, which works in the default VPC; that's fine here.

### The instance role (`threeden-testing-ec2`)

The server's own AWS permissions, and nothing more:

- read `/threeden/testing/*` from Parameter Store;
- put, get and list objects under `testing/` in the backup bucket.

### Secrets

In Parameter Store as SecureString, under `/threeden/testing/`:

| Name | What | Made by |
|---|---|---|
| `POSTGRES_PASSWORD` | 32 random characters | `make_secrets.sh` |
| `SESSION_SECRET` | 64 random characters | `make_secrets.sh` |
| `ACME_EMAIL` | where Let's Encrypt sends expiry warnings | you, when `make_secrets.sh` asks (it isn't written into the repo, unlike FamilyFlask's certbot step) |

Step 06 (`fetch_secrets.sh`) reads them with the instance role and writes
`/srv/threeden/.env` (mode 600), adding the settings from
`env/testing.env` (`compose.prod.yaml` builds `DATABASE_URL` from
`POSTGRES_PASSWORD`; Phase B's notes). Changing a secret means changing it in Parameter
Store, then `deploy.sh`, which fetches them again.

### HTTPS

Caddy gets and renews the certificate for `testing.threeden.com` itself,
once the DNS record points at the server and ports 80 and 443 are open.
That replaces FamilyFlask's certbot step and its "don't overwrite
familyflask.conf" workaround. `infra/Caddyfile.prod` adds HSTS and drops
the `Server` header (audit items 19 and 20); Caddy accepts TLS 1.2 and up
only (item 7).

**Two things to watch:**

- **Let's Encrypt's limit:** five certificates for the same name per week.
  FamilyFlask's dev server was rebuilt ten times in a week once. So the
  nightly backup also saves Caddy's certificate folder, and a rebuild with
  `--restore` puts it back instead of asking for a new one. `--staging`
  uses Let's Encrypt's test service, for setups you expect to throw away
  (browsers warn on that certificate).
- **The DNS record lasts 5 minutes** (EC2_AFM's TTL). After a rebuild with
  a new IP, step 09 waits until public DNS (`dig @1.1.1.1`) shows the new
  address before starting Caddy.

---

## Backups and restore

- **Nightly** at 03:30 UTC, a systemd timer runs `server/backup.sh`:
  `pg_dump -Fc` (compressed), checked with `pg_restore --list` (a dump that
  can't be read fails loudly, audit item 26), uploaded to
  `s3://<bucket>/testing/db/2026-12-01T0330Z_0.8.0.dump`. It also uploads
  `testing/caddy/caddy_data.tar.gz` (the certificate).
- **Before every deploy**, `deploy.sh` makes one too, under
  `testing/db/predeploy/` (FamilyFlask's `backup_upgrade_db.sh`).
- **The bucket** (`threeden-backups-<suffix>`; S3 names are global): public
  access blocked, encrypted (SSE-S3, audit item 12), and dumps deleted
  after 35 days (pre-deploy ones after 14).
- **Restore** (`setup_instance.sh testing --restore latest`, or a key):
  start only the database, `pg_restore --clean --if-exists --no-owner`, run
  migrations (the dump may be from an older version), then start
  everything. The same works on a running server through `--from 08`.
- **The practice restore** (step 8.17) is the real test: delete the
  instance, build a new one with `--restore latest`, and check your data is
  there. architecture.md §8 asks for this before real people's data is on
  the server.

### To the minute: wal-g (Phase H)

Nightly dumps can lose up to a day of changes. Postgres also writes every
change to its *WAL* (write-ahead log) before making it. **wal-g** copies
that log to S3 as it fills, plus a full copy of the database each night (a
*base backup*). To restore, wal-g fetches the base backup and replays the
log up to the moment you choose.

- **At most 5 minutes lost.** Postgres hands over a log file when it's full,
  or after 5 minutes of changes (`archive_timeout = 300`).
- **Any minute of the last 7 days.** Base backups are nightly. The bucket
  deletes wal-g's files after 8 days, so at least 7 days can be restored.
  The server's role can't delete anything, so wal-g can't tidy up by itself;
  a lifecycle rule on `testing/wal/` does it instead.
- **The nightly dumps stay,** as a second kind of backup. A dump also works
  with a newer Postgres; wal-g's copies only work with Postgres 17.
- **Cost:** under $1 a month at pilot size. Today's database is about 30 KB.
- **wal-g runs inside the database's container,** in a `threeden-db` image:
  `postgres:17` plus wal-g, a pinned version checked against its published
  SHA-256. One binary for the server (arm64) and one for GitHub's checks and
  Intel Macs (amd64).
- **Keys for S3.** The server gets AWS keys from its role, but containers
  can't (IMDS hop limit 1, decision 4). Instead, a timer on the server
  writes the role's short-lived keys to a file every 15 minutes, and only
  the database's container can read it. These keys last about 6 hours, so
  a missed refresh or two does no harm. They can do what the server can
  already do: read and write `testing/*` in the bucket, and nothing else.
- **If copying stops,** the log piles up on the server's disk. At the worst
  rate (a full 16 MB file every 5 minutes), the 13 GB free lasts about 3
  days. So `status.sh` shows when the last file was copied and any
  failures, and the check after each deploy and setup fails if copying is
  failing. (There's no alarm yet: CloudWatch is in "Not in this plan".)
- **Where it goes:** `s3://<bucket>/testing/wal/` (wal-g's own layout,
  compressed; the bucket encrypts it).
- **Restoring** (`setup_instance.sh`):
  - `--restore latest`: wal-g's newest base backup and all the log since,
    which is everything up to the last 5 minutes. (Before, this used the
    newest dump.)
  - `--restore-time "2026-12-10 14:05"`: as it was at that moment, in UTC,
    for undoing a mistake. On a running server: `--from 08`.
  - `--restore <key>`: that dump, as now.
  - After a wal-g restore, a fresh base backup straight away, since the
    database starts a new history at that point.

---

## Deploying (`deploy.sh testing`)

1. **Checks on the Mac.** It stops unless:
   - the working tree is clean (`--allow-dirty` overrides);
   - `HEAD` is pushed;
   - GitHub's checks passed for `HEAD` (`gh run list --commit`; `--skip-ci`
     overrides).
2. **Sends the code.** `git archive HEAD prod/` goes to
   `/srv/threeden/releases/<version>-<short sha>/`.
3. **Backs up.** The pre-deploy backup.
4. **Builds.** `docker compose build` on the server, which is arm64 like
   the Mac. No registry is needed. Images are tagged `<version>-<sha>`.
5. **Migrates.** `alembic upgrade head` in a one-off API container.
6. **Switches.** It points `current` at the new release, fetches the
   secrets again, and runs `docker compose up -d`. The API is down for a
   few seconds while its container restarts, which is fine for testing.
7. **Checks.** `/api/health` says `ok` with the new version.
8. **Tidies.** It keeps the last 3 releases and their images, and removes
   the rest.

**`--rollback`** points `current` back at the previous release and
restarts it. It doesn't undo migrations, so it warns when the release being
left had one. 3den's migrations so far only add things, which an older
release ignores.

---

## Keeping it private: invite-only sign-up

Today anyone who finds the site can use `POST /api/v1/auth/signup`. On the
testing server, sign-up will need a live group invite, the link from
Cycle 6 (`<site>/#join-<code>`, or `threeden://join/<code>` in the app).

- **Setting:** `SIGNUP_MODE`, `open` (the default: your Macs, CI and
  `make e2e` don't change) or `invite` (the testing server).
- **Server:** `POST /signup` takes an optional `invite_code`. In `invite`
  mode it's required and must be a live invite (not expired, not turned
  off). The account is made and joined to that group in one go. Without a
  valid code the answer is 403: "3den is invite-only for now. Ask someone
  in a group for an invite link." Rate limits stay as they are.
- **Telling the apps:** `/api/health` adds `"signup": "invite"`, so the web
  and the iPhone show the right screen before anyone types.
- **Web:** a signed-out visitor opening `#join-<code>` sees the group and
  **Make an account to join**, which carries the code to sign-up. Opening
  `#signup` without a code in invite mode shows the message instead of the
  form.
- **iOS:** the same, from **Join with a link** or a `threeden://join/` link
  while signed out.
- **The first account (yours):** there's no invite yet, so a server
  command makes it: `./ssh.sh testing make-account`, which runs
  `python -m app.tools.make_account` in the API container and asks for the
  password, so it never appears on a command line or in a log. After that,
  everyone arrives through a group's invite link.

Invite links turned off, expired or deleted (Cycle 6) stop sign-ups through
them too.

---

## IMDSv2: what it is, and the options

**What it is.** Every EC2 instance can ask a built-in address,
`http://169.254.169.254`, about itself: its ID, its region, and, most
importantly, **temporary AWS keys for its instance role**. That's how the
backup script gets permission to write to S3 and read the secrets, with no
keys stored on the server. This service is the Instance Metadata Service
(IMDS).

**The risk with version 1 (IMDSv1).** In v1, any program on the server
that can make a plain HTTP GET to that address gets the keys. The danger is
a bug called server-side request forgery (SSRF): an app feature that
fetches a URL someone else supplies (a link preview, "import from URL", a
webhook) can be tricked into fetching
`http://169.254.169.254/latest/meta-data/iam/security-credentials/…` and
showing the keys to the attacker. That's how Capital One's 2019 breach
happened. 3den doesn't fetch outside URLs today, but plan 3's link previews
and calendar imports would.

**What version 2 (IMDSv2) changes.**

- **A token first.** A program must first send a `PUT` with a special
  header to get a short-lived token, then send that token with each
  request. SSRF bugs almost always only manage a plain `GET` with no custom
  headers, so they can't get a token.
- **A hop limit.** The token's reply carries a network "hop limit". With a
  limit of **1**, the reply can't leave the instance itself: programs on the
  server get it, but **containers on Docker's network don't**, because that
  network adds a hop. So even the API container can't reach the keys at
  all.

It costs nothing, and the AWS CLI and boto3 use v2 on their own. FamilyFlask
didn't require it (audit item 9).

**The options:**

| Option | What happens | Fits when |
|---|---|---|
| **A. v2 required, hop limit 1** (recommended) | The host's backup script and secrets fetch work. Containers can't reach the keys at all | Now: only host scripts need AWS |
| B. v2 required, hop limit 2 | Containers can get the keys too (still with a token) | Later, if the API itself writes files to S3 (plan 3's photos and files). The alternative then is a separate S3 key for the API alone |
| C. IMDS turned off | Nothing on the server can get role keys | Only if long-lived keys were stored on the server instead, which is worse |
| D. Leave v1 allowed (AWS's default for this AMI) | Works, with the SSRF risk above | Not recommended |

**Decided (Nov 30): option A**, set in EC2_AFM's settings file
(`"metadata_options": {"HttpTokens": "required",
"HttpPutResponseHopLimit": 1, "HttpEndpoint": "enabled"}`, requirement R1).
It's checked at 8.12 with `aws ec2 describe-instances … MetadataOptions`.
The alternative was an account-wide default for us-east-1
(`aws ec2 modify-instance-metadata-defaults`), which would also have
changed every new FamilyFlask instance.

---

## FamilyFlask's audit, applied here

| Audit item | Here |
|---|---|
| 7 Old TLS versions | Caddy: TLS 1.2 and up |
| 8, 21 Redis without a password | No Redis |
| 9 IMDSv1 | IMDSv2 (above) |
| 10, 45 Hard-coded SSH key path | `THREEDEN_SSH_KEY`, with a default; a new key pair just for this server |
| 11 SSH open to everyone | Port 22 from your IP only |
| 12 Unencrypted S3 backups | Encrypted, public access blocked |
| 16, 39 No rate limiting | The API's rate limits (Cycles 3–4), now seeing real addresses through Caddy |
| 17 One service user | Containers run as a non-root user (`app` in the Dockerfile) |
| 19, 20 Server header, no HSTS | Caddyfile.prod |
| 22 Unencrypted disk | `root_volume.encrypted`, or the account default |
| 23 No monitoring | Not yet: `status.sh`, the budget alert and Docker health checks. CloudWatch later |
| 26 Backups never checked | `pg_restore --list` each night, and the practice restore |
| 27 Weak secret handling | Parameter Store; no email or key path in the repo |
| 32 Database file readable by all | Postgres in its own volume, port not published |
| 34 No log rotation | Docker's log files capped (10 MB × 3 per container) |
| 35 One worker | Two Uvicorn workers |
| 36 No health checks | `/api/health`, Compose health checks, and deploy's check |

---

## Steps

Each phase ends with a **🚩 checkpoint**: what to run and what you should
see. Claude stops at each one and reports, and the next phase starts after
you've looked. Versions: Cycle 8 starts at **0.8.0**, with a bump at each
hand-over.

### Phase A: agree and prepare

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **8.1** Read this plan and decide. *IMDSv2 option A (Nov 30); you add the EC2_AFM settings; EC2_AFM in its own uv project, `prod/infra/aws/pyproject.toml` (0.15.6 locked)* | 🧑 You | Decisions table filled in |
| ✅ | **8.2** AWS access for Claude: the CLI profile for the account that holds threeden.com (your existing one, or a `threeden` profile), region us-east-1. *The `default` profile (IAM user `IAMBigTMiami`), us-east-1 (Nov 30)* | 🧑 You | `aws sts get-caller-identity` works in VS Code's terminal |
| ✅ | **8.3** EC2_AFM 0.16.0: `metadata_options`, `root_volume`, `tracking_file`, as in [ec2_afm_requirements.md](ec2_afm_requirements.md), tagged `v0.16.0`. Then `uv lock --upgrade-package ec2-afm` here (Claude can pin the tag). *Pinned to `@v0.16.0` (b7090fc) in pyproject.toml and installed with `uv sync` (Nov 30)* | 🧑 You (in EC2_AFM) | Its tests pass; `uv run create_ec2 --describe` lists the three; a FamilyFlask settings file still loads |

🚩 **Checkpoint A.** Claude runs read-only calls and reports:
- the account ID;
- the threeden.com hosted zone, and that there's no `testing` record yet;
- the default VPC;
- the newest Ubuntu 24.04 arm64 AMI.

Nothing has been created.

**Results (Nov 30):**

| Check | Found |
|---|---|
| Account | 499779804599 |
| threeden.com zone | `Z06609372DBEW7Y0X91RE`, public; only NS and SOA, so no `testing` record |
| Default VPC | `vpc-c10788bb` (172.31.0.0/16), default subnets in us-east-1a–f with public IPs on; t4g.small offered in a–d and f |
| Newest AMI | `ami-06091221e434950ae`, ubuntu-noble-24.04-arm64-server-20261129; root `/dev/sda1`, 8 GB, unencrypted |
| Names for 8.11 | No `threeden-testing` key pair, security group or role; no `threeden*` bucket; nothing under `/threeden/` in Parameter Store |
| Account defaults | EBS encryption by default off and no account IMDS default, so both come from the settings file (R1, R2), as decided |
| EC2_AFM 0.16.0 | `--describe` lists the three settings. FamilyFlask's `ec2_testing_settings.json`, `ec2_ubuntu_24_04_settings.json` and `old/ec2_development_settings.json` pass validation, add nothing to the launch call, make no AWS call, and still track in `familyflask_instances.json`. 3den's planned settings, checked against the AMI above, give `MetadataOptions` (required, hop limit 1) and a 20 GB gp3 encrypted `/dev/sda1` |

Notes: EC2_AFM's `root_volume` takes `volume_type` gp3, gp2 or standard only, and `encrypted: true` only; both fine here.

### Phase B: the production stack, on your Mac

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **8.4** `server/Dockerfile`: a `prod` stage (`uv sync --no-dev`, Uvicorn with `--workers 2 --proxy-headers`, no `--reload`), and `compose.yaml` picks the `dev` stage, so local work and CI don't change | 🤖 Claude | `make up`, `make test`, `make e2e` as before |
| ✅ | **8.5** `compose.prod.yaml` (db, api, web; restart policies, log limits, health checks; nothing published but Caddy's 80 and 443) and `infra/Caddyfile.prod` (site from `SITE_ADDRESS`, HSTS, no `Server` header, the same routes as `infra/Caddyfile`) | 🤖 Claude | Files written; `docker compose -f compose.prod.yaml config` is clean |
| ✅ | **8.6** `make prod-local`: the production stack on the Mac as its own Compose project (`threeden-prodlocal`), at `https://localhost:8443` with Caddy's local certificate. `make prod-local-down` removes it | 🤖 Claude | It runs next to the dev stack without clashing |

**As built (0.8.0, Nov 30).** Beyond the steps above:

- **The web image is built too** (`infra/web.Dockerfile`): Caddy 2.11 with
  the site's files, `version.json`, `permissions.json` and `Caddyfile.prod`
  baked in (`web.Dockerfile.dockerignore` keeps out `node_modules`, the
  tests and the lint configs). With the API image (`shared/` comes in as a
  second build context), a release is two images, `threeden-api` and
  `threeden-web`, tagged `${RELEASE}`. Nothing from the release folder is
  mounted, so `--rollback` only needs the older images.
- **The prod API image** has no tests, no `seed/` (the demo data refuses to
  load outside `APP_ENV=development` anyway), and compiled `.pyc` files.
  The workers come from `WEB_CONCURRENCY` (2). **Rate limits are per
  worker** (`app/core/ratelimit.py` counts in memory), so a visitor may get
  up to twice the limits; fine for an invite-only testing server.
  `WEB_CONCURRENCY=1` restores exact limits.
- **One env file per stack, passed with `--env-file`.** It names the
  project (`COMPOSE_PROJECT_NAME`: `threeden` on the server,
  `threeden-prodlocal` on a Mac), and compose hands each container only
  what it needs. `DATABASE_URL` is built in `compose.prod.yaml` from
  `POSTGRES_PASSWORD`, so the server's `.env` doesn't need it (alphanumeric
  passwords only). Without an env file, compose refuses
  (`SITE_ADDRESS`, `ACME_EMAIL` and the secrets are required), so it can't
  start against the dev stack's `.env` by mistake.
- **Caddy's settings:** `SITE_ADDRESS`, `ACME_EMAIL`, `ACME_CA` (step
  8.13's `--staging` points it at Let's Encrypt's staging service),
  `HTTP_PORT`, `HSTS_MAX_AGE`. Locally the site is `localhost:8443`, and
  `HSTS_MAX_AGE=0`, so Safari doesn't remember "HTTPS only" for localhost
  and break the dev stack's `http://localhost:8080`.
- **Hardening:** the api and web containers run read-only, with
  `no-new-privileges`.
- **CI** runs `make prod-local` after the browser checks and checks
  `/api/health` and the HSTS header over HTTPS.
- `make prod-local` builds, migrates, then starts the stack. Its database is
  empty: make an account with sign-up, which is open until Phase C.

🚩 **Checkpoint B.**
- `curl -k https://localhost:8443/api/health` shows `"status": "ok"` and the version.
- The `prod` image has no pytest or Ruff (`docker run … pip list`).
- `docker compose -f compose.prod.yaml ps` shows only the web container with published ports.
- `make test`, `make e2e` and CI are green.
- You open `https://localhost:8443` in Safari, accept the local certificate, and sign in.

### Phase C: invite-only sign-up

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **8.7** Server: `SIGNUP_MODE`, `invite_code` on `/signup` (make the account and join the group in one go), `signup` in `/api/health`, `app/tools/make_account.py`; `make openapi` | 🤖 Claude | pytest for both modes: no code, a wrong code, an expired one, a turned-off link, a good one (joined), open mode unchanged |
| ✅ | **8.8** Web: "Make an account to join" on a signed-out invite page; the invite-only message on `#signup` | 🤖 Claude | JS tests; one browser check: signed out → invite link → make an account → in the group |
| ✅ | **8.9** iOS: the same, from Join with a link and `threeden://join/` | 🤖 Claude | iOS tests with the fake server (both modes) |

**As built (0.8.1, Nov 30).**

- **Server.** `SIGNUP_MODE` is `open` by default in `compose.yaml`
  (`SIGNUP_MODE=invite make up` tries invite mode) and `invite` by default
  in `compose.prod.yaml`, so a forgotten setting never opens a server.
  `prodlocal.env` says `invite` too. `POST /signup` takes `invite_code` in
  either mode: a live link makes the account and joins the group in one
  go, and the answer's new `joined` names the group. A link that no longer
  works is refused (403, "This invite link doesn’t work…") in open mode
  too, so nobody ends up with an account that silently isn't in the group.
  Invite-only without a code: 403, "3den is invite-only for now. Ask
  someone in a group for an invite link." `/api/health` adds `signup`.
  The checks and the new row are in `app/accounts/making.py`, shared by
  sign-up and `app/tools/make_account.py` (`make make-account`,
  `make prod-local-account`). 13 new tests in `test_signup_invites.py`.
- **Web.** Signed out, a server invite page's button is **Make an account
  to join**. It opens sign-up with "Make an account to join … You’ll be in
  it as soon as the account is made", and afterwards the group itself
  opens. Signing in instead comes back to the invite to press Join. In
  invite-only mode, Create account without an invite shows the message and
  a Sign in link instead of the form. The browser check (`web_groups.py`)
  plays a signed-out visitor told the server is invite-only (its
  `/api/health` answer is changed in the browser): the message, then the
  link, sign-up, and into the group as a member. No JS unit test: the
  logic is in the page, and the browser check covers it.
- **iOS.** Create account has an **Invite link** section (paste, or a
  `threeden://join/` link opened while signed out): it looks the link up
  and shows the group, and the button becomes "Create account and join
  …". In invite-only mode, the section is all there is until a link is
  found. After sign-up the Groups tab opens the group; after signing in
  with a link in hand, it shows the usual Join sheet. 5 new tests
  (`SessionTests`).

🚩 **Checkpoint C.**
- `make test`, `make e2e`, `make ios-test` and CI are green.
- You run the dev stack with `SIGNUP_MODE=invite` and check:
  - sign-up without a link is refused, with the message;
  - with a Juniper invite link, you're in Juniper straight after making the account;
  - `make-account` works from the terminal.

### Phase D: AWS groundwork and the first server

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **8.10** The scripts: `lib.sh`, `aws_groundwork.sh`, `make_secrets.sh`, `refresh_ami.sh`, `ssh_allow_my_ip.sh`, `instances/testing.json`, `env/testing.env`, `setup_instance.sh`, `steps/01–12`, `server/*`, `status.sh`, `ssh.sh`, the runbook README; `make check-infra` (ShellCheck) in CI | 🤖 Claude | ShellCheck clean; you've read `aws_groundwork.sh` before it runs |
| ✅ | **8.11** Run the groundwork: key pair (`~/.ssh/threeden-testing.pem`), security group, instance role, S3 bucket, a $30 monthly budget alert (to the email you give), the IMDS and disk defaults if chosen; then the secrets | 🧑 You run it (or 🤖 Claude, with your OK) | See checkpoint |
| ✅ | **8.12** `refresh_ami.sh`, then `uv run create_ec2 instances/testing.json`: the instance, its Elastic IP, and `testing.threeden.com` | 🧑 You (or 🤖 Claude, with your OK) | See checkpoint |
| ✅ | **8.13** `setup_instance.sh testing --staging` first (a test certificate, so mistakes don't use up Let's Encrypt's limit). When it's clean, run it again without `--staging` | 🤖 Claude + 🧑 You | See checkpoint |

**8.10 as built (Dec 1).** In `prod/infra/aws/`, with the runbook in its
README. Beyond the list above:

- **On the server:** `threeden-compose` (docker compose for the running
  release, with `/srv/threeden/.env`), `threeden-fetch-secrets`,
  `threeden-backup` and its timer. Releases are `/srv/threeden/releases/<version>-<sha>`,
  with `current` pointing at one; the images are built there and tagged
  with that name.
- **The steps get their values** as `sudo env NAME=value bash <file>`
  (sent to `/tmp/threeden-setup/steps/`, run with stdin closed); from
  step 05 on they read `/srv/threeden/settings.env` (the repo's
  `env/testing.env`).
- **`--staging`** writes `/srv/threeden/acme.env`, which the secrets fetch
  adds to `.env`. Running setup again `--from 06` without it removes it, so
  the real certificate follows without a rebuild.
- **SSH** uses the instance's IP (from its Name tag), not the DNS name, and
  a known_hosts file of its own (`~/.ssh/known_hosts_threeden`), cleared
  for a new instance. The key pair is ed25519.
- **The bucket** is `threeden-backups-vs7fy3yw` (a random suffix, not the
  account ID, since the repo will be public). It also refuses plain-HTTP
  requests. Its lifecycle rules: dumps 35 days, pre-deploy 14, unfinished
  uploads 7.
- **The budget is for the whole account**, so FamilyFlask's spending counts
  toward the $30 too. Raise `BUDGET_USD` in `env/testing.env` before 8.11
  if FamilyFlask already costs much of that.
- **Checked without AWS:** ShellCheck is clean (`make check-infra`, now in
  CI); every Mac script runs under macOS's bash 3.2;
  `aws_groundwork.sh --check` and `refresh_ami.sh` ran (read-only); and
  the backup and restore commands (dump, `pg_restore --list` from stdin,
  a cut-off dump refused, the certificate archive from the read-only
  Caddy container and back, `pg_restore --clean` over a live database)
  ran against `make prod-local`. The steps themselves first run at 8.13.
- **`backup_now.sh`** came with 8.14; **`deploy.sh`** with 8.18.
- A global `ENV/` ignore rule (on a Mac, whose file names ignore case)
  would have kept `env/` out of git; `prod/infra/aws/.gitignore` brings it
  back.

**8.11–8.13 as run (Dec 1).** The groundwork, secrets, instance
(i-00267f83a688b10f6, 34.238.212.24) and setup, first with `--staging`,
then `--from 06` for the real certificate. The first runs found three bugs
in the scripts, all fixed:

- **`make_secrets.sh` stopped after the first secret, silently.** `tr … |
  head -c` under `pipefail`: `head` ends `tr` early, which counts as a
  failure. The generator now runs with `pipefail` off.
- **Step 09 ended early and still passed.** Fed to `bash -s` on stdin, its
  `docker compose run` (the migration) read the rest of the step as input,
  so `up` never ran and only step 12 noticed. The steps are now sent as
  files and run with stdin closed, and the migration has `-T`.
- **A failing step's own message was buried** at the end of the log
  under apt's `needrestart` output. Each step's stderr is now logged after
  its output, and its last 5 lines are shown on screen under `FAILED`. The
  "carry on with `--from`" hint now repeats `--staging`.

🚩 **Checkpoint D.**
- `aws s3api get-public-access-block` on the bucket shows all four settings on.
- `aws ssm get-parameters-by-path --path /threeden/testing/` lists three names. The values are never printed.
- `dig +short testing.threeden.com` shows the Elastic IP.
- `./ssh.sh testing` opens a shell.
- `describe-instances` shows `HttpTokens: required` (if option A or B) and an encrypted 20 GB disk.
- `https://testing.threeden.com/api/health` shows `ok` and 0.8.x, with a real certificate.
- `curl -I` shows `Strict-Transport-Security`.
- From the Mac, ports 5432 and 8000 don't answer.
- From inside the API container, `169.254.169.254` can't be reached (option A).
- The setup log has no `ERROR:` lines that matter.

**Results (Dec 1): all passed.**

| Check | Found |
|---|---|
| Bucket | `threeden-backups-vs7fy3yw`: all four public-access blocks on |
| Parameter Store | `ACME_EMAIL`, `POSTGRES_PASSWORD`, `SESSION_SECRET`, all SecureString |
| DNS | `testing.threeden.com` → 34.238.212.24 (1.1.1.1 and the Mac's resolver), the Elastic IP `eipalloc-0cf7d35eb23d3ae7d` |
| SSH | `./ssh.sh testing` opens a shell on `threeden-testing` |
| Instance | `i-00267f83a688b10f6`, t4g.small; `HttpTokens: required`, hop limit 1; profile `threeden-testing-ec2`; root disk 20 GB gp3, encrypted |
| Security group | TCP 80, TCP 443, UDP 443 from anywhere; TCP 22 from the Mac's address only |
| HTTPS | `/api/health` → `ok`, database `ok`, 0.8.4, `signup: invite`, with no `-k`; Let's Encrypt `YE1` (not staging), until Mar 1 2027 |
| HSTS | `strict-transport-security: max-age=31536000`; HTTP → 308 to HTTPS |
| Closed ports | 5432, 8000, 2019 and 8080 don't answer from the Mac |
| IMDS | From inside the API container, the token request times out |
| Setup log | The last run's 27 `ERROR:` lines are all Docker Compose and alembic progress (stderr), none real |

### Phase E: backups and the practice rebuild

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **8.14** The backup timer (step 10) and `backup_now.sh` | 🤖 Claude | See checkpoint |
| ✅ | **8.15** Your account (`make-account`), a test group, an event, an RSVP, on the server | 🧑 You | They're there |
| ✅ | **8.16** Reboot test: `sudo reboot` from `./ssh.sh` | 🧑 You | The site comes back by itself |
| ✅ | **8.17** The practice rebuild: `backup_now.sh`, `delete_ec2`, `create_ec2`, `setup_instance.sh testing --restore latest`, timed | 🤖 Claude + 🧑 You | See checkpoint |

**8.14 as built (Dec 2).** `backup_now.sh testing` runs `threeden-backup
manual` on the server, then checks from the Mac that the dump and the
certificate archive are in S3, encrypted and over 1000 bytes. The timer's
first night worked by itself (03:30 UTC, a 29 KB dump). The manual one's
copy in S3 is byte-for-byte the server's, and `pg_restore --list` reads it,
with every table. Failures (the server's backup fails, no key in its
answer, the key isn't in S3) each stop with a message and a non-zero exit.

**8.15 (Dec 2).** The server has 1 account, 2 groups, 1 event and 1 RSVP,
and `testing/db/2026-12-02T2121Z_0.8.4.dump` holds the same: what the
practice rebuild should bring back.

**Decided (Dec 2): no bucket versioning for now.** The server's role can't
delete backups, but it can overwrite them, and an overwritten one is gone.

🚩 **Checkpoint E.**
- `aws s3 ls …/testing/db/` shows tonight's dump and the `backup_now` one (encrypted, more than a few KB).
- `systemctl list-timers` on the server shows the next run.
- After the rebuild:
  - your account, group, event and RSVP are there;
  - the certificate was restored, not reissued (`status.sh` shows the same expiry date);
  - the whole rebuild took about 15 minutes, recorded in the runbook.

**Results (Dec 2): all passed.**

| Check | Found |
|---|---|
| Backups in S3 | The nightly dump (30,469 bytes) and the `backup_now` one that was restored (`2026-12-02T2121Z`, 30,931 bytes), both AES256 |
| Timer | Next run Dec 3, 03:33 UTC. Its first night on the rebuilt server is still to come |
| Reboot (8.16) | All three containers came back healthy by themselves |
| Data | 1 account, 2 groups, 1 event, 1 RSVP in the rebuilt database: the same counts as before. Migration 0005 |
| Certificate | Put back, not reissued: same expiry (Mar 1 2027 20:41:31), issued Dec 1, nothing obtained in Caddy's log |
| Time | 6 minutes, from deleting the old server (21:34:27 UTC) to the end of setup (21:40:20), including a failed first try. Setup alone: 2 minutes |
| New server | `i-092bb21ffeb9a12c0` at 100.29.18.211, AMI `ami-0be898529f509a358`, release 0.8.4-90d8421. The old server is terminated and its Elastic IP released |

The first try stopped at step 01: Ubuntu's list named a `libsqlite3` update
whose file one of its servers answered 404 for. The next try worked. Two
fixes came from it:

- **Step 01 tries up to 5 times,** a minute apart, with a fresh list each
  time (tested in a container with a fake apt).
- **The "carry on with `--from`" hint repeats `--restore`.** Without it, a
  retry from step 08 or earlier would have started an empty database.

### Phase F: deploying

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **8.18** `deploy.sh` (checks, archive, pre-deploy backup, build, migrate, switch, health, tidy, `--rollback`) | 🤖 Claude | ShellCheck clean |
| ✅ | **8.19** Docs: development_setup.md's "To the EC2 testing server" and architecture.md §11 describe the Mac-run deploy (both still show GitHub Actions pushing to a registry); prod/README.md links the runbook | 🤖 Claude | Updated |

**8.18 as built (Dec 2).** `deploy.sh` on the Mac and `steps/deploy_*.sh` on
the server. Where it differs from the plan above:

- **It builds first, then backs up,** so the dump is from just before the
  migrations and a failed build leaves none behind.
- **The switch comes after the migrations.** (Setup's step 07 switches as
  soon as it has built, so deploys have their own steps.)
- **Settings and server scripts come from the release itself,** so a
  rollback gets its own.
- **`.deployed`** in a release's folder says it has been switched to, and
  when. A rollback goes to the newest one before the running release, never
  to one that failed to build or was itself rolled back.
- **`die` messages now reach the screen** when a script is logging; before,
  they were only in the log file (setup's too).
- **Tested with stand-ins:** the server's steps in a throwaway container, and
  23 runs of `deploy.sh` (each refusal, each step failing, rollbacks).

🚩 **Checkpoint F.**
- Bump to 0.8.1 and commit, then `./deploy.sh testing`: the web footer and `/api/health` show 0.8.1, and `testing/db/predeploy/` has a new dump.
- `./deploy.sh testing --rollback` shows 0.8.0 again; deploy again to go back to 0.8.1.
- With a changed, uncommitted file, `./deploy.sh testing` refuses and says why.

**Results (Dec 2): all passed,** with 0.8.4 and 0.8.5 in place of 0.8.0 and 0.8.1.

| Check | Found |
|---|---|
| Deploy 0.8.5 | 39 seconds. `/api/health` and `/shared/version.json` (where the web page gets its version) say 0.8.5. The footer wasn't looked at in a browser |
| Pre-deploy backup | `testing/db/predeploy/2026-12-02T2200Z_0.8.4.dump`, 31,042 bytes |
| Rollback | 22 seconds, back to 0.8.4 |
| Deploy again | 33 seconds, 0.8.5 again, with its own pre-deploy backup |
| Time down | About 6 seconds for the rollback and 7 for the second deploy (asked every second) |
| Data | 1 account, 2 groups, 1 event, 1 RSVP after each switch. The database's container never restarted |
| Refuses | With uncommitted changes (it lists them), and while GitHub's checks were still running |

Not tried on the real server: a rollback past a migration (neither version
adds one), and a step that fails. Both were tried with stand-ins.

### Phase G: phones and people

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **8.20** iOS: `Release.xcconfig`'s `API_BASE_URL = https://testing.threeden.com`; the invite links the app shares use that site | 🤖 Claude | A Release build runs on your phone from Xcode |
| ✅ | **8.21a** TestFlight: get the app ready (details below) | 🤖 Claude | iOS tests pass; the Release build has the new settings |
| ✅ | **8.21b** TestFlight: register the app with Apple | 🧑 You | 3den is in App Store Connect's Apps list |
| ✅ | **8.21c** TestFlight: upload a build | 🧑 You | The build is listed in the TestFlight tab |
| ✅ | **8.21d** TestFlight: install it on your phone | 🧑 You | The app installs from TestFlight, and you can sign in |
| ⬜ | **8.22** Try it: on cellular, sign in on the phone; on the laptop, make a second account through an invite link; RSVP on one, see it on the other after a refresh | 🧑 You | Works |

Then the review (8.30). Phase H is on hold (Dec 4): see
[open_items.md](open_items.md).

**8.20 as built (Dec 2, 0.8.6).** It works on your phone (Dec 3).

- **Release builds talk to https://testing.threeden.com,** and the invite
  links they share use it. `Local.xcconfig` can't change that.
- **A "ThreeDen testing server" scheme** in Xcode runs the Release build.
- **Each server's sign-in is saved separately.** The Debug and Release
  builds are the same app to iOS, so one would have sent the other server's
  token and then signed you out. Everyone signs in once more after updating.
- **Checked:** 75 iOS tests pass; Release builds for iPhone (unsigned) and
  the Simulator; it starts in a Simulator.
- **How long it lasts:** this Mac already signs with the paid team. The app's
  signing profile runs to Sep 22, 2027, so the 7-day limit on free accounts
  doesn't apply.

**0.8.6 was deployed Dec 3** (0.8.6-94121a9), in 38 seconds.

#### 8.21 in detail: TestFlight

TestFlight is Apple's app for trying apps before they're in the App Store.
You upload the app from Xcode, and testers install it on their own phones.
Nothing goes in the App Store.

**How it works**

1. Xcode packs the app into an *archive* and uploads it to App Store Connect,
   Apple's website for managing apps. Each upload is called a *build*.
2. Apple processes the build and emails you when it's done.
3. You give the build to a group of testers. They get an email, and install
   it with the TestFlight app.
4. For an update, you upload a new build. Testers get it in TestFlight.

| | Internal testers | External testers |
|---|---|---|
| Who | You, and people you add to your App Store Connect account | Anyone with an email address or your public link |
| How many | 100 | 10,000 |
| Apple reviews it first | No | Yes: the first build of each version. Later builds of it may not need a full review |
| For 3den | You, in these steps | Friends, later |

- **A build works for 90 days.** Upload a new one before then.
- **The app uses testing.threeden.com,** so your phone needs no Mac or Wi-Fi.
  A tester also needs a 3den account, from a group's invite link.
- **The app and the server update separately.** A tester may still have an
  older app after a deploy, so server changes should keep working with it.
- **Cost:** nothing beyond the membership.

**What's already fine:** Xcode 26.6 (Apple requires 26 or later), iOS 18 as
the oldest iOS (Apple requires 13 or later), the 1024 × 1024 icon with no
transparency, and the signing team.

**8.21a: Claude gets the app ready**

Done Dec 3, as 0.8.7.

- **Encryption answer:** `ITSAppUsesNonExemptEncryption = NO` in
  `project.yml`. 3den only uses iOS's own HTTPS and Keychain, which Apple says
  is typically exempt. Without it, App Store Connect asks on every upload.
- **Built date:** every build writes the time into the app (`BuiltAt.txt`).
  Before, the app read its own program file's date, and Apple doesn't accept
  apps that read file dates without a privacy file giving the reason.
- **Build number:** the Me tab shows it, like `0.8.7 (2)`, as TestFlight does.
  The version says what's in the app; the build number says which upload of
  that version it is. Xcode sets it when uploading.
- **iPhone only:** the app was meant to be, but XcodeGen's default added iPad,
  and Apple wants every screen direction on iPad.
- **Checked:** 79 iOS tests pass. A signed Release archive has all four, its
  signature is valid, and it no longer reads file dates. Not checked: Apple's
  own checks, which run at upload.

**8.21b: you register the app (once)**

1. Go to [App Store Connect](https://appstoreconnect.apple.com) and sign in
   with your developer Apple Account. Open **Business**, and accept any
   agreement waiting there. Apple won't let you add an app until you do.
2. Go to [Identifiers](https://developer.apple.com/account/resources/identifiers/list)
   and click **+**. Choose **App IDs**, **Continue**, **App**, **Continue**.
   - If `com.threeden.Threeden` is already in the list, skip to step 5.
   - Type the ID exactly, with a small "d". Apple treats IDs that differ only
     in capitals as the same one, but Xcode doesn't: on Dec 4, the app said
     `ThreeDen` and the ID said `Threeden`, so Xcode couldn't find the app
     and couldn't make it either. The app now uses `com.threeden.Threeden`.
3. Fill in the form:
   - **Description:** `3den`
   - **Bundle ID:** choose **Explicit**, and enter `com.threeden.Threeden`
   - **Capabilities:** tick nothing
   - **App ID Prefix,** if it asks: choose the one marked Team ID
4. Click **Continue**, then **Register**.
   - If it says the ID isn't available, stop and tell Claude. The ID can't
     change after the first upload, so it needs settling now.
5. Back in App Store Connect, open **Apps**, click **+**, then **New App**:
   - **Platforms:** iOS
   - **Name:** `3den`. If it's taken, try `3den Groups`. This is the name in
     Apple's lists and in TestFlight; the name under the icon stays 3den.
     You can change it later
   - **Primary Language:** English (U.S.)
   - **Bundle ID:** `com.threeden.Threeden`
   - **SKU:** `threeden-ios` (only you see it, and it can't change)
   - **User Access:** Full Access
6. Click **Create**. You can leave the App Store page it opens empty.

**8.21c: you upload a build (each time)**

1. Quit Xcode if it's open. From `prod/`, run `make ios`.
2. Open `prod/ios/ThreeDen.xcodeproj`.
3. First time only: in **Xcode → Settings → Accounts** (it may be called
   **Apple Accounts**), check that your developer Apple Account is there.
4. At the top, choose the **ThreeDen testing server** scheme. For the device,
   choose **Any iOS Device (arm64)**.
5. Choose **Product → Archive**. It takes a few minutes, then the Organizer
   window opens. If it doesn't: **Window → Organizer → Archives**.
6. Check that the new archive says 0.8.7, then click **Distribute App**.
7. Choose **App Store Connect** (Apple's page calls it "TestFlight & App
   Store"), then **Distribute**.
   - This doesn't put 3den in the App Store.
   - Don't choose **TestFlight Internal Only**: that build could never go to
     friends.
   - Xcode picks the build number, so you don't have to.
   - If it asks to use your keychain, enter your Mac's password and choose
     **Always Allow**.
8. When it says the upload worked, wait for Apple's email. It often takes
   5 to 30 minutes. If the email lists a problem, send it to Claude.

**8.21d: you install it on your phone**

1. In App Store Connect, open **Apps → 3den → TestFlight**. The build should
   be listed.
   - If it says **Missing Compliance**, click the build, then **Provide Export
     Compliance Information**, and tell Claude: 8.21a should prevent this.
2. Next to **Internal Testing**, click **+**. Name the group `Me`, leave
   **Enable automatic distribution** ticked, and click **Create**. New builds
   will now reach you by themselves.
3. In the group, click **+** next to **Testers**. Tick yourself, and add.
4. If the group doesn't show the build, click **Add Builds**, choose it, and
   add it.
5. On your phone, delete the 3den that came from Xcode, so that you know which
   one you have. Nothing is lost, since your data is on the server.
6. Install **TestFlight** from the App Store.
7. Open Apple's invitation email on the phone. Tap **View in TestFlight**,
   **Accept**, then **Install**.
8. Turn off Wi-Fi and open 3den. Sign in if it asks.

**It works if:**

- The app installs from TestFlight and opens.
- Your groups and event are there.
- Me shows the version with a build number, like 0.8.8 (1), and the server
  line says testing.threeden.com.

Running the app from Xcode later replaces the TestFlight copy. To get it back,
install it again from TestFlight.

**8.21b to 8.21d as built (Dec 4).** 0.8.8 (1) installs from TestFlight and
works on your phone.

- **The app ID is `com.threeden.Threeden`** (small "d"), as registered.
  The app said `ThreeDen` until 0.8.8, so Xcode kept offering to create the
  app, then refused because the ID was taken.
- **Xcode 26 builds with the iOS 26 SDK.** The upload warned that from April
  2027, Apple only accepts apps built with Xcode 27 or later. Update macOS
  and Xcode before then, and run `make ios-test` once after updating.
- **The first build expires about Mar 4, 2027** (90 days). Any later upload
  replaces it.

**Later: giving it to friends**

1. In the **TestFlight** tab, next to **External Testing**, click **+**, and
   name the group. (Apple wants an internal group first; you have one.)
2. Fill in **Test Information:** what 3den is, and an email for feedback. Give
   Apple's reviewer a 3den account to sign in with, since 3den needs one. Make
   an account just for this, in a group with no real people's data.
3. Add the build, and click **Submit Review**. A review often takes about a
   day.
4. Once it's approved, add friends' email addresses, or use **Create Public
   Link**.
5. Send each friend a 3den invite link too.

This isn't needed for 8.22: the second account is on the laptop.

**Sources (read Dec 3):** Apple's
[TestFlight overview](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview/),
[adding an app](https://developer.apple.com/help/app-store-connect/create-an-app-record/add-a-new-app/),
[uploading from Xcode](https://developer.apple.com/documentation/xcode/distributing-your-app-for-beta-testing-and-releases),
[upload requirements](https://developer.apple.com/news/upcoming-requirements/),
[encryption](https://developer.apple.com/documentation/security/complying-with-encryption-export-regulations),
and [privacy reasons](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api).
The waiting times and a few button names are from memory, and Apple moves
things around, so a screen may differ slightly.

### Phase H: backups to the minute (wal-g)

**On hold (Dec 4).** It's needed before the pilot, and is listed in
[open_items.md](open_items.md). Steps 8.23 to 8.29 wait; 8.30, the review,
doesn't.

Decided Dec 4: the pilot keeps Postgres in the container, with wal-g,
instead of RDS. How it works: "To the minute: wal-g" under "Backups and
restore".

| | Step | Who | Done when |
|---|---|---|---|
| ⬜ | **8.23** The `threeden-db` image (`db/Dockerfile`): `postgres:17` plus a pinned wal-g, the log settings, and a small `archive` script that only copies when wal-g is set up (on your Mac and in GitHub's checks, it isn't). `compose.prod.yaml` uses it | 🤖 Claude | `make prod-local` and GitHub's checks pass |
| ⬜ | **8.24** Tried on your Mac, with no AWS: wal-g writing to a folder instead of S3. A base backup, some changes, then restore to the latest moment and to a moment between two changes | 🤖 Claude | Both restores give the right rows |
| ⬜ | **8.25** On the server: the key-file timer; `backup.sh` adds a wal-g base backup each night (and for `backup_now.sh` and before deploys); `status.sh` and step 12 show and check the copying | 🤖 Claude | ShellCheck clean |
| ⬜ | **8.26** The bucket's lifecycle rule: delete `testing/wal/` files after 8 days, in `aws_groundwork.sh`. Changes AWS, so Claude asks first | 🤖 Claude + 🧑 You (OK) | `aws s3api get-bucket-lifecycle-configuration` shows it |
| ⬜ | **8.27** Restoring: `--restore latest` uses wal-g, plus `--restore-time`. The runbook (`infra/aws/README.md`) and development_setup.md say how, and how to update Postgres (a newer `postgres:17`, a few seconds down) | 🤖 Claude | ShellCheck clean; tried on your Mac as in 8.24 |
| ⬜ | **8.28** Deploy it. `deploy.sh` restarts the database's container this once, to switch images: a few seconds down. Then `backup_now.sh` for the first base backup | 🤖 Claude | Log files arrive in `testing/wal/` within 5 minutes of a change |
| ⬜ | **8.29** The practice restores (checkpoint) | 🧑 You + 🤖 Claude | See checkpoint |
| ⬜ | **8.30** Review and commit | 🧑 You | Committed; CI green |

🚩 **Checkpoint H.**
- **Undo a mistake.** On the site, make an event. Note the time (UTC), wait
  a minute, then delete the event. Restore to the noted time with
  `--from 08 --restore-time`. The event is back, and everything from before
  it is still there.
- **Lose the server.** Make a change, wait 5 minutes, then delete the
  instance and build a new one with `--restore latest`, timed. The change
  is there, though it came after the last nightly backup.
- `status.sh` shows copying working, with no failures.
- The database restarts by itself after a reboot, and copying carries on.

---

## Not in this plan

- **A production server.** The scripts take an environment name, so
  `production` is a new settings file and `env/production.env` later.
- **Deploys from GitHub Actions** (building images in CI and pushing them to
  GHCR). Revisit if deploying by hand becomes a chore.
- **Universal links** (`https://testing.threeden.com/join/…` opening the
  app). They need the Developer Program and an `apple-app-site-association`
  file; Caddy can serve that file later.
- **Email** (Cycle 9 uses SES: [dev_plan_notifications.md](dev_plan_notifications.md)), **CloudWatch** logs and
  alarms, **SSM Session Manager** instead of SSH (no port 22 at all).
- **Files in S3** (plan 3). That's when IMDS option B, or a separate key for
  the API, comes up.

## Before the pilot (real people's data)

**Decided Dec 4: no RDS for the pilot.** Postgres stays in the container,
and Phase H adds continuous backups with wal-g.
infrastructure_review.md recommended RDS from the start of the pilot, for
its backups to the minute; wal-g gives the same for much less.

| Monthly cost (us-east-1, Dec 4 list prices) | Without RDS, with wal-g | With RDS |
|---|---|---|
| Server (t4g.small), its 20 GB disk, public IP | about $17.50 | about $17.50 |
| RDS db.t4g.micro and its 20 GB disk | — | about $14 |
| Backups in S3 | under $1 | included |
| **Total** | **about $18.50** | **about $31.50** |

What RDS would still add:
- **AWS installs Postgres's updates.** Here, nothing does yet: the server
  keeps the `postgres:17` it first downloaded. Step 8.27 adds how to update
  it to the runbook.
- **The database survives losing the server,** with no rebuild needed.
  Here, a rebuild took 6 minutes in Checkpoint E.

Revisit at about 2,000 users (infrastructure_review.md's next stage), or if
restores turn out to be a chore. Moving later only needs a new
`DATABASE_URL` and one restore from a dump.
