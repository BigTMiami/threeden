# 3den: development setup on macOS

Status: **plan, to be checked as we build** (Nov 24, 2026). The files this
doc describes (`prod/compose.yaml`, `prod/server/`, `prod/ios/`, and so on)
don't exist yet. Cycles 0 to 2 in [dev_plan_1.md](dev_plan_1.md) create them,
and this doc gets corrected as each step is checked. The overall design is in
[architecture.md](architecture.md).

All production code lives under **`prod/`**. The prototype is in its own
folder, **`prototype/`** (since Nov 30), and production work doesn't change
it. Paths in this doc are relative to `prod/`
unless they start with `prod/` or say otherwise, and the `make` and
`docker compose` commands are run from `prod/`.

Goal: the same setup on your desktop and your laptop, with everything except
Xcode running in Docker, so the Macs and the later EC2 testing server behave
the same.

## What you'll have

```mermaid
flowchart LR
  subgraph Mac
    BR["Browser<br/>localhost:8080"]
    SIM["iOS Simulator"]
    PH["iPhone on Wi-Fi<br/>yourmac.local:8080"]
    subgraph Docker["docker compose"]
      CADDY["web: Caddy<br/>:8080"]
      API["api: FastAPI<br/>:8000 (inside Docker)"]
      DB[("db: Postgres 17<br/>:5432 (localhost only)")]
    end
    CODE["prod/ folder<br/>(mounted into the containers)"]
  end
  BR --> CADDY
  SIM --> CADDY
  PH --> CADDY
  CADDY -->|"/api/*"| API
  CADDY -->|"everything else"| STATIC["prod/web/ static files"]
  API --> DB
  CODE -.-> API
  CODE -.-> STATIC
```

Later cycles add a `worker`, `mailpit` (catches outgoing email so you can
read it at `localhost:8025`), and `seaweedfs` (Cycle 15: the S3 stand-in that
keeps the group's files on your Mac; see
[dev_plan_files.md](dev_plan_files.md), "What SeaweedFS is for").

## 1. Install the tools (once per Mac)

| Tool | Why | Install |
|---|---|---|
| Homebrew | installs the rest | https://brew.sh |
| Docker runtime | runs the containers | **OrbStack** (`brew install --cask orbstack`), or Docker Desktop. See below |
| Git and GitHub CLI | code and sync between Macs | `brew install git gh`, then `gh auth login` |
| uv | Python packages (also used inside the containers) | `brew install uv` (already on the laptop) |
| Node 24 | the existing lint and type checks | already installed with nvm |
| Python 3.11+ | the existing Playwright tests | already installed with pyenv |
| Xcode 26 | the iOS app | Mac App Store (already installed); open it once to install the iOS Simulator |
| XcodeGen | makes the Xcode project from `prod/ios/project.yml` | `brew install xcodegen` |
| psql (optional) | poke at the database from the Mac | `brew install libpq && brew link --force libpq` |
| A database GUI (optional) | browse tables | TablePlus, Postico, or VS Code's SQLTools |

**Which Docker?** OrbStack is faster and lighter on Apple silicon and is free
for personal use. Docker Desktop is the reference implementation and free for
personal use and small businesses. Either one provides the `docker` and
`docker compose` commands this doc uses. Check that it works:

```bash
docker run --rm hello-world
docker compose version
```

**VS Code extensions:** Python, Pylance, Ruff, Container Tools (Docker),
YAML, Even Better TOML, and Markdown Preview Mermaid Support (to see the
diagrams in these docs). Swift files are edited in Xcode; the Swift
extension for VS Code is optional.

## 2. Repository layout

