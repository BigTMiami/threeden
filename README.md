# 3den

3den is a home for groups of people who know each other and meet: a
household, a tenants union, a band, a mutual aid network, a family, a class,
a book club. Today those groups spread across group chats, shared
calendars, documents, spreadsheets, and email. 3den puts the group's page,
its events, its conversations, its tasks, and its files in one place, with
no ads, no data brokers, and no bots.

Each person also has a private homepage that pulls together what's theirs
from every group (events they're going to, tasks assigned to them), and a
public blog.

## What's here

| Folder | What it is |
|---|---|
| [`prod/`](prod/README.md) | The real 3den: the API server (Python, FastAPI, Postgres), the web app, and the iPhone app (SwiftUI), run locally with Docker Compose |
| [`prototype/`](prototype/README.md) | The clickable prototype: every feature, in plain HTML, CSS, and JavaScript, with demo data in the browser and no server. It's the reference for how things should look and behave |
| [`docs/`](docs/) | The architecture, the development setup, and the plans that build `prod/`, cycle by cycle |

## Where it stands

- **The prototype** is feature-complete as a design. Everything it does is
  described in [prototype/README.md](prototype/README.md), and the ideas
  behind it are in [prototype/DESIGN.md](prototype/DESIGN.md).
- **Production** is being built in short cycles, from
  [docs/dev_plan_1.md](docs/dev_plan_1.md) and now
  [docs/dev_plan_2.md](docs/dev_plan_2.md). It works today on a Mac:
  - accounts and signed-in devices
  - making groups, inviting people, joining, and roles
  - group events and calendar entries: making, editing (with "someone
    else changed this"), deleting with Undo, RSVPs, and a waitlist
  - on the iPhone, a Home tab with what needs you and what's coming up

  Next is a testing server on AWS, then notifications, then live updates.

## Quick start

**Production** (needs Docker Desktop; the iPhone app also needs Xcode). See
[docs/development_setup.md](docs/development_setup.md) for the full setup.

```sh
cd prod
cp .env.example .env    # once
make up                 # the stack: Postgres, the API, and the web app
make migrate seed       # the database, with the demo groups
# then open http://localhost:8080
```

`make` lists every command, such as `make test` and `make e2e`. For the
iPhone app, run `make ios`, then open `prod/ios/ThreeDen.xcodeproj` in Xcode.

**Prototype** (nothing to install):

```sh
cd prototype
python3 -m http.server 8765
# then open http://localhost:8765/index.html
```

## Docs

- [docs/architecture.md](docs/architecture.md): how the real service is put
  together, and why.
- [docs/development_setup.md](docs/development_setup.md): the tools, the
  commands, and how code gets from your editor to a running app.
- [docs/dev_plan_2.md](docs/dev_plan_2.md): what's being built now.
- [prod/README.md](prod/README.md): what's in `prod/`, and how server mode
  fits into the web app.
- [prototype/README.md](prototype/README.md),
  [prototype/DESIGN.md](prototype/DESIGN.md), and
  [prototype/HANDOFF.md](prototype/HANDOFF.md): the prototype in detail.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md),
and, for security problems, [SECURITY.md](SECURITY.md).

## License

GNU Affero General Public License, version 3 or later ([LICENSE](LICENSE)).
