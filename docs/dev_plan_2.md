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
| ✅ | **5.2** GitHub Actions (`.github/workflows/prod-checks.yml`): the stack in Docker as on a Mac, then Ruff, the web checks and JS tests, pytest, and the browser checks (seed, `make e2e`). The iOS tests stay local for now (macOS runners cost more). *Green from fd9db16 on (the first run's failure was a timing problem in `web_auth.py`)* | 🤖 Claude | A push shows green checks; a broken test shows red |
| ✅ | **5.3** Cheaper Argon2 settings for tests only (`tests/conftest.py`): 78 tests in about 1.2 seconds, three runs in a row | 🤖 Claude | `make test` under 10 seconds, run after run |
| ⏸️ | **5.4** Later (Question 3): move the prototype into `prototype/`, with its own checks, Playwright tests, and cloudflare-deploy.md updated | 🤖 Claude | Its `npm run check` and tests pass from the new folder |
| ✅ | **5.5** Review and commit | 🧑 You | Committed; CI green |

## Cycle 6: Your own groups

So far the only groups are the two seeded ones. A pilot needs people to make
groups and bring others in.

**Done when:** you make a group on the web, send Leo an invite link, Leo
joins on the phone, and you make him an admin, with the change in the audit
log.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **6.1** Design note (below): tables (`invites`, `join_requests`, `audit_log`), endpoints (create and edit a group, invite links that expire, join, ask to join, leave, change roles, remove someone), and the web and iOS screens they replace | 🤖 Claude | Note written |
| ✅ | **6.2** Read the note and approve or adjust it | 🧑 You | Approved |
| ✅ | **6.3** Migrations, models, endpoints, with the permission checks from `shared/permissions.json` (`editDetails`, `manageMembers`) and an allowed and a denied test for each. *Migration 0004; `app/spaces/access.py`, `manage.py`, `joining.py`; `tests/test_groups.py` (26 tests, 104 in all)* | 🤖 Claude | `make test` passes |
| ✅ | **6.4** Audit log for role changes, ownership transfer, removing members, and deleting a group. *Also permission, access, and invite link changes; each entry reads as a sentence (`app/spaces/audit.py`)* | 🤖 Claude | Tests show the rows |
| ✅ | **6.5** Web server mode: New group, the group's Members and Roles settings, and the invite page (`#join-<code>`) use the API. *`web/js/api/groups-api.js`; also Security's invite expiry, Leave / Hand over / Delete, Ask to join on public groups, and History in Members. `e2e/web_groups.py`: 16/16* | 🤖 Claude | A browser check: make, invite, join, promote |
| ✅ | **6.6** iOS: New group, Members (with roles), share an invite link, and open one (a `threeden://` link until there's a domain). *Groups tab +: New group, Join with a link (paste a web link or code); a group's Members screen; 52 tests (10 new)* | 🤖 Claude | Builds; tests pass |
| ✅ | **6.7** Try it: make a group as Tony on the web, invite Leo, join on the phone, make him an admin (steps below) | 🧑 You | Works |
| ✅ | **6.8** Review and commit. *fd9db16; fixes in d0a8180 (0.6.4): syncing after signing out on a group's page, the invite link shown at once, Manage members in the directory, and the iPhone app icon* | 🧑 You | Committed |

**Trying it (step 6.7).** Version 0.6.0. Run `make migrate` and `make seed`
first, and `make ios` before building the app.

1. On the Mac, open `http://<your-mac-name>.local:8080` (not `localhost`, so
   the link works from the phone) and sign in as Tony. Groups → New group
   (or `#new-group`): give it a name, Create group.
2. In the group, Settings (the gear) → Members → **Invite link** → Copy.
   Send it to yourself (Messages, Notes…) so it's on the phone.
3. On the iPhone, in the 3den app, sign in as Leo (password `password`).
   Groups → **+** → **Join with a link** → Paste. It shows who invited him
   and the group; **Join**. (Opening the link in Safari works too: that's
   the web app's invite page.)
4. Back on the Mac: Members → Leo's role → **Admin** → **Save changes**.
   History, at the bottom of Members, says "Tony … made Leo L an admin".
5. On the phone, pull to refresh the group's Members screen (the person
   icon at top right of the group): Leo is an Admin, and now sees the
   invite link controls.

### Design note for Cycle 6 (step 6.1)

**The rules come from the prototype**, so the web looks and behaves as it
does now. The prototype doesn't enforce them (the UI just hides buttons);
the server does.

How people join is the prototype's `space.joining`, separate from who can
see the group (`visibility`):

| `joining` | Means | Who sees the invite link |
|---|---|---|
| `open` | Anyone can join, right away (public groups) | Admins |
| `request` | People ask; an admin says yes | Admins |
| `invite` (default for new groups) | Any member can share the invite link | Every member |
| `admins` | Only admins bring people in | Admins |

Whatever the setting, a live invite link lets its holder join, so an admin
controls a link by making a new one or turning it off. Admins and the
owner are "admin or above" below; `manageMembers` and `editDetails` are
permissions from `shared/permissions.json`, which a group can change.

**Tables (migration 0004)**

- `spaces` gains `joining` (default `invite`) and `invite_expiry` (`never`,
  `1d`, `7d`, `30d`; the prototype's Security tab setting, default `30d`).
  Seeded: Juniper is private and invite only; Mutual Aid is public, ask to
  join.
- `invites`: `id`, `space_id`, `code` (12 random letters and digits, unique),
  `created_by`, `created_at`, `expires_at` (empty for never), `revoked_at`.
  One live link per group (a partial unique index). A new group gets one;
  so does switching to `invite`.
- `join_requests`: `space_id`, `account_id` (together the key), `created_at`.
  Accepting makes a membership and deletes the request; declining or
  withdrawing deletes it.
- `audit_log`: `id`, `space_id` and `space_name` (kept after a group is
  deleted, so no foreign key), `actor_id`, `action`, `target_id`, `details`
  (`jsonb`: from and to), `created_at`. Actions: `role_changed`,
  `ownership_transferred`, `member_removed`, `group_deleted`,
  `permission_changed`, `access_changed` (visibility, joining, invite
  expiry), `invite_link_reset`, `invite_link_turned_off`. Joining and
  leaving aren't audited (the member list shows them).

**Endpoints** (under `/api/v1`; each gets an allowed and a refused test)

| Endpoint | Does | Who |
|---|---|---|
| `POST /spaces` | Make a group (name, description, visibility, joining); you're its owner | Anyone signed in |
| `GET /spaces/{id}` | One group, with your role (none if you're not in it), its joining, and its permission changes | Members; anyone for a public group; 404 otherwise |
| `PATCH /spaces/{id}` | Name, description, visibility, joining, invite expiry; with `version` (409 if someone saved first) | `editDetails` |
| `PATCH /spaces/{id}` with `permissions` | The Roles tab's table | Admin or above |
| `DELETE /spaces/{id}` | Delete the group, its events, and its members' places in it | The owner |
| `GET /spaces/{id}/invite` | The live link (`code`, `expires_at`), or none | The table above |
| `POST /spaces/{id}/invite` | A new link (the old one stops working) | Admin or above (`manageMembers`) |
| `DELETE /spaces/{id}/invite` | Turn the link off | Same |
| `GET /invites/{code}` | What the link is for: group name, description, member count, who made the link, when it expires, whether you're in already | Anyone, even signed out (rate limited); 404 if it's wrong, expired, or off |
| `POST /invites/{code}/accept` | Join as a member (already in: nothing changes) | Anyone signed in |
| `POST /spaces/{id}/join` | `open`: join; `request`: ask | Public groups only (private: 404); 403 for `invite` and `admins` |
| `DELETE /spaces/{id}/join` | Take back your request | You |
| `GET /spaces/{id}/join-requests` | Who's asking | `manageMembers` |
| `POST /spaces/{id}/join-requests/{account}/accept`, `DELETE /spaces/{id}/join-requests/{account}` | Say yes, or no | `manageMembers` |
| `PATCH /spaces/{id}/members/{account}` | Make someone an admin or a member | Admin or above; never the owner, never yourself (the prototype's `canManageMember`) |
| `DELETE /spaces/{id}/members/{account}` | Remove someone; or, for yourself, leave | Others: `manageMembers`, never the owner, and a member can't remove an admin. Yourself: anyone but the owner (409: "Make someone else the owner first, or delete the group") |
| `POST /spaces/{id}/owner` | Hand the group to another member; you become an admin | The owner |
| `GET /spaces/{id}/audit` | The last 100 changes, newest first | Admin or above |

Refusals are the usual `{"detail": "…"}` sentences. The invite code is
shown to people, so it's stored as it is; it's 12 characters from 31 (about
60 bits), and guesses are rate limited per address.

**The web, in server groups** (each place calls the API, then syncs; demo
mode and local groups are unchanged):

- **New group** (`#new-group`), signed in to the server: makes it on the
  server and opens it. Its homepage gets the server copy's modules (Up next,
  Events, Calendar); anything else added stays in the browser, as the
  header says.
- **Settings › General** (name, description, who can see it, how people
  join) and **Security** (invite expiry) save through `PATCH`; **Roles**
  (the permission table) too.
- **Settings › Members**: the invite link from the server (Copy, QR code,
  New link, Turn off), join requests (Accept, Decline), and role changes
  and removals on Save. The "add by username" form is hidden for server
  groups for now, since adding someone without asking them should wait for
  notifications (Cycle 9); the link is the way in.
- **Leave, Transfer ownership, Delete** go to the API. The prototype's Undo
  isn't offered for server groups; a confirm step is, instead.
- **`#join-<code>`**: a code that isn't a local group's is looked up on the
  server. Signed out, it asks you to sign in or sign up first, then comes
  back to the invite.
- **Public groups you're not in**: opening one's link (`#<group id>`) shows
  it, with **Join** or **Ask to join**.
- **History**: Settings › Members shows the audit log to admins and the
  owner ("Maya made Leo an admin · 2 min ago").

**iOS**

- **Groups tab**: **+** makes a group (name, description, private or
  public); **Join with a link** takes a pasted invite link or code.
- **A group's page**: a **Members** screen (roles; make admin or member,
  remove; join requests to accept or decline), **Invite** (the system share
  sheet with the web link, so it works for people without the app), and
  **Leave**; for the owner, **Hand over** and **Delete**.
- **Opening a link**: `threeden://join/<code>` opens the app's invite screen
  (universal links need a domain, Cycle 8). A web invite link pasted into
  **Join with a link** works too.

**Not in this cycle**: inviting someone by username (it needs notifications,
Cycle 9), child accounts' parent approval (the prototype's `childRequests`),
and Undo for leaving.

## Cycle 7: Making and editing events

**Done when:** Maya makes an event on the web, Leo sees it on the phone after
a refresh, both edit it at once, and the second save is told about the first
instead of overwriting it.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **7.1** Design note: who may create and edit (the prototype's rules: hosts, the group for group events, moderators; or a new `createEvents` permission), invitations, capacity and the waitlist, soft delete (`deleted_at`), and the conflict screens. *Below, with four questions* | 🤖 Claude | Note written |
| ✅ | **7.2** Approve or adjust *(approved as written, with the four defaults)* | 🧑 You | Approved |
| ✅ | **7.3** `POST /spaces/{id}/events`, `PATCH` and `DELETE /events/{id}` (with `version`; 409 shows both versions), invitees, waitlist *(132 tests; migration 0005)* | 🤖 Claude | `make test` passes |
| ✅ | **7.4** Web: the calendar's and Upcoming events' new and edit forms, in server groups, save through the API; "Someone else changed this: see theirs, or keep yours" *(`web_event_editing.py`, 18 checks)* | 🤖 Claude | A browser check with two people editing |
| ✅ | **7.5** iOS: New event, Edit, Delete, and the same conflict choice *(62 tests)* | 🤖 Claude | Builds; tests pass |
| ✅ | **7.6** Try it on the web and the phone, including editing at the same time *(one fix: events in Groups didn't open on the phone; 0.7.2)* | 🧑 You | Works |
| ✅ | **7.7** Review and commit | 🧑 You | Committed |

### Design note for Cycle 7 (step 7.1)

Today the server has events (Cycle 4) but only reads them and takes RSVPs;
in a server group, the web's event editor still saves to the browser only.
This cycle makes, edits, and deletes events on the server, with the
prototype's rules, so the web looks and behaves as it does now.

**Questions for you** (the default is what this note assumes):

1. **Who makes events?** A new permission, `createEvents`, "Add events to
   the calendar", default **Member**, so a group can limit it to admins in
   Settings › Roles. (The prototype lets every member; this keeps that as the
   default.)
2. **Who edits a group event?** The prototype lets **any member** edit or
   delete an event the whole group can see (a shared household calendar:
   anyone can fix "Rent due"), while invite-only and public events are
   edited by their hosts. Default: keep that. The alternative: only the
   hosts and admins edit, whatever the visibility.
3. **The waitlist.** When a spot opens (someone leaves Going, or the host
   raises the capacity), the first person waiting moves up **automatically**
   (default). The prototype waits for the host to press "Let the next N
   in"; automatic is simpler and fairer, and needs no button.
4. **Repeating events.** Not this cycle (default): in a server group the
   editor's Repeat option is hidden, and existing events don't repeat. A
   repeating event needs exceptions ("not this week") and "this one or all",
   which is a cycle of its own.

**Who may do what** (the server's `allowed` on each event, so the web and
the app only show buttons that work):

| Action | Who |
|---|---|
| Make an event or entry | Members with `createEvents` (default: everyone) |
| Edit or delete one | Its host, its co-hosts, anyone with `moderate` (default: admins and the owner), and, for items the whole group sees (`visibility: group`, and every entry), anyone with `createEvents` |
| Add or remove co-hosts, invite people | The same people as editing |
| Answer (RSVP) | As now: anyone who can see the event |

The host (`created_by`) can't be removed; the owner of the group can
always edit, through `moderate`.

**What an event holds.** As in Cycle 4, plus:

- **Co-hosts**: a new `event_cohosts` table (`event_id`, `account_id`),
  shown with the host.
- **Invitees**: any account, in the group or not. The web's editor offers
  the group's members, plus an `@username` box, as now; a new
  `GET /api/v1/accounts/{username}` (signed in, rate limited) finds the
  person. Being invited lets you see the event; telling you about it is
  Cycle 9's notifications.
- **The waitlist**: an RSVP answer, `waitlist`, ordered by when you joined.
  "Join the waitlist" is offered only when the event is full; a Going
  answer when it's full is still refused (409, "It's full"). Lowering the
  capacity moves nobody off Going.
- `updated_by`, so the conflict screen can say who changed it.
- `deleted_at`: deleting hides the event everywhere at once (every query
  skips it, like `visible_to`), and **Undo** brings it back. Deleted events
  stay in the database; clearing them out is for later.

**Not this cycle** (hidden in the editor for server groups, still there in
demo mode): repeating events, cover photos (they need file storage, Cycle
8's S3), tags, time polls, guest links (`friendCodes`), photos and minutes,
a custom event page layout, shared and co-hosting groups, and events on
your personal calendar (still kept in the browser). Nobody is told about
changes until Cycle 9.

**Times.** The web and the app send `starts_at` and `ends_at` as times with
their offset, plus `time_zone` (the IANA name, from the browser or the
phone), as the server already stores them. An all-day item sends dates; the
server stores midnight to midnight in `time_zone`, as Cycle 4 does.

**Endpoints** (each with an allowed and a denied test):

| Endpoint | What it does |
|---|---|
| `POST /spaces/{id}/events` | Make an event or entry (201); `createEvents` |
| `PATCH /events/{id}` | Change some fields; send the `version` you started from |
| `DELETE /events/{id}` | Delete it (204) |
| `POST /events/{id}/restore` | Undo a delete |
| `PUT /events/{id}/rsvp` | As now, plus `waitlist`; leaving Going moves the first person waiting up |
| `GET /accounts/{username}` | Find someone to invite |

`EventOut` gains `cohosts`, `waitlist` (people, in order), `counts.waitlist`,
`updated_by`, `updated_at`, and `allowed {edit, delete}`.

**Editing at the same time.** `PATCH` sends only the fields you changed,
and the `version` you started from. If the event changed since then, the
server answers 409 with the event as it is now. The web and the app then
compare three copies: the one you started from, theirs, and yours.

- **Different fields** (you changed the place, Maya the time): your change
  is sent again on top of hers, without asking. Both stick.
- **The same field**: a dialog, "Maya changed this event while you were
  editing", lists each field both of you changed (hers and yours), with
  **Use mine** (send yours on top of hers) or **Use Maya's** (drop your
  changes to those fields).
- **Deleted meanwhile**: "Maya deleted this event", with **Put it back with
  my changes** or **Leave it deleted**.

**Web (server groups).** The event editor (Calendar, Upcoming events, and
the phone sheet), the `#new-event` page, dragging an event on the calendar,
the event page's title and time edits, and its host tools (co-hosts,
invitations) save through the API, like Cycle 6's group screens; Delete
keeps its Undo toast. A new `web/js/api/events-api.js`, and a browser check
with Maya and Leo editing the same event.

**iOS.** A group's events screen gets **+** (New event: title, all day,
start and end, place, notes, who can see it, capacity); an event's page gets
**Edit** and **Delete** (asks first, then offers Undo) when `allowed` says
so, Join the waitlist when it's full, and the same conflict dialog. Tests
with the fake server.

**Migration 0005**: `events.updated_by`, `events.deleted_at`,
`event_cohosts`, `waitlist` in the RSVP answers' check, and `createEvents`
in `shared/permissions.json` (default `member`).

**As built (0.7.1)**, where it differs from or adds to the note:

- The web makes a new event's id (a UUIDv7) and sends it with `POST`, so
  every screen keeps finding the event by the id it already has; sending
  the same one twice returns the first.
- `PATCH` takes `clear: ["capacity", "ends_at"]` to empty a field, because
  the iOS app's generated client can't send `null`.
- Co-hosts must be in the group (400 otherwise); invitees can be anyone.
- On the web, one watcher (`web/js/api/events-api.js`) sends every change
  to a server group's calendar, so the editor, dragging, #new-event, the
  event page and Delete/Undo all save to the server without their own code.
  The editor hides cover, repeat, tags, time polls and hosting groups in
  server groups; the event page hides Customize page, guest links, meeting
  notes and photos afterwards.
- Events made on the web in a server group before 0.7 were kept only in
  that browser; they stay there (delete them and make them again).
- iOS: + on a group's events screen, Edit and Delete (with Undo) on an
  event's page, Join the waitlist when it's full, and the same choice when
  someone else changed it. Inviting people and co-hosts are web-only for now.

## Cycle 7.5: Home on the iPhone

**Done when:** Leo opens the app and lands on Home. It shows what needs
him, like the web Dashboard on his homepage: a new event in Tony Group! he
hasn't answered, with the buttons right there, and what he's going to in
the next month. Tapping one opens its page.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **7.5.1** Design note: what Home shows, where it gets it (one new `GET /me/home`), and the tab bar. *Below, with four questions* | 🤖 Claude | Note written |
| ✅ | **7.5.2** Approve or adjust *(approved as written, with the four defaults)* | 🧑 You | Approved |
| ✅ | **7.5.3** `GET /api/v1/me/home`: needs you, and coming up, with tests for who sees what *(142 tests)* | 🤖 Claude | `make test` passes |
| ✅ | **7.5.4** iOS: the Home tab, first in the tab bar, with answering in place, pull to refresh, and links to events and groups *(69 tests)* | 🤖 Claude | Builds; tests pass |
| ✅ | **7.5.5** Try it on the phone, alongside the web Dashboard | 🧑 You | Works |
| ✅ | **7.5.6** Review and commit | 🧑 You | Committed |

### Design note for Cycle 7.5 (step 7.5.1)

The web's personal homepage ("My homepage", under Home) starts with the
**Dashboard**. It has four parts:

- **Coming up:** events in the next 30 days you're hosting, going to (or
  maybe), or invited to, each marked "You're going" or "You're hosting".
- **For you:** events to answer, invitations, join requests waiting for an
  admin, and unread messages and notifications.
- **Your tasks.**
- **Your groups**, on its full page only.

On a phone the web shows it as one card: the next thing coming up, with a
"3 for you" badge. The iPhone app has no Home: it opens on Coming up, which
lists every event in every group.

This cycle gives the app a Home tab with the parts of the Dashboard the
server knows about today, which are events, RSVPs and join requests. Tasks,
messages and notifications aren't on the server yet. They join Home when
they are, in Cycle 9 and plan 3. Home doesn't show an empty placeholder for
them now.

**Questions for you** (the default is what this note assumes):

1. **The tab bar.** Default: **Home · Groups · Me**, opening on Home. Coming
   up becomes Home's "Coming up" part, and its "All events" row opens
   today's full list. The alternative is four tabs, **Home · Coming up ·
   Groups · Me**, which keeps the full list one tap away.
2. **Where Home's lists come from.** Default: **one new request, `GET
   /api/v1/me/home`**, and the server decides what needs you. That is one
   request instead of one per group, and the rules are tested in one place.
   It also starts "Server-built Home" from *After this plan*, which the web
   Dashboard can switch to in plan 3. The alternative is that the app builds
   Home from the calls it already makes (your groups, then each group's
   events and join requests), with no server work. It's quicker to build,
   but it gets slower with every group you join.
3. **What "needs you" means.** Default, as on the web:
   - Events you can see in the next 30 days that you didn't make, host or
     answer. Invite-only events you were invited to come first.
   - For admins, people asking to join a group.
   - Your own requests that are still waiting, as "Waiting for 14 Juniper
     Lane to let you in", so you know they were sent.

   Calendar entries ("Rent due") never need an answer.
4. **Making things from Home.** Default: a **+** at the top right with
   "New event in…" and your groups where you may add events. It opens the
   same form as a group's +. The alternative is no + on Home, so you make
   events from a group's screen only.

**What Home looks like** (a plain list, in the app's style):

```
Home                                             +
Monday, November 30

FOR YOU · 3
  ┌DEC┐ Jam Blast · Sat 8:00 PM · Tony Group!
  └ 5 ┘ [👍 Going] [🤔 Maybe] [😢 Can't go]
  ┌DEC┐ House meeting · Wed 7:00 PM · 14 Juniper Lane
  └ 2 ┘ [👍 Going] [🤔 Maybe] [😢 Can't go]
  👥 2 people want to join Tony Group!             ›

COMING UP
  ┌DEC┐ Plumber (upstairs shower) · 1:00 PM        You're going
  └ 1 ┘ 14 Juniper Lane
  ┌DEC┐ Rent due · All day · 14 Juniper Lane       You added it
  └17 ┘
  All events in your groups                        ›
```

- "For you" shows three events, then "Show 4 more". When you answer one,
  it stays where it is with your answer filled in until you leave Home, as
  on the web. Then it moves to Coming up, or drops off if you said Can't go.
- Coming up's labels are "You're hosting", "You're going", "Maybe", "On
  the waitlist · #2", "Invited" (for invites you haven't answered), and
  "You added it" for a calendar entry you made.
- Tapping an event opens its page, the one from Cycle 7, with Edit and
  Delete for its hosts. Tapping a join request opens that group's Members.
- When there's nothing: "You're all caught up" under For you, and "Nothing
  in the next month" under Coming up, with a link to Groups.
- Home reloads when you pull down, when you come back to the tab, and when
  the app comes back to the front. An event changed or deleted on its page
  updates Home without a reload, as Coming up does now.

**`GET /api/v1/me/home`** (signed in; `?days=30`, at most 60):

```json
{
  "to_answer": [EventOut, …],       // needs you, soonest first
  "join_requests": [{ "space": SpaceBrief, "count": 2 }],
  "my_requests": [SpaceBrief, …],   // groups you asked to join
  "coming_up": [EventOut, …]        // yours, soonest first
}
```

- The server uses the same `visible_to` rule as everywhere else, so Home
  never shows an event you couldn't open. Tests cover:
  - another group's events
  - invite-only events you weren't invited to
  - deleted events
  - join requests for groups where you aren't an admin
- `EventOut` is the one the event page already uses, with `allowed`, so
  Home's rows need nothing new on the phone.
- No new tables and no migration.

**Not this cycle:**

- Tasks, messages and notifications: they come once the server has them.
- "Your groups" with what's new since your last visit: the Groups tab
  already lists them, and "new since" needs the server to record visits.
- Changing the web Dashboard: in server mode it already reads the synced
  events, and moving it to `/me/home` waits for plan 3.
- Editing which parts Home shows. The web has "Customize"; the phone can
  have it later.

Versions stay 0.7.x (0.7.3 and on) through this cycle; Cycle 8 starts 0.8.

**As built (0.7.3)**, where it differs from or adds to the note:

- The server's part is `server/app/events/home.py`, with tests in
  `tests/test_home.py`. "Needs you" leaves out events that have already
  started. Coming up keeps ones still going on.
- Under Coming up, an event still waiting under For you isn't listed a
  second time.
- On the phone, the Coming up tab became Home's "All events in your
  groups" (`UpcomingList`). Home loads your groups alongside `/me/home`,
  which it needs for + and for the Members links.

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

- **Server-built Home:** `GET /me/home` (Cycle 7.5) grows tasks and new
  posts, and the web Dashboard switches to it.
- **Tasks and assignments**, the second core loop.
- **Group homepages from the server:** tabs and modules with `jsonb` data, so
  the web editor saves to the server.
- **Board and Forum**, then **Messages and Chat** (on the WebSocket from
  Cycle 10).
- **The calendar feed** (`/cal/<token>.ics`) and **Web Push**.
- **Passkeys**, and emailed sign-in links for recovery.
- **Android**, once the API settles.