```
threeden/
  prod/                 all production code
    web/                the production web app (served by Caddy): the prototype's
                        files plus server mode (js/api/), hello.html, and its own
                        package.json, eslint.config.js, jsconfig.json for the checks
      tests/            JS tests (Node's test runner), run by make check-web
    server/
      app/              FastAPI application
      migrations/       Alembic
      seed/             the demo groups: export.mjs (from web/'s sample data) and load.py
      tests/            pytest
      pyproject.toml    dependencies (uv)
      uv.lock
      Dockerfile        two stages: dev (compose.yaml) and prod (compose.prod.yaml)
      alembic.ini
    ios/
      project.yml       XcodeGen spec
      ThreeDen/         Swift sources
      ThreeDenTests/
    infra/
      Caddyfile         the dev stack's Caddy (http://localhost:8080)
      Caddyfile.prod    the servers' Caddy: HTTPS, HSTS (compose.prod.yaml)
      web.Dockerfile    the servers' web image: Caddy with the site baked in
      prodlocal.env     settings for make prod-local
      aws/              the testing server: its scripts and runbook (README.md)
    shared/
      permissions.json  the permission table, read by web and server
      permission-cases.json  can() test cases, run by both
      openapi.json      the API's description (make openapi); the iOS types come from it
    e2e/                browser checks for the production web app (make e2e)
    compose.yaml        the local stack
    compose.prod.yaml   the production stack: the testing server, and make prod-local
    .env.example        settings to copy into .env (which is never committed)
    .gitignore          .env, ios/*.xcodeproj, Local.xcconfig, __pycache__, …
    Makefile            short names for common commands
  docs/                 shared by the prototype and production
  prototype/            the prototype, on its own (prototype/README.md)
    index.html, css/, js/, …   the app
    tests/              its Playwright tests
    scripts/            its scripts
    package.json, eslint.config.js, jsconfig.json   its checks
    README.md, DESIGN.md, HANDOFF.md   its docs
```

The prototype runs on its own (`npm run serve` from `prototype/`) and keeps
its own checks and tests. Nothing in `prod/` depends on it.

`prod/web/` started small (the Hello World page in Cycle 1). In Cycle 3 the
prototype's app files were copied into it and server mode was built there;
from then on the two are separate, and the prototype stays the demo-mode
reference.

**Demo mode and server mode** (`prod/web/js/api/server-mode.js`). Served by
the stack at `http://localhost:8080`, the web app starts in server mode:
your account (sign-up, sign-in, sign-out), your groups, their events, and
RSVPs come from the API, and everything else still works from data in the
browser for now (each area moves to the server in later cycles). The
sign-in screen says which mode it's in and switches; demo mode is the
prototype as it was, with the demo accounts. How server mode fits into the
app is in `prod/README.md`.

## 3. Docker: the local stack

`prod/compose.yaml` (the real file, slightly shortened). Its paths are
relative to `prod/`:

```yaml
name: threeden                     # containers and volume are threeden-…, not named after the folder

services:
  db:
    image: postgres:17
    environment:
      POSTGRES_DB: threeden
      POSTGRES_USER: threeden
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes:
      - pgdata:/var/lib/postgresql/data
    ports:
      - "127.0.0.1:5432:5432"      # only this Mac can reach it
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U threeden"]
      interval: 2s
      retries: 30

  api:
    build: ./server
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
    env_file: .env
    volumes:
      - ./server:/srv/server        # edit on the Mac, reload in the container
      - ./shared:/srv/shared:ro
    depends_on:
      db: { condition: service_healthy }

  mailpit:                         # catches the worker's emails: read them at http://localhost:8025
    image: axllent/mailpit:v1.34.0

  seaweedfs:                       # the group's files, on this Mac only (Cycle 15); Caddy passes /threeden-files/… to it
    image: chrislusf/seaweedfs:4.54

  worker:                          # sends notification emails and pushes (Cycle 9)
    build: ./server                # the API's code, started another way
    command: watchfiles --filter python "python -m app.worker" app   # restarts when the code changes
    env_file: .env
    volumes:
      - ./server:/srv/server
    depends_on:
      db: { condition: service_healthy }

  web:
    image: caddy:2
    ports:
      - "8080:8080"
    volumes:
      - ./infra/Caddyfile:/etc/caddy/Caddyfile:ro
      - ./web:/srv/web:ro
    depends_on: [api]

volumes:
  pgdata:
```

