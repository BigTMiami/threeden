# 3den: development plan 2

Status: **in progress** (started Nov 28, 2026). Cycle 5's steps 5.2 and
5.3 approved; the prototype stays where it is for now.

Plan 1 ([dev_plan_1.md](dev_plan_1.md)) built the stack, accounts, and one
real feature (group events and RSVPs) on the web and iOS. Plan 2 aims at a
**pilot with people you know**: they can make their own groups, invite each
other, plan events, hear about what changed, and use it away from your
home Wi-Fi. That's most of architecture.md §13's P1 list for groups and
events. Tasks, homepages, and messages come in plan 3.

Background: [architecture.md](architecture.md) for the design,
[development_setup.md](development_setup.md) for the tools and commands,
[prod/README.md](../prod/README.md) for how server mode fits into the web
app.

**Who does each step:** 🧑 **You** (choosing, paying for things, testing on
your phone, reviewing) and 🤖 **Claude** (code, config, tests, docs, and the
checks it can run). As in plan 1, Claude commits only when you ask, and each
cycle ends with "try it" and "review and commit" steps for you.

File paths are relative to `prod/` unless they say otherwise. Progress:
change ⬜ to ✅ as steps are done.

---

## Looking back on plan 1 (step 4.15)

Claude's notes, to add to or correct:

- **What worked:** small cycles, each ending in something to try; a fake
  server in the iOS tests; Playwright in Docker, so nothing extra is
  installed on the Mac; the copy-into-local-state seam in `web/js/api/sync.js`,
  which got the prototype's views working on server data without rewriting
  them.
