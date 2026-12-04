# 3den: notifications and live updates (Cycles 9 and 10)

Status: **not started** (moved here Dec 4, 2026). These are Cycles 9 and 10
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
| ⬜ | **9.1** Design note, starting from the background below and the decisions at its end | 🤖 Claude | Note written |
| ⬜ | **9.2** Approve or adjust | 🧑 You | Approved |
| ⬜ | **9.3** The worker container, the `notifications` table, change events from the services, and the bell's API (list, unread count, mark read) | 🤖 Claude | `make test` passes |
| ⬜ | **9.4** Web: the bell in server mode, checking every minute. iOS: a notifications list and the badge | 🤖 Claude | Browser check and iOS tests pass |
| ⬜ | **9.5** Email on your Mac, through Mailpit | 🤖 Claude | The email shows at `localhost:8025` |
| ⬜ | **9.6** SES for threeden.com: the domain, its DNS records, and a user that can only send. Changes AWS, so Claude asks first | 🤖 Claude + 🧑 You (OK) | SES shows threeden.com as verified |
| ⬜ | **9.7** Email from the testing server | 🤖 Claude | An email reaches your inbox, not spam |
| ⬜ | **9.8** Apple: turn on push for the app ID, and make a push key | 🧑 You | The key's file is downloaded and its Key ID noted |
| ⬜ | **9.9** Push: the app asks permission and sends its device token; the worker sends through Apple | 🤖 Claude | A push reaches your phone from TestFlight |
| ⬜ | **9.10** Try it, review and commit | 🧑 You | Committed |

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

---

## Cycle 10: Live updates

**Done when:** Leo answers on the phone and Maya's open web page changes
within a second, with no reload.

| | Step | Who | Done when |
|---|---|---|---|
| ⬜ | **10.1** Design note: the WebSocket (`/api/v1/live`, signed in with the session), what it sends (the same change events as notifications), Postgres LISTEN/NOTIFY to reach every API worker, and catching up after a dropped connection | 🤖 Claude | Note written |
| ⬜ | **10.2** Approve or adjust | 🧑 You | Approved |
| ⬜ | **10.3** The endpoint, through Caddy, with tests for who receives what (never something you can't see) | 🤖 Claude | `make test` passes |
| ⬜ | **10.4** Web: `sync.js` applies changes as they arrive (replacing the prototype's between-windows sync for server groups), and the bell stops polling every minute; iOS: listens while the app is open and refreshes when it comes back | 🤖 Claude | A browser check with two people; iOS tests |
| ⬜ | **10.5** Try it, review and commit | 🧑 You | Committed |
| ⬜ | **10.6** Look back together, and outline dev_plan_3.md | 🧑 You + 🤖 Claude | Outlined |