Port 8080 is open to your Wi-Fi network so your iPhone can reach it. The
database is only open to the Mac itself. On public Wi-Fi (a café, a hotel),
stop the stack or change the port to `"127.0.0.1:8080:8080"`, since it only
holds development data but has no real protection yet.

`prod/.env` (copied from `prod/.env.example`, never committed):

```bash
POSTGRES_PASSWORD=dev-only-password
DATABASE_URL=postgresql+psycopg://threeden:dev-only-password@db:5432/threeden
# pytest's own database, created on the first `make test`
TEST_DATABASE_URL=postgresql+psycopg://threeden:dev-only-password@db:5432/threeden_test
APP_ENV=development
SESSION_SECRET=change-me
```

## 4. Postgres

- Runs from the official `postgres:17` image. Keep the same major version as
  the AWS server will use.
- Data lives in the `pgdata` Docker volume, so it survives `docker compose
  down` and restarts. `docker compose down -v` deletes it (a fresh start).
- Connect from the Mac: `psql postgresql://threeden:dev-only-password@localhost:5432/threeden`,
  or the same details in a GUI.
- Each Mac has its own database. To get the same data on both, run the seed
  script (Cycle 4) rather than copying databases.

### Alembic (database changes)

Alembic keeps the database structure in step with the code. Each change is a
small Python file in `prod/server/migrations/versions/`, committed with the
code that needs it.

```bash
cd prod
# make a new migration after changing the SQLAlchemy models
docker compose run --rm api alembic revision --autogenerate -m "add events"
# read the generated file and fix anything autogenerate got wrong, then apply it
docker compose run --rm api alembic upgrade head
# see where the database is
docker compose run --rm api alembic current
# step back one (local only)
docker compose run --rm api alembic downgrade -1
```

Rules:

- Always read an autogenerated migration before applying it. It misses some
  things (renames, some index and constraint changes).
- Never edit a migration that has already been applied on another machine or
  server; add a new one instead.
- Locally you run `upgrade head` yourself (or `make migrate`). On the testing
  server, deploys run it before starting the new code.

## 5. FastAPI in Docker

`prod/server/Dockerfile` (shortened):

```dockerfile
FROM python:3.13-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /usr/local/bin/uv
WORKDIR /srv/server
# The virtualenv lives outside /srv/server, because compose mounts the
# source folder over /srv/server and would hide a .venv inside it.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN useradd --create-home app

FROM base AS dev            # compose.yaml: local work and CI
RUN uv sync --frozen --no-install-project
COPY . .
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM base AS prod           # compose.prod.yaml: the servers
RUN UV_COMPILE_BYTECODE=1 uv sync --frozen --no-install-project --no-dev
COPY . .
COPY --from=shared version.json permissions.json /srv/shared/
RUN rm -rf tests seed && python -m compileall -q app migrations
USER app
ENV WEB_CONCURRENCY=2
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
```

The `dev` stage includes the dev tools (pytest, Ruff) so `make test` and
`make check` run in the container; compose mounts the source folder over
it and adds `--reload`. The `prod` stage has no dev packages, bakes in the
code and the two shared files, and runs two workers. It's used by
`compose.prod.yaml`, with a web image (`infra/web.Dockerfile`: Caddy, the
site's files and `infra/Caddyfile.prod`). `make prod-local` runs that stack
on the Mac at https://localhost:8443 (docs/dev_plan_infrastructure.md,
Phase B).

The server code is laid out as:

