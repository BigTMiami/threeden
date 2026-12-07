# 3den: notifications and live updates (Cycles 9 and 10)

Status: **Cycles 9 and 10 are done** (Dec 7: 0.10.0 tried and
committed; 0.10.1 fixed sharing invite links from the phone). The next plan
is drafted in [dev_plan_3.md](dev_plan_3.md). The bell, email and pushes all work from the
testing server and TestFlight (Dec 6). Cycle 9's design note was approved Dec 5, with all four defaults. Moved here Dec 4, 2026. These are Cycles 9 and 10
of [dev_plan_2.md](dev_plan_2.md), moved into their own document because
they need more background than the other cycles: email, Apple's push
service, and how the website hears about new things. Step numbers stay 9.x
and 10.x.

Background: [architecture.md](architecture.md) §5.2–5.4 (change events,
live updates, the worker) and §10 (notifications and delivery); the
prototype's `js/state/notifications.js`, `js/state/delivery.js`, and
`js/editor/notification-bell.js`.

**Who does each step:** 🧑 **You** and 🤖 **Claude**, as in dev_plan_2.md.
Claude asks before creating, changing, or deleting anything in AWS or in
your Apple account. File paths are relative to `prod/` unless they say
otherwise. Progress: change ⬜ to ✅.

| Cycle | What you get | Done when |
|---|---|---|
| **9. Notifications** | The bell, email, and iPhone push | Maya makes an event in Juniper; Leo hears about it in the bell (web and app), by email, and on his phone's lock screen |
| **10. Live updates** | Pages that change by themselves | Leo answers on the phone; Maya's open web page changes within a second, with no reload |

---

## Cycle 9: Notifications