- **What was slow or confusing:**
  - Demo mode and server mode are easy to mix up. Your Tony account ended up
    in demo mode, and an old copy of the JavaScript in Safari hid the new
    features. Fixed with the footer's version number and `Cache-Control:
    no-cache`, but a single mode for the production web app would be simpler
    (Question 4).
  - The RSVP buttons were hard to find on the web, because the prototype's
    homepage only offers them for invitations. Server-built "Home" responses
    (§13's P1 row) would let the web and iOS show the same "what needs you"
    list.
  - Xcode's plugin-trust step blocked the first iOS build until you clicked
    it. It's a one-time step per Mac (your laptop will ask too).
  - `make test` took anywhere from 4 to 47 seconds, mostly Argon2 on a busy
    Docker VM. Cheaper Argon2 settings in tests would make it steady.
  - Nothing checks the code when it's pushed: the checks only run when
    someone remembers to.
- **What to change:** CI first (Cycle 5); bump `shared/version.json` with
  every hand-over; keep one browser test per feature; and write the design
  note, then wait for your OK, before building (plan 1's Cycle 4 note and
  build happened in one go).

## Questions for you

1. **Order and scope.** Is the order below right for your pilot? The main
   alternative is putting the testing server (Cycle 8) first, so friends can
   try things as they're built.
2. **Paying for things.** Cycle 8 needs an AWS account (an EC2 instance about
   the size of t4g.small, about $15 a month, plus S3) and a domain name for
   HTTPS. Push notifications on iPhone (Cycle 9) and TestFlight need the
   Apple Developer Program ($99 a year). Without that, Cycle 9 does the bell
   and email only, and friends can't install the app on their phones yet.
3. **Move the prototype now?** Cycle 5 can move it into `prototype/` (default),
   or leave it at the root for later.
4. **Demo mode in the production web app.** Keep it (default: it's the
   reference for what's not built yet), or drop it once the pilot starts, so
   `prod/web` is server-only and the prototype stays the demo.
5. **Who's in the pilot, and when?** A rough date and group (your household?
   a club?) helps pick which modules come right after this plan.

**Answers (Nov 28):**

- 1, Order: as below (the default).
- 2, Paying: open; needed before Cycle 8 (AWS, a domain) and Cycle 9 (the
  Developer Program, for push).
- 3, Prototype: wait; it stays at the root, so step 5.4 is skipped for now.
- 4, Demo mode: kept (the default) until the pilot starts.
- 5, Pilot: open; needed before planning dev_plan_3.md.

---

## Cycle 5: Foundations

**Done when:** every push to GitHub runs the checks and `make test` is
quick and steady.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **5.1** Answer the questions above | 🧑 You | Answers written here |
| ⬜ | **5.2** GitHub Actions: Ruff and pytest (with a Postgres service), the web checks and JS tests, and the browser checks (compose up, seed, `make e2e`). The iOS tests stay local for now (macOS runners cost more) | 🤖 Claude | A push shows green checks; a broken test shows red |
| ⬜ | **5.3** Cheaper Argon2 settings for tests only | 🤖 Claude | `make test` under 10 seconds, run after run |
| ⏸️ | **5.4** Later (Question 3): move the prototype into `prototype/`, with its own checks, Playwright tests, and cloudflare-deploy.md updated | 🤖 Claude | Its `npm run check` and tests pass from the new folder |
| ⬜ | **5.5** Review and commit | 🧑 You | Committed; CI green |

## Cycle 6: Your own groups

So far the only groups are the two seeded ones. A pilot needs people to make
groups and bring others in.

**Done when:** you make a group on the web, send Leo an invite link, Leo
joins on the phone, and you make him an admin, with the change in the audit
log.

| | Step | Who | Done when |
|---|---|---|---|
| ⬜ | **6.1** Design note (added here): tables (`invites`, `join_requests`, `audit_log`), endpoints (create and edit a group, invite links that expire, join, ask to join, leave, change roles, remove someone), and the web and iOS screens they replace | 🤖 Claude | Note written |
| ⬜ | **6.2** Read the note and approve or adjust it | 🧑 You | Approved |
| ⬜ | **6.3** Migrations, models, endpoints, with the permission checks from `shared/permissions.json` (`editDetails`, `manageMembers`) and an allowed and a denied test for each | 🤖 Claude | `make test` passes |
| ⬜ | **6.4** Audit log for role changes, ownership transfer, removing members, and deleting a group | 🤖 Claude | Tests show the rows |
| ⬜ | **6.5** Web server mode: New group, the group's Members and Roles settings, and the invite page (`#join-<code>`) use the API | 🤖 Claude | A browser check: make, invite, join, promote |
| ⬜ | **6.6** iOS: New group, Members (with roles), share an invite link, and open one (a `threeden://` link until there's a domain) | 🤖 Claude | Builds; tests pass |
| ⬜ | **6.7** Try it: make a group as Tony on the web, invite Leo, join on the phone, make him an admin | 🧑 You | Works |
| ⬜ | **6.8** Review and commit | 🧑 You | Committed |

## Cycle 7: Making and editing events

**Done when:** Maya makes an event on the web, Leo sees it on the phone after
a refresh, both edit it at once, and the second save is told about the first
instead of overwriting it.

| | Step | Who | Done when |
|---|---|---|---|
| ⬜ | **7.1** Design note: who may create and edit (the prototype's rules: hosts, the group for group events, moderators; or a new `createEvents` permission), invitations, capacity and the waitlist, soft delete (`deleted_at`), and the conflict screens | 🤖 Claude | Note written |
| ⬜ | **7.2** Approve or adjust | 🧑 You | Approved |
| ⬜ | **7.3** `POST /spaces/{id}/events`, `PATCH` and `DELETE /events/{id}` (with `version`; 409 shows both versions), invitees, waitlist | 🤖 Claude | `make test` passes |
| ⬜ | **7.4** Web: the calendar's and Upcoming events' new and edit forms, in server groups, save through the API; "Someone else changed this: see theirs, or keep yours" | 🤖 Claude | A browser check with two people editing |
| ⬜ | **7.5** iOS: New event, Edit, Delete, and the same conflict choice | 🤖 Claude | Builds; tests pass |
| ⬜ | **7.6** Try it on the web and the phone, including editing at the same time | 🧑 You | Works |
| ⬜ | **7.7** Review and commit | 🧑 You | Committed |

## Cycle 8: The testing server

**Done when:** `https://<your test domain>` serves 3den from EC2, the iPhone
app's Release build talks to it, and a push to `main` deploys it.

| | Step | Who | Done when |
|---|---|---|---|
| ⬜ | **8.1** Create the AWS account (or pick one), buy or choose the domain, and give Claude a way to run the AWS CLI (an IAM user for this) | 🧑 You | `aws sts get-caller-identity` works |
| ⬜ | **8.2** Production images: the API without `--reload`, with several workers; `compose.prod.yaml`; Caddy with automatic HTTPS for the domain | 🤖 Claude | Runs locally with the production settings |
| ⬜ | **8.3** The EC2 instance (infrastructure_review.md's choice), its security group, Postgres on the instance with nightly backups to S3, and secrets outside the repo | 🤖 Claude | `https://…/api/health` answers |
| ⬜ | **8.4** GitHub Actions deploy: build images, push them to GHCR, and on the server pull, migrate, restart | 🤖 Claude | A push to `main` shows up on the server |
| ⬜ | **8.5** Keep it private while testing: Cloudflare Access (or a simple allow list) | 🤖 Claude + 🧑 You | Only invited people get in |
| ⬜ | **8.6** iOS Release configuration pointing at the server; TestFlight, if you joined the Developer Program | 🤖 Claude + 🧑 You | The phone works away from home |
| ⬜ | **8.7** Try it from your phone on cellular, and from the laptop | 🧑 You | Works |
| ⬜ | **8.8** Review and commit | 🧑 You | Committed |

## Cycle 9: Notifications

**Done when:** when Maya makes an event in Juniper, Leo gets it in the bell
on the web and in the app, and by email; and, with the Developer Program, as
a push notification on his phone.

| | Step | Who | Done when |
|---|---|---|---|
| ⬜ | **9.1** Design note: change events from the services, the `notifications` table, grouping (the prototype's three-day rule), what people can turn off (the prototype's notification settings), the worker (a Postgres-backed queue, so no new service), and email (Mailpit locally; a provider like SES on the server) | 🤖 Claude | Note written |
| ⬜ | **9.2** Approve or adjust | 🧑 You | Approved |
| ⬜ | **9.3** Worker container, notifications, and the API for the bell (list, mark read) | 🤖 Claude | `make test` passes |
| ⬜ | **9.4** Web: the bell in server mode; iOS: a notifications list and badge | 🤖 Claude | Browser check and iOS tests pass |
| ⬜ | **9.5** Email through Mailpit locally (`localhost:8025` to read it), then the provider on the testing server | 🤖 Claude | Emails arrive |
| ⬜ | **9.6** If in the Developer Program: APNs push for iOS | 🤖 Claude + 🧑 You | A push reaches your phone |
| ⬜ | **9.7** Try it, review and commit | 🧑 You | Committed |

## Cycle 10: Live updates

**Done when:** Leo answers on the phone and Maya's open web page changes
within a second, with no reload.

| | Step | Who | Done when |
|---|---|---|---|
| ⬜ | **10.1** Design note: the WebSocket (`/api/v1/live`, signed in with the session), what it sends (the same change events as notifications), Postgres LISTEN/NOTIFY to reach every API worker, and catching up after a dropped connection | 🤖 Claude | Note written |
| ⬜ | **10.2** Approve or adjust | 🧑 You | Approved |
| ⬜ | **10.3** The endpoint, through Caddy, with tests for who receives what (never something you can't see) | 🤖 Claude | `make test` passes |
| ⬜ | **10.4** Web: `sync.js` applies changes as they arrive (replacing the prototype's between-windows sync for server groups); iOS: listens while the app is open and refreshes when it comes back | 🤖 Claude | A browser check with two people; iOS tests |
| ⬜ | **10.5** Try it, review and commit | 🧑 You | Committed |
| ⬜ | **10.6** Look back together, and outline dev_plan_3.md | 🧑 You + 🤖 Claude | Outlined |

## After this plan

Candidates for dev_plan_3.md, depending on the pilot:

- **Server-built Home:** one "what needs you" response (events to answer,
  tasks, new posts) for the web homepage and the iOS first tab.
- **Tasks and assignments**, the second core loop.
- **Group homepages from the server:** tabs and modules with `jsonb` data, so
  the web editor saves to the server.
- **Board and Forum**, then **Messages and Chat** (on the WebSocket from
  Cycle 10).
- **The calendar feed** (`/cal/<token>.ics`) and **Web Push**.
- **Passkeys**, and emailed sign-in links for recovery.
- **Android**, once the API settles.