```
prod/server/app/
  main.py          the FastAPI app; routes all start with /api
  health.py        GET /api/health
  openapi.py       prints the OpenAPI document (make openapi)
  core/            settings, the database, ids, the Origin check, rate limits
  accounts/        accounts and /me
  auth/            sign-up, sign-in, sessions, passwords
  spaces/          groups, memberships, and can() (from shared/permissions.json)
  events/          events, RSVPs, and who may see which (visibility.py)
  hello/           Hello World: the greetings model and endpoints
```

After `make up`, the API takes about 10 seconds to start (Caddy answers
502 until then).

**Accounts and sessions** (Cycle 3; design in architecture.md §8.1):

- `POST /api/v1/auth/signup`, `/signin`, `/signout`; `GET /api/v1/me`;
  `GET /api/v1/me/sessions` and `DELETE /api/v1/me/sessions/{id}` (your
  devices). Try them at `/api/docs`.
- Passwords are hashed with Argon2id. A session is a random token; the
  database keeps only its SHA-256, with the device name and last use. The
  tests switch Argon2 to its cheapest settings (`tests/conftest.py`), so
  `make test` takes a second or two.
- The web gets the token as an httpOnly cookie, SameSite=Lax:
  `threeden_dev_session` over plain http in development, and
  `__Host-threeden_session` (Secure, this host only) over HTTPS, on the
  servers and `make prod-local`. The names differ because cookies ignore
  ports: a Secure cookie from https://localhost:8443 with the dev stack's
  name would stop the browser keeping the dev stack's cookie, so every
  sign-in at http://localhost:8080 was followed by 401s. Apps send
  `"client": "ios"` and get the token in the answer, then send
  `Authorization: Bearer …`.
- Requests that change things must pass the Origin check (`app/core/origin.py`).
- Sign-in and sign-up are rate limited per address and per login, in memory
  (`app/core/ratelimit.py`). The API sees each visitor's address through
  Caddy because compose sets `FORWARDED_ALLOW_IPS`.

**Groups, events, and RSVPs** (Cycle 4; design note in dev_plan_1.md):

- `GET /api/v1/me/spaces`, `GET /api/v1/spaces/{id}/members`,
  `GET /api/v1/spaces/{id}/events?from=&to=`, `GET /api/v1/events/{id}`,
  `PUT /api/v1/events/{id}/rsvp` (`{"answer": "going", "version": 1}`).
- Who may see an event is a WHERE clause (`app/events/visibility.py`), so
  queries only return what the person may see. Private things you can't see
  are 404, as if they didn't exist. Public events are open to everyone, even
  someone not signed in.
- Refusals are `{"detail": "a sentence to show"}`; they're listed in the
  OpenAPI document so generated clients can read them.
- `make seed` loads two demo groups (14 Juniper Lane, private; Eastside
  Mutual Aid, public) and their people: sign in as `leo`, `maya`, `theo`,
  `owen`, `grace`, `priya`, or `nora` with the password `password`
  (development only). Their dates are relative to today, at your Mac's time
  zone. Running it again changes nothing new; answers given while testing
  are kept, and the demo accounts' password is set back to `password`.

**Your own groups** (Cycle 6; design note in dev_plan_2.md):

- `POST /api/v1/spaces` makes a group; `GET`, `PATCH` (with `version`), and
  `DELETE /api/v1/spaces/{id}` read, change, and delete it. Members:
  `PATCH` and `DELETE /api/v1/spaces/{id}/members/{account}` (roles,
  removing, leaving), `POST …/owner` (handing over).