### Steps

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **9.1** Design note, starting from the background below and the decisions at its end | 🤖 Claude | Note written |
| ✅ | **9.2** Approve or adjust | 🧑 You | Approved Dec 5: all four defaults |
| ✅ | **9.3** The worker container, the `notifications` table, change events from the services, and the bell's API (list, unread count, mark read) | 🤖 Claude | `make test` passes (190 tests, 0.9.0) |
| ✅ | **9.4** Web: the bell in server mode, checking every minute. iOS: a notifications list and the badge | 🤖 Claude | Browser check and iOS tests pass (0.9.1) |
| ✅ | **9.5** Email on your Mac, through Mailpit | 🤖 Claude | The email shows at `localhost:8025` (0.9.1) |
| ✅ | **9.6** SES for threeden.com: the domain, its DNS records, and a user that can only send. Changes AWS, so Claude asks first. Made Dec 6 with `infra/aws/ses_setup.sh testing` (its `--check` changes nothing); verified within minutes | 🤖 Claude + 🧑 You (OK) | SES shows threeden.com as verified |
| ✅ | **9.7** Email from the testing server (0.9.2, Dec 6: the test email reached the inbox) | 🤖 Claude | An email reaches your inbox, not spam |
| ✅ | **9.8** Apple: turn on push for the app ID, and make a push key (Dec 6: key NNNP8XU5B5, Sandbox & Production, is in Parameter Store as `APNS_KEY`, one line. The first key, 2JV375AJK2, was Sandbox only) | 🧑 You | The key's file is downloaded and its Key ID noted |
| ✅ | **9.9** Push: the app asks permission and sends its device token; the worker sends through Apple. Built in 0.9.3: `server/app/notifications/push.py` and `ios/ThreeDen/Notifications/Push.swift`. Dec 6: a push reached the phone from TestFlight, and tapping it opened the event. 0.9.4: the app's bell checks every minute while open. 0.9.5: a tapped push is marked read even when it starts the app | 🤖 Claude | A push reaches your phone from TestFlight |
| ✅ | **9.10** Try it, review and commit (Dec 6: you tried it all; your one change, Edit and Delete on the website's event page, is in 0.10.0) | 🧑 You | Committed |

**How 9.3 was built (Dec 5):**

- **The code** is in `server/app/notifications/`:
  - `notify.py` decides who hears about what.
  - `bell.py` groups lines by the three-day rule.
  - `routes.py` is the API.
  - `delivery.py` runs the jobs, and `app/worker.py` is the worker.
- **Tests:** 34 new tests in `server/tests/test_notifications.py`, covering
  each kind of notification and the people who must *not* hear about it.
- **Signing out doesn't delete the sign-in, it marks it ended.** So signing
  out deletes the phone's row in `devices` instead, and the worker only
  uses phones whose sign-in is still live.
- **Undo after deleting an event:** the "cancelled" email and push wait
  30 seconds, and Undo takes them back, along with the bell lines. The
  prototype's Undo button shows for 5 seconds.
- **The bell's pages:** for more lines, the app asks again with
  `until=<next>`, the time the page response gives.
- **The worker on the server** uses the API's image, with its own health
  check (a file it touches every few seconds). `deploy.sh` needs no change.
- **Until 9.5 and 9.9,** the worker marks every job "skipped".

**How 9.4 was built (Dec 5):**

- **Website:** `web/js/api/notifications-api.js` talks to the bell's API.
  - In server mode, the bell, Home's count, the mute button, and Account
    settings → Notifications all use the server.
  - When the unread count goes up, the page also reloads your groups, so a
    new event shows on the calendar without a reload.
  - Account settings shows the two server choices: email "As it happens"
    or "No emails", and which pushes the iPhone app gets.
- **iPhone app:**
  - A bell at the top right of Home, with the unread number beside it.
  - The list opens from the bell. Tapping a line opens the event, or for
    a join request, the group's members.
  - Me → Notifications has the same two settings as the website.
  - The number on the app's icon comes with pushes, in 9.9.
- **Checks:** a browser check (`e2e/web_notifications.py`) and 6 new iOS
  tests (85 in all).

**How 9.5 was built (Dec 5):**

- **Mailpit** runs in `compose.yaml` (version 1.34.0). Its page is at
  `http://localhost:8025`, on this Mac only.
- **The worker sends there** with `server/app/notifications/mail.py`. On the
  server, the same code sends to SES.
- **Each email** has the notification as its subject, an "Open the event"
  button, why you got it, how to stop, and "please don't reply".
- **Checks:** 5 server tests with a pretend mail server, and the browser
  check finds Leo's email in Mailpit.

### How a notification travels

```
Maya makes an event
  │
  ▼
API saves the event, and in the same transaction a "change event"
  │
  ▼
A notification row for each person who should hear (Leo, …)
  │
  ├──► the bell (web and app) reads these rows
  │
  └──► a delivery job for the worker
          │  checks Leo's settings (below)
          ├──► email, through SES (Mailpit on your Mac)
          └──► push, through Apple, to Leo's iPhone
```

- **One source.** The bell, emails, and pushes all come from the same rows,
  so they never disagree (architecture.md §10).
- **The worker** is a second container running the API's code with a
  different starting point. It takes jobs from a table in Postgres, so
  there's no new service to run. If email or Apple is slow or down, the
  API isn't held up, and the worker tries again later.
- **Modules don't send notifications themselves.** They only report what
  changed. The same rule as the prototype.

### The three-day rule (grouping)

From the prototype (`groupNotifications()` in `notification-bell.js`):
**the same kind of thing, about the same thing, from different people,
within three days of the newest one, shows as one line.**

- Instead of four lines ("Maya is going", "Sam is going", …), the bell shows
  one: **"Maya and 3 others are going to Potluck"**, with up to three faces.
- **Which kinds group:** likes, comments, replies, follows, RSVPs, friends,
  and photos. In this cycle, that's only **RSVPs**. Invitations, mentions,
  and new events always get their own line.
- **The window moves with the newest one.** A fifth RSVP two days after the
  fourth joins the same line. One four days later starts a new line.
- **Read and unread:** the line counts as unread if any of its rows is
  unread, and opening it marks them all read.
- **On the server:** one row per person per thing is still saved. Grouping
  happens when the list is read, as in the prototype, so changing the rule
  later needs no data changes.
- **On the phone (a proposal):** a grouped push replaces the earlier one on
  the lock screen, instead of adding another. Apple's `apns-collapse-id`
  does this, for example `rsvp:<event id>`.

### What people can choose (the prototype's settings)

From the prototype's Account settings → Notifications (`delivery.js`):

| Setting | Choices | Prototype's default |
|---|---|---|
| Phone notifications | On or off | Off until you say yes; first offered after your first Going |
| Which ones | Only things that need me, or Everything | Only things that need me |
| Per group | Same as above, Everything, Only things that need me, Nothing | Same as above |
| Quiet hours | Off, or from–to (22:00–08:00) | Off. When on, everything but reminders waits in the bell |
| Email | A weekly email, A daily email, As it happens, No emails | Weekly |
| Mute a group | The bell button in a group's header | Quiets new events and announcements; invitations and mentions still come |

**"Things that need me"** are invitations, mentions, assignments, changes
to an event you're in, friend requests, reports, and reminders. Group news,
such as a new event in a group, waits for the bell and the weekly email
unless you choose Everything. For 3den, new events count as needing you
(decided Dec 4, at the end).

### The bell on the website: checking every minute, then live in Cycle 10

Until Cycle 10, the website **polls**: it asks the server every so often.

- **Every 60 seconds,** while the tab is in front, the page asks for the
  unread count (`GET /api/v1/notifications/unread-count`). This is a tiny
  request.
- **Straight away** when you come back to the tab, so it's never stale when
  you look.
- **Not at all** while the tab is hidden. Browsers slow timers down there
  anyway.
- **The list itself** loads when you open the bell.
- **Load:** 50 people with 3den open is at most about one small request a
  second. The server won't notice.

**In Cycle 10,** the WebSocket tells the page "your notifications changed"
the moment it happens, and the 60-second timer goes. A slow check, every
5 minutes, stays in case the connection drops without anyone noticing.

**Not in this plan: notifications with the website closed** (Web Push).
These need a service worker, and on an iPhone, 3den added to the Home
Screen. The prototype has them; the server side comes in plan 3 ("After this
plan" in dev_plan_2.md). On iPhones, the app's push covers this.

### The bell in the iPhone app, and the badge

- **A notifications list,** like the website's bell, with the same grouping.
- **It refreshes** when the app opens or comes back to the front. There's
  no timer while it's open until Cycle 10.
- **The badge** (the red number on the app's icon) comes with each push:
  Apple's `badge` field, set to Leo's unread count. Opening the list sets it
  back to 0.
- **Tapping a push** opens the app at the event.

### Email on your Mac: Mailpit

Mailpit is a pretend mail server for development. It catches every email
3den sends and shows them on a web page. Nothing is ever delivered, so
test emails can't reach real people.

- **A new container** in `compose.yaml`, from the `axllent/mailpit` image
  (a pinned version).
- **The API and worker send to it** on port 1025, the same way they'll send
  to SES on the server. Only the address and password differ.
- **To read the emails:** open `http://localhost:8025`.
- **Tests** can check what was sent through Mailpit's API.
- **Docker downloads the image** the first time, like the others. Nothing
  to install on your Mac.

### Email on the testing server: Amazon SES

SES (Simple Email Service) is AWS's service for sending email from apps.

**Already in place:** your AWS account is out of SES's "sandbox". In the
sandbox, an account can only send to addresses it has verified, and only
200 emails a day. Your other projects already got production access in
us-east-1: 28,000 a day, 14 a second. So no request to AWS is needed.

**What 9.6 sets up** (Claude, with a script like `aws_groundwork.sh`, after
you say OK):

1. **threeden.com as a sending domain** ("domain identity"). This lets 3den
   send from any address at threeden.com, such as
   `3den <notifications@threeden.com>`.
2. **DKIM:** three DNS records that let inboxes check the email really came
   from us. SES adds them to Route 53 itself. Verification usually takes
   minutes, though AWS allows up to 72 hours.
3. **A "MAIL FROM" domain,** `mail.threeden.com`: two DNS records (MX and
   SPF) so bounces come back to SES and inboxes see SPF and the From
   address agree. Gmail and others trust such email more.
4. **DMARC:** one DNS record, `_dmarc.threeden.com`, saying what inboxes
   should do with email that fails these checks. It starts at `p=none`
   (just report), the setting AWS suggests to start with.
5. **Bounces and complaints:** SES's account-level suppression list, so an
   address that bounced or reported spam isn't sent to again. AWS reviews
   accounts whose bounce rate passes 5% or complaint rate passes 0.1%.
6. **A user that can only send email** (below).

Today threeden.com has no email records at all, so none of these clash
with anything.

**Why a separate user, not the server's role:** the server's containers
can't use its AWS role (IMDS hop limit 1, dev_plan_infrastructure.md
decision 4). So 3den sends through SES's **SMTP** interface, with a
username and password for an IAM user that can only send, and only from
threeden.com:

- **The password** goes in Parameter Store with the other secrets, and
  deploys pass it to the containers, as they do now.
- **The address:** `email-smtp.us-east-1.amazonaws.com`, port 587 with
  TLS. AWS limits port 25 on EC2, so not that one.
- **The same code** sends to Mailpit on your Mac and to SES on the server.
- **If the password leaks,** it can only send email as threeden.com.
  Deleting its key in IAM stops it at once.

**Replies:** threeden.com has no inbox, so emails say not to reply, and
link to the thing in 3den instead.

### Push to the iPhone app: how it works

Apple runs the only way to reach an iPhone's lock screen: the **Apple Push
Notification service (APNs)**. Our server never talks to the phone. It
asks Apple, and Apple delivers.

```
1. The app asks Leo: "3den would like to send you notifications."
2. iOS gives the app a device token: an address for 3den on this phone.
3. The app sends the token to our server, which saves it with Leo's account.
4. Something happens. The worker sends Apple the token and the message,
   signed with our push key.
5. Apple delivers it to Leo's phone.
6. If Leo deleted the app, Apple answers "410 Unregistered", and the
   server forgets that token.
```

- **When the app asks:** as in the prototype, after Leo's first Going, not
  the moment the app opens. People who are asked too early often say no,
  and then can only change it in iPhone Settings.
- **Tokens change** when the app is reinstalled, the phone is restored from
  a backup, or it's a new phone. So the app sends its token every time it
  starts.
- **Two Apple servers:**
  - `api.sandbox.push.apple.com` for apps run from Xcode
  - `api.push.apple.com` for TestFlight and the App Store

  The app tells the server which one its token belongs to.
- **The push key:** a small file (`.p8`) from your Apple developer account.
  The worker uses it to sign a short pass for Apple (a JWT), made fresh
  every 20 to 60 minutes, as Apple requires. One key works for all your
  apps and both servers.
- **The key file is a secret.** It goes in Parameter Store, like the
  database password, and never in the repo.
- **A push holds at most 4 KB:** the words, the badge number, and where to
  open.
- **Cost:** nothing. APNs comes with the Developer Program.

**What 9.8 asks of you** (on [developer.apple.com](https://developer.apple.com/account)):

1. **Turn on push for the app ID.** Go to **Identifiers**, choose
   `com.threeden.Threeden`, tick **Push Notifications**, then click
   **Save**. (This is the capability that we skipped in 8.21b.)
2. **Make the key.** Go to **Keys**, click **+**, and name it
   `3den push`. Tick **Apple Push Notifications service (APNs)**, then
   **Continue** and **Register**.
3. **Download the `.p8` file.** Apple lets you download it **only once**.
   Keep it somewhere safe until Claude has put it in Parameter Store.
4. **Note the Key ID** (10 letters and digits) shown with the key.

**What 9.9 changes in the app:**
- Push turned on in `project.yml`.
- Asking for permission, sending the token, and opening the right page when
  a push is tapped.

Pushes from TestFlight builds use Apple's main server, so the real test is a
new TestFlight upload.

### What it costs

| | Monthly |
|---|---|
| SES: $0.10–0.16 per 1,000 emails. For 50 people, a few emails each a day | under $1 |
| Apple's push service | nothing |
| Mailpit (your Mac only) | nothing |
| The worker container, on the same server | nothing extra; it fits in the memory left over |

### Decided (Dec 4)

1. **New events are emailed.** When someone adds an event to a group, its
   members get an email as it happens, and a push. So for 3den, a new event
   counts as a thing that "needs me" (unlike the prototype, where it was
   group news). Muting a group still quiets it.
2. **Only "As it happens" emails for now.** The weekly and daily emails come
   later ([open_items.md](open_items.md)). The email choices in this cycle
   are **As it happens** and **No emails**.
3. **Pushes show the full details,** for example "Maya added Potluck to
   Juniper · Sat, Dec 12, 6 pm". So do emails. architecture.md's "previews
   off" default no longer holds for these.
4. **Libraries:**
   - **Email:** Python's built-in `smtplib`. It needs no new package, and
     Mailpit and SES both take email this way.
   - **Push:** `httpx` (HTTP/2, which Apple requires; the tests already use
     it) plus `PyJWT`, which makes Apple's signed pass. That's about 60
     lines of our own code.
   - **Not a ready-made push package:** the best known, PyAPNs2, depends on
     a library that's no longer maintained, and the others are small
     one-person projects.

### Design note (step 9.1)

Today the server has accounts, groups, and events, but it tells nobody
about anything. People find changes only by looking. This cycle adds
notifications for groups and events, in the bell on the website and in the
app, by email, and as pushes to the iPhone. It follows the background
above and the decisions just before this note.

**Questions for you** (the default is what this note assumes). **Answered
Dec 5: yes to all four defaults.**

1. **What people hear about.** The table under "What makes a notification"
   below. The default covers everything groups and events do today.
2. **Settings this cycle:** email on or off; pushes for "things that need
   me" or "everything"; and muting a group. **Quiet hours** and **a
   different push setting for each group** wait for later (they'd go on
   open_items.md). The prototype has both.
3. **Email is on for everyone at first,** including the accounts that
   already exist. The weekly email was the prototype's default, but it
   isn't built yet. Anyone can turn email off in Account settings.
4. **RSVPs:** hosts see "Maya and 3 others are going to Potluck" in the bell
   only, with no email or push, unless they choose "everything". This is the
   prototype's rule: an answer isn't something the host has to act on.

#### What makes a notification

| Something happens | Who hears | Says (example) | Needs you? |
|---|---|---|---|
| A new event in a group (not a plain calendar entry) | Members who can see it, except whoever made it and anyone who muted the group | "Maya added Potluck to Juniper · Sat, Dec 12, 6 pm" | Yes (decided Dec 4) |
| You're invited to an event | You | "Maya invited you to Potluck · Sat, Dec 12, 6 pm" | Yes |
| You're made a co-host | You | "Maya made you a co-host of Potluck" | Yes |
| An event you're going to (or maybe, or waiting for) changes time or place | Those people, except whoever changed it | "Maya moved Potluck to Sun, Dec 13, 6 pm" | Yes |
| An event you're going to is deleted | The same people | "Maya cancelled Potluck (Sat, Dec 12)" | Yes |
| A spot opens and you move up from the waitlist | You | "You're in: a spot opened at Potluck" | Yes |
| Someone asks to join a group you run | The owner and admins | "Sam asked to join Juniper" | Yes |
| Your request to join is accepted | You | "You're in Juniper" | Yes |
| Someone answers your event (Going, Maybe, Can't go) | Its host and co-hosts | "Maya and 3 others are going to Potluck" (grouped, the three-day rule) | No: bell only |

- **"Needs you"** means it's emailed and pushed when it happens, subject to
  the person's settings. The others wait in the bell, unless the person
  chooses "everything" for pushes.
- **Nobody hears about their own actions.**
- **Nobody hears about an event they can't see.** Who gets notified is
  worked out with the same rule the server uses to show events
  (`visible_to`). Each kind has a test for this.
- **Muting a group** quiets its new events, as in the prototype.
  Invitations, changes to events you're going to, and moving off the
  waitlist still come through, because they're about you.
- **Several quick edits** (a time, then the place) each make a line in the
  bell. On the phone, the newer push replaces the older one, so the lock
  screen shows only the latest.

#### How it's built

**On the server,** a new area `app/notifications/`:

- **Notifications are made in the same transaction as the change.** When
  the events code saves a new event, it calls, for example,
  `notify.event_added(db, event, actor)` before committing. If saving
  fails, no notification is made. This is architecture.md's "change
  events", kept as plain function calls for now. Cycle 10's live updates
  will hang off the same calls.
- **The text is written when the notification is made.** For example,
  "Maya added Potluck to Juniper · Sat, Dec 12, 6 pm", using the event's
  own time zone. A line in the bell keeps saying what happened then, even
  if the event changes later.
- **Grouping (the three-day rule) happens on the server** when the bell's
  list is read, so the website and the app show exactly the same lines.
- **Delivery jobs:** for each "needs you" notification, a job for email
  and one for push, according to the person's settings. Each job is a row
  in a `jobs` table, also in the same transaction.

**The worker** is a new container, using the same code as the API, started
with `python -m app.worker`:

- **It takes jobs** from the `jobs` table in batches, with Postgres's
  `FOR UPDATE SKIP LOCKED`, so two workers never take the same job.
- **It starts at once:** the API sends a Postgres `NOTIFY` when it adds
  jobs, so the worker wakes straight away. As a backup, it also looks every
  10 seconds.
- **If sending fails,** it tries again after 1 minute, 5 minutes, 30
  minutes, and 2 hours, and then gives up. The error is kept on the job.
- **It tidies up:** jobs go after 14 days, and notifications after 90 days.
- **Pushes and emails go out within seconds,** and the API never waits for
  Apple or SES.

**The database (migration 0006):**

| Table or column | What it holds |
|---|---|
| `notifications` | who it's for, kind, who did it, the group, the event, the text, a grouping key (like `rsvp:<event id>`), when, and when read |
| `jobs` | kind (`email` or `push`), which notification, when to run, tries so far, the last error, when done |
| `devices` | an iPhone's push token, Apple's server (sandbox or production), the app's version, and **the sign-in it belongs to**. Signing out deletes the sign-in, and with it the device, so a phone that's signed out gets no more pushes |
| `accounts.notification_settings` | email (`on` or `off`), push (`needs` or `all`) |
| `memberships.muted` | whether you muted this group |

**The API** (each endpoint with an allowed and a denied test):

| Endpoint | What it does |
|---|---|
| `GET /me/notifications` | The bell's lines, newest first, grouped; 30 at a time, with "more" |
| `GET /me/notifications/unread-count` | The number of unread lines, for the bell's dot and the app's badge |
| `POST /me/notifications/read` | Mark lines read (opening one marks its whole group) |
| `POST /me/notifications/read-all` | Mark all as read |
| `GET`, `PATCH /me/notification-settings` | Email on or off; pushes for "needs me" or "everything" |
| `PUT /spaces/{id}/mute` | Mute or unmute a group, for you |
| `PUT /me/devices` | The app sends its push token (each time it starts) |
| `DELETE /me/devices/{token}` | The app turns pushes off |

**Settings the server needs** (in `.env` locally, Parameter Store on the
testing server):

| Setting | What it is |
|---|---|
| `PUBLIC_URL` | `http://localhost:8080` or `https://testing.threeden.com`, for links in emails |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD` | Mailpit on your Mac; SES on the server |
| `MAIL_FROM` | `3den <notifications@threeden.com>` |
| `APNS_KEY`, `APNS_KEY_ID`, `APNS_TEAM_ID` | the push key from step 9.8 |

With no SMTP or Apple settings, the worker marks those jobs "skipped". So
`make prod-local` and GitHub's checks need neither.

#### Email

- **Subject:** the notification's text.
- **Body:** a plain version and a simple HTML version, each with:
  - a button that opens the thing in 3den;
  - why you got it ("You're in Juniper on 3den");
  - how to stop ("Turn off emails: Account settings → Notifications").
- **It says not to reply,** since threeden.com has no inbox.
- **Not this cycle:** one-click unsubscribe links (the `List-Unsubscribe`
  header). Gmail and Yahoo only require them from senders of more than
  5,000 emails a day.

#### Push

- **What the lock screen shows:**
  - **Title:** the group's name ("Juniper").
  - **Body:** the text ("Maya added Potluck · Sat, Dec 12, 6 pm").
  - **Badge:** the number of unread lines.
- **Grouped on the phone:** each push is filed under its group, so
  Notification Center keeps each group's pushes together.
- **Tapping one** opens the app at the event or the group, and marks it
  read.
- **Which Apple server:** an app installed from TestFlight or the App Store
  has no development profile inside it, so the app can tell that its token
  is for Apple's main server. Run from Xcode, it uses the sandbox server.
- **Apple says a token is dead** (410): the worker deletes that device.

#### The website

- **The bell in server mode** shows the server's lines, not the browser's
  own. The unread count is checked every 60 seconds while the tab is in
  front, and straight away when you come back to it.
- **Clicking a line** marks it read and opens the event's page (or the
  group).
- **Account settings → Notifications:** in server mode, "By email" offers
  As it happens or No emails. "On this device" (Web Push) is hidden until
  plan 3.
- **The mute button in a group's header** saves to the server.
- **A browser check:** Maya makes an event; Leo's bell shows it, and
  Mailpit has Leo's email.

#### The iPhone app

- **A bell on Home** (top right, with the unread count) opens the
  notifications list. It refreshes when the app comes to the front.
- **Asking about pushes:** after your first Going, as in the prototype,
  the app asks "Get a notification when something needs you?". Only if you
  say yes does iOS show its own question. Me → Notifications also has
  **Turn on notifications**.
- **Me → Notifications** has the same settings as the website: email on or
  off, and pushes for "things that need me" or "everything".
- **Push in the project:** the app gets the Push Notifications setting in
  `project.yml`. Xcode switches it to Apple's main server when it uploads
  to TestFlight.
- **Tests** with the fake server: the list, marking read, settings, and
  sending the token.

#### Versions and order

This cycle's versions are 0.9.x. Steps 9.3 to 9.9 build it in the order of
the table at the top of Cycle 9: the server, then the bell on both, then
email on your Mac, SES, email on the server, then your Apple key, and push
last.

---

## Cycle 10: Live updates

**Done when:** Leo answers on the phone and Maya's open web page changes
within a second, with no reload.

| | Step | Who | Done when |
|---|---|---|---|
| ✅ | **10.1** Design note (below): the WebSocket (`/api/v1/live`, signed in with the session), what it sends (the same change events as notifications), Postgres LISTEN/NOTIFY to reach every API worker, and catching up after a dropped connection | 🤖 Claude | Note written |
| ✅ | **10.2** Approve or adjust (Dec 6: you asked to go straight on to 10.5, and review it all there) | 🧑 You | Approved |
| ✅ | **10.3** The endpoint, through Caddy, with tests for who receives what (never something you can't see) | 🤖 Claude | `make test` passes |
| ✅ | **10.4** Web: `sync.js` applies changes as they arrive (replacing the prototype's between-windows sync for server groups), and the bell stops polling every minute; iOS: listens while the app is open and refreshes when it comes back | 🤖 Claude | A browser check with two people; iOS tests |
| ✅ | **10.5** Try it, review and commit. *e6b4cd8 (0.10.0); then ae43812 (0.10.1): the website's Join with a link, and the app's shared invite now has the website link* | 🧑 You | Committed |
| ⬜ | **10.6** Look back together, and outline dev_plan_3.md. *Dec 7: you picked the areas and their order; the draft, with Claude's look back, is in [dev_plan_3.md](dev_plan_3.md)* | 🧑 You + 🤖 Claude | Outlined |

### Design note (step 10.1)

**What it does.** Today a page only changes when it asks the server. With
live updates, the server tells each open page and app the moment something
they can see changes. Leo answers on his phone, and Maya's open page shows
it within a second.

**One connection per open page or app.**
- It's a WebSocket at `/api/v1/live`: a connection that stays open, so the
  server can send at any time.
- It's signed in the same way as everything else: the website's cookie, or
  the app's token.
- The website's connection must come from the 3den site itself (the Origin
  check), so another site can't open one with your cookie.

**It says what changed, never the details.** Each message is tiny:

| Message | Means | The page then… |
|---|---|---|
| `{"t":"event","event":…,"space":…}` | an event, its answers, hosts or guests changed | asks for that event (gone means deleted) |
| `{"t":"space","space":…}` | a group, its members or join requests changed | reloads that group |
| `{"t":"bell"}` | your notifications changed | checks the bell's number |
| `{"t":"bye"}` | this sign-in was signed out | signs out here too |

The page fetches what changed through the usual API, which checks
permission again. So a message can never show anyone something they can't
see.

**Who gets each message.**
- **An event:** only people who can see it, by the same rule as the API.
  That's limited to the group's members and the people tied to the event
  (its hosts, guests, and anyone who answered).
- **A group:** its members, and whoever was added, removed or asked to join.
- **The bell:** only you, on every device you're signed in on, so reading a
  line on the phone clears it on the website too.
- **Signing out:** that sign-in's connections close.

**How it reaches every server process.** The testing server runs two API
processes. A change saved by one must reach connections held by the other.
- The change and a Postgres `NOTIFY live` go in the same transaction, so a
  message goes out only if the change was saved.
- Each API process listens on `live` and passes each message to its own
  connections.

**Catching up after a dropped connection.** Phones sleep, and Wi-Fi drops.
- The page reconnects after 1, 2, 5 and 10 seconds, then every 30 seconds.
- Once it's back, it reloads everything once, so nothing is missed.
- The bell also keeps a slow check every 5 minutes, in case a connection
  dies without anyone noticing.

**On each side.**
- **Server:** `app/live/`. The changes are noticed where they're saved
  (SQLAlchemy's session events), so nothing that changes an event can
  forget to send.
- **Website:** `js/api/live.js`. One connection after signing in. It
  replaces the one-minute bell timer.
- **App:** one connection while the app is open, closed in the background.
  Home, the bell, and an open event refresh when their thing changes.
- **Caddy** passes WebSockets through as they are, so it needs no change.

**Not covered.**
- Someone who opened a public event by its link, without being in its
  group, sees changes when they reload.
- An event someone can no longer see (made invite-only, say) stays on their
  screen until the next full reload. Opening it says it's gone.

**Cost:** nothing new. 50 open connections are nothing to the server.

### How 10.3 and 10.4 were built (Dec 6)

**Server** (`server/app/live/`):
- `changes.py` notices changes through SQLAlchemy's session events and sends
  each message as a Postgres NOTIFY before the commit. Changes made in bulk
  (marking the bell read, taking back cancellations) say so with
  `note_bell`.
- Who can see an event is checked person by person with the API's own rule.
  A first try did it in one query, and a test caught it telling Leo about an
  invite-only event he wasn't invited to.
- `hub.py` holds each process's open connections and listens on `live`.
  `routes.py` is the WebSocket at `/api/v1/live`. A connection that isn't
  signed in gets `{"t":"bye"}` and is closed with 4401. Another site gets
  4403.
- 13 tests in `tests/test_live.py`. 215 server tests in all.

**Website** (`web/js/api/live.js`):
- One connection after signing in. Events are fetched again one at a time
  (`refreshServerEvent` in `sync.js`); group changes bring one sync.
- The bell's timer is now every 5 minutes, in case the connection dies
  quietly.
- Signing out from another device signs this page out too.
- **While you're editing an event, its live updates wait.** This covers
  its editor, its name or time being changed in place, and the
  "changed while you were editing" question. Without this, a live update
  swapped in Maya's version under Leo's open edit. His save could then
  quietly undo her change, and his typing could vanish. Now his save starts
  from the copy he began with, and he's asked, as before. `isBeingEdited`
  in `sync.js`. `web_event_editing.py` now has Leo start typing before
  Maya's change.
- `e2e/web_live.py`: Maya and Leo in two windows, 7 checks, no reloads.

**App** (`ios/ThreeDen/Live/LiveConnection.swift`):
- Connected while the app is in front. Home, the Groups tab, a group's
  events, an open event page and the bell refresh when their thing changes.
- What you just answered on Home stays under For you
  (`load(keepingAnswers:)`).
- The bell's timer is now every 5 minutes too.
- In the Simulator, Maya's new event showed on Leo's Home, and his bell
  went to 1, within 3 seconds, with nobody touching the app. 94 app tests.

**Also in 0.10.0, from your Cycle 9 review:**
- **The website's event page** now has Edit and Delete at the top for its
  hosts. Before, they were only in the calendar.
- **An event with no end time** can now be edited on the website. Its time
  shows as just the start, not "5:00 – 5:00pm".
- `e2e/web_event_page.py`: 8 checks.