- Invite links: `GET`, `POST` (new), `DELETE` (off) `/api/v1/spaces/{id}/invite`;
  `GET /api/v1/invites/{code}` (what it's for, even signed out) and
  `POST …/accept`. Public groups: `POST /api/v1/spaces/{id}/join` (join or
  ask), and `…/join-requests` for admins. `GET …/audit` is the history.
- The rules are the prototype's (`web/js/state/permissions.js`), enforced in
  `app/spaces/access.py`; each group answers with `allowed` (what you may
  do), so the iOS app doesn't repeat them.
- Rate limits are 10 times higher locally (`RATE_LIMIT_SCALE` in
  `compose.yaml`), since the browser checks sign in many times from one
  address; the tests use the real ones.

Useful addresses once it's running:

- `http://localhost:8080/api/health`: says whether the API can reach the
  database.
- `http://localhost:8080/api/docs`: interactive API docs, where you can try
  every endpoint (development only).

Adding a Python package: `cd prod/server && uv add <package>`, then
`cd .. && make build`. Only dependency changes need a rebuild; code
changes reload by themselves.

## 6. Do we need a web server too?

**Yes: Caddy**, in front of FastAPI. It:

- serves the web app's static files (Uvicorn could, but that's not its job);
- sends `/api/*` to FastAPI, so the browser sees **one site**. Session
  cookies then just work, and there's no cross-origin (CORS) setup;
- handles HTTPS with automatic certificates on the testing server, with the
  same config file;
- passes WebSocket connections (live updates) through without extra setup;
- adds security headers in one place.

`prod/infra/Caddyfile` (a sketch):

```
:8080 {
    encode zstd gzip
    handle /api/* {
        reverse_proxy api:8000
    }
    handle {
        root * /srv/web
        file_server
    }
    header {
        X-Content-Type-Options nosniff
        Referrer-Policy strict-origin-when-cross-origin
    }
}
```

Caddy serves only `prod/web/`, never the prototype. The prototype still runs
on its own (`npm run serve` from `prototype/`) in demo mode, without Docker.

## 7. How code gets from your editor to a running app

**Locally**

- You edit in VS Code (and Xcode for Swift). Folders under `prod/` are
  mounted into the containers: Python changes restart Uvicorn (and the
  notifications worker) within a second or two, and
  web changes show on the next browser reload. You rebuild an image only when
  dependencies change.
- Run commands inside the containers with `docker compose run --rm api …` or
  `docker compose exec api …`, or the `make` shortcuts below, so everyone uses
  the same Python and packages.

**Between your two Macs**

- GitHub is the only sync. Commit and push on one, pull on the other, then
  `make up` (and `make migrate` if there are new migrations).
- Work on a branch for anything bigger than a small fix; merge to `main` when
  it works.
- Don't sync the database. Use the seed script.
- `prod/.env` isn't in Git. Copy it by hand once, or recreate it from
  `prod/.env.example`.

**To the EC2 testing server** (https://testing.threeden.com)

```mermaid
flowchart LR
  P["git push"] --> GA["GitHub Actions:<br/>the checks"]
  GA -->|passed| D["Your Mac:<br/>./deploy.sh testing"]
  D -->|"ssh: the committed code"| E["EC2: build, back up,<br/>alembic upgrade head,<br/>switch, check"]
  E -->|"a backup first"| S3[("S3")]
```

You deploy from your Mac, in `prod/infra/aws/`. `deploy.sh` refuses unless
everything is committed and pushed and GitHub's checks passed for that
commit. The server builds the images itself (it's arm64, like the Mac), so
there's no registry. `./deploy.sh testing --rollback` goes back to the
release before. The runbook is
[prod/infra/aws/README.md](../prod/infra/aws/README.md).

**Checks on every push (Cycle 5):** `.github/workflows/prod-checks.yml` runs
on GitHub for every push to `main` and every pull request: it starts the
stack from `.env.example`, then runs `make check-server`, `make check-web`,
`make test`, `make seed`, and `make e2e`, the same commands as on your Mac.
The results are on the repository's **Actions** tab, and as a ✓ or ✗ next to
each commit. The iOS tests aren't in it (macOS runners cost more); run
`make ios-test` locally.

## 8. The iOS project

- **SwiftUI app**, iOS 18 and later, in `prod/ios/`. The Xcode project is
  generated from `prod/ios/project.yml` with XcodeGen and isn't committed
  (`ios/*.xcodeproj` is in `prod/.gitignore`). After pulling changes that
  touch `project.yml` or add files, run `make ios` (which runs `xcodegen`),
  then open `prod/ios/ThreeDen.xcodeproj`.
- **Per-Mac settings go in `prod/ios/Config/Local.xcconfig`** (not committed;
  copy it from `Local.xcconfig.example`). Settings chosen in Xcode's UI are
  lost the next time `make ios` regenerates the project, so set them here
  instead:
  - `DEVELOPMENT_TEAM`: your signing team. A free Apple ID is enough for the
    Simulator and your own iPhone (the app expires after 7 days and needs a
    fresh install). Push notifications and TestFlight need the paid Apple
    Developer Program. Not needed for the Simulator.
  - `API_BASE_URL`: only for running on your iPhone (below).
  - `APP_BUNDLE_ID`: only if `com.threeden.Threeden` is already taken under
    your Apple ID.

  Run `make ios` after changing it.
- **Which server the app talks to** is `API_BASE_URL`, set per build
  configuration in `prod/ios/Config/Debug.xcconfig` and `Release.xcconfig`
  (and overridable in `Local.xcconfig` for Debug). Write `//` as `/$()/`,
  since `//` starts a comment in these files:
  - Simulator: `http:/$()/localhost:8080`, the Debug default (the Simulator
    shares the Mac's network).
  - Your iPhone: `API_BASE_URL = http:/$()/<your-mac-name>.local:8080` in
    `Local.xcconfig`. Find the name in System Settings → General → Sharing →
    Local hostname. The phone must be on the same Wi-Fi. iOS asks once for
    Local Network permission; allow it.
  - Plain `http` works only to local addresses (`NSAllowsLocalNetworking` in
    Info.plist). Release builds always use HTTPS.
  - **The testing server:** Release builds talk to
    https://testing.threeden.com, from anywhere, cellular included. In
    Xcode, choose the **ThreeDen testing server** scheme (next to the device
    menu) and Run. It replaces the Debug app on the phone; each server's
    sign-in is kept, so you stay signed in to both.
- **The app's code** (`prod/ios/ThreeDen/`): `API/` holds `APIClient`
  (URLSession, async/await, Codable, one `APIError` type) and `EventsAPI`,
  `Session/` signing in (the token in the Keychain, the sign-in and Me
  screens), `Groups/` the Coming up tab (events in all your groups, with
  RSVP buttons) and the Groups tab (your groups → a group's events → an
  event's page; + for New group and Join with a link; a group's Members
  screen), and `Hello/` the server check (Me → Server check).
- **Invite links in the app:** `threeden://join/<code>` opens the app's Join
  screen (`CFBundleURLTypes` in `project.yml`). Opened from outside the app,
  iOS asks "Open in 3den?" first. Members → Share sends the web link
  (`<server>/index.html#join-<code>`), which works for anyone, and the app
  link. **Join with a link** takes either, pasted.
- **Generated API types:** Apple's `swift-openapi-generator` runs as a build
  plugin and makes the types and client for the groups and events endpoints
  from `ThreeDen/openapi.json` (`openapi-generator-config.yaml` says which).
  That file is a copy of `prod/shared/openapi.json`, made by `make ios` and
  not committed. When the API changes, run `make openapi` (a server test
  fails until you do), then `make ios`. Xcode downloads the generator and
  its runtime (Swift packages) the first time; **the first time you open the
  project, Xcode asks you to trust the generator plugin: choose "Trust &
  Enable"**. Command-line builds (`make ios-build`, `make ios-test`) work
  only after that.
- **Looking at screens from the terminal (Debug builds only):** the app
  starts signed in with a token passed at launch, e.g.
  `SIMCTL_CHILD_THREEDEN_DEV_TOKEN=<token> xcrun simctl launch 'iPhone 17' com.threeden.Threeden`
  (get a token by signing in with `"client": "ios"`). The Simulator keeps its Keychain between runs;
  to start signed out, sign out in the app or erase the Simulator. The app reads `API_BASE_URL` through Info.plist,
  which XcodeGen writes from `project.yml` (so `Info.plist` isn't committed
  either).
- **Firewall:** if macOS's firewall is on, allow incoming connections for
  OrbStack or Docker, or the phone can't reach port 8080.
- **Tests:** ⌘U in Xcode, or `make ios-test` from `prod/` (Swift Testing, in
  `prod/ios/ThreeDenTests/`; they use a fake server, so the Docker stack
  needn't be running). It uses the iPhone 17 Simulator; pick another with
  `make ios-test IOS_SIM="iPhone 16"` (`xcrun simctl list devices` lists
  them). `make ios-build` just builds.
- **App icon:** the demo's icon (`icons/icon-512.png`) redrawn at 1024 × 1024,
  the one size iOS needs. Its design is `prod/ios/app-icon/app-icon.html`;
  `make ios-icon` draws it (Chromium, in the browser-check container) into
  `ThreeDen/Assets.xcassets/AppIcon.appiconset/AppIcon.png`, which is
  committed, so you only run it after changing the design.

## 9. Other pieces

- **Makefile shortcuts** (Cycle 1 adds them in `prod/Makefile`; run them
  from `prod/`):

  | Command | Does |
  |---|---|
  | `make` or `make help` | list the commands |
  | `make up` | start the stack in the background |
  | `make down` | stop it (data kept) |
  | `make build` | rebuild the API image (after `uv add`) |
  | `make logs` | follow the API's and the worker's logs |
  | `make migrate` | `alembic upgrade head` |
  | `make revision m="add events"` | new autogenerated migration |
  | `make openapi` | write the API description to `shared/openapi.json` (then `make ios`) |
  | `make test` | pytest in the container, against a separate test database |
  | `make e2e` | browser checks of the web app (Chromium in Docker) against the running stack |
  | `make make-account` | make an account from the terminal (it asks for each field, the password hidden); works when sign-up is invite-only |
  | `make psql` | a database prompt |
  | `make seed` | load two demo groups and their people (password `password`) |
  | `make reset-db` | delete the database and start fresh |
  | `make check` | `check-server` and `check-web` |
  | `make check-server` | Ruff lint and format check |
  | `make check-web` | ESLint, TypeScript, and the JS tests for `prod/web/`, in a Node container (about 80 seconds) |
  | `make format` | Ruff: format, then fix what it can |
  | `make prod-local` | the production stack (`compose.prod.yaml`: the `prod` API image, Caddy with HTTPS) at https://localhost:8443, next to the dev stack, with its own empty database |
  | `make prod-local-account` | make an account on it (its sign-up is invite-only, like the testing server's) |
  | `make prod-local-down` | remove it, with its database and images |
  | `make ios` | copy the API description into the app and regenerate the Xcode project |
  | `make ios-build` | build the app for the Simulator |
  | `make ios-test` | iOS unit tests in the Simulator |

- **Which version is running:** `prod/shared/version.json` (the middle
  number is the cycle: 0.6.x is Cycle 6) is shown in the web app's footer
  ("3den 0.6.0"; both versions if
  the web and server differ), in `/api/health`, and in the iOS app (on the
  sign-in screen and in Me → This app, with the time it was built and the
  server's version). Caddy tells browsers to check for changed files on every
  load (`Cache-Control: no-cache`), so a reload always gets the newest web
  app. After changing the version: `make openapi`, then `make ios`.
- **Linting:** Ruff for Python (format and lint), ESLint 9 and TypeScript 5.9
  for `prod/web/` (pinned in `prod/web/package.json`; they run in a Node
  container with their packages in a Docker volume, so nothing is installed
  on the Mac), Xcode's own warnings for Swift. The prototype keeps its own
  `npm run check` in `prototype/`.
- **Browser tests:** the prototype's Playwright tests in `prototype/tests/` keep using
  demo mode. Production checks are in `prod/e2e/` and run with `make e2e`, in
  Microsoft's Playwright image (Chromium) on the compose network, so they
  open `http://web:8080`. `web_auth.py` checks signing up and in (each run
  makes an account `web.check<number>`); `web_events.py` checks groups,
  events, and RSVPs as Leo and Maya in two browsers (run `make seed` first);
  `web_groups.py` makes a group as Maya, invites and promotes Leo, asks to
  join Mutual Aid, then deletes the group. On a failure,
  `docker compose run --rm -v /some/folder:/x -e SCREENSHOTS=/x e2e python3 web_groups.py`
  keeps screenshots.
- **Debugging Python from VS Code (optional):** start the API with `debugpy`
  listening on port 5678, published to localhost only, and attach with a
  "Remote Attach" launch configuration. Cycle 1 can add this if you want it.
- **Android (later):** Android Studio. The emulator reaches the Mac at
  `http://10.0.2.2:8080`.

## 10. Daily routine

```bash
git pull
cd prod
make up              # or: docker compose up -d
make migrate         # if anything new came in
make logs            # watch the API while you work
# … work …
make test
git commit / git push   # then check the ✓ on GitHub (Actions tab)
make down            # when you're done for the day (optional)
```

## 11. When something's wrong

| Problem | Try |
|---|---|
| `docker: command not found` | OrbStack or Docker Desktop isn't running, or isn't installed |
| `no configuration file provided` or `make: *** No rule` | run it from `prod/`, not the repo root |
| 502 right after `make up` | the API is still starting; wait about 10 seconds (`make logs` shows "Application startup complete") |
| Port 8080 or 5432 already in use | `lsof -i :8080`; stop the other program, or change the port in `prod/compose.yaml` |
| API can't reach the database | `docker compose ps` (is `db` healthy?); check `DATABASE_URL` in `prod/.env` |
| "relation does not exist" | `make migrate` |
| A package is missing in the container | `docker compose build api` after `uv add` |
| "Too many tries" (429) while testing | the sign-in and sign-up rate limits are in memory: `docker compose restart api` resets them |
| "Missing Origin header" (403) | a request with the session cookie but no `Origin`, which only a script (curl) sends: add `-H "Origin: http://localhost:8080"` |
| The web app shows demo accounts at `localhost:8080` | it's in demo mode: "Use the 3den server instead" at the bottom of the sign-in screen |
| iPhone can't connect | same Wi-Fi? Local Network permission allowed? macOS firewall? Try `http://<mac>.local:8080/api/health` in Safari on the phone |
| Xcode says files are missing | `make ios` to regenerate the project |
| Signing team or bundle ID reset in Xcode | set them in `prod/ios/Config/Local.xcconfig`, then `make ios` |
| "Application failed preflight checks" / Simulator "Busy" | the Simulator was still booting; run the tests again (`make ios-test` waits for it) |
| `make seed`: "a username or email it uses is already taken" | an account you made has a demo username (`leo`, `maya`, …); use another name, or `make reset-db` |
| `test_shared_openapi_is_up_to_date` fails | the API changed: `make openapi`, then `make ios` |
| Xcode: "OpenAPIGenerator must be enabled before it can be used" | open the project in Xcode and choose "Trust & Enable" for the plugin (Xcode shows it as a build error with that button) |
| "…’s account is on the 3den server" when signing in | the page is in demo mode (the stack was down when it loaded, or demo mode was picked): `make up`, reload, or "Use the 3den server" |
| The web app shows no groups in server mode | `make seed`, then sign in as `leo` (password `password`) |
| Start completely fresh | `docker compose down -v`, then `make up && make migrate && make seed` |
