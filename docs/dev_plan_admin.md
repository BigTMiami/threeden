# 3den: admin site plan

Status: **built on your Mac** (Dec 11, 2026), version 0.21.0. Not on the
testing server yet: that waits for you (see "Putting it on the testing
server"). Admin 1–5 are built; the "Later" ideas aren't.

**Decided (Dec 11):** option A (admin pages on each server), Leo is an
admin too, and admins see people's email addresses.

**What it's for:** one place where you (and Leo, if you like) can see how
3den is doing and look after it. You can see whether the servers are
healthy, what they cost, who is using 3den and how, and which features
get used. You can also help people with their accounts.

**What it isn't:** a way to read people's messages, files or posts. The
admin site shows **counts**, not contents. (More in "Privacy" below.)

---

## Where it lives

You asked whether this is a separate website. Yes, mostly. There are three
ways to do it:

| | Option | Good | Not so good |
|---|---|---|---|
| A | **Admin pages on each server.** A separate site, `admin.testing.threeden.com` (and later `admin.threeden.com` for production), served by the same server that runs 3den | No new server, no new cost. It reads the real data directly. Easy to keep up to date | To see testing and production, you switch between two addresses |
| B | **A new server just for admin,** reading both 3den servers and AWS | One address for everything | A third server to pay for (about $12 a month), patch and secure. It needs a way into both databases |
| C | **An admin app that runs only on your Mac** | Never on the internet, so it's the safest | You can't use it from your phone, or give it to Leo easily |

**Recommendation: A.** It's a separate website, with its own address, its
own pages and its own code folder (`prod/admin/`). But it runs on the
servers you already have. A switch at the top jumps between testing and
production. Production doesn't exist yet, so at first there's only
testing.

```
admin.testing.threeden.com ─┐
                            ├─► the same server as testing.threeden.com
testing.threeden.com ───────┘     caddy ─► api (new /api/admin/… area) ─► db
                                            └─► AWS (read-only): costs, storage, email
```

There's no iPhone app for admin. The website works on a phone's browser.

---

## Who can get in

- **A "site admin" mark on an account,** separate from group roles. Being
  a group's owner doesn't make you a site admin.
- **Only set from the server's terminal,** like the first account
  (`./ssh.sh testing make-admin @tony`). The admin site can't make new
  admins, so a stolen admin sign-in can't make more.
- **You sign in again on the admin site,** even if you're signed in to 3den.
  Admin sign-ins end after 8 hours.
- **Every change an admin makes is written down** (who, what, when), in
  an admin log that can't be edited. See "The admin log" below.
- **Later:** a second step at sign-in (a passkey, or a code from an app).

---

## The sections

### 1. Overview (the first page)

One screen that answers "Is everything OK?"

- **Health:** each server is up or down, and which version it runs.
- **Today:** people active today, new accounts this week, and messages
  sent today.
- **Warnings,** if any: a backup missed, the disk getting full, a
  certificate expiring soon, costs over budget, emails bouncing, errors on
  the server.

### 2. Infrastructure

For each environment (testing, and later production):

| What | Shows | Where it comes from |
|---|---|---|
| **Server** | Type (t4g.small), up since, CPU, memory, disk used | The server itself, and AWS |
| **Version** | What's running, when it was deployed, the last few deploys | The server's releases folder |
| **Database** | Size, biggest tables, how long requests take | Postgres |
| **Backups** | When the last one ran, its size, how many are kept | The backup bucket in S3 |
| **Files storage** | Total size, number of files, the 10 biggest groups | The files bucket in S3, and the database |
| **Email** | Sent today and this week; bounces and complaints | Amazon SES. Too many bounces can stop all 3den email, so this matters |
| **Pushes** | Sent, and failed (phones that no longer answer) | The worker |
| **Worker** | Jobs waiting, and jobs that failed | The database |
| **Certificate** | When the HTTPS certificate expires | Caddy |
| **Errors** | Server errors in the last day, with the page that caused them | The API's log |

**Cost:**

- This month so far, last month, and a forecast for the month.
- Split by service (EC2, S3, SES and so on) and by environment.
- Your $30 monthly budget, and how much of it is used.

Two things to know about cost:

- **Your AWS account also holds FamilyFlask.** To show 3den's own cost, the
  3den pieces are already tagged `Project=threeden`. You turn that tag on
  once in the AWS Billing settings (free). A second tag,
  `Environment=testing` or `production`, splits testing from production.
- **Asking AWS for costs costs a penny a time.** The admin site asks
  twice a day (the whole account, and 3den's own), and keeps the answers,
  so it's about $0.60 a month. The Refresh button can ask again, at most
  once an hour.

### 3. People

- **A list of every account:** name, username, email, joined, last
  active, and its groups. Search by any of these, and sort by any column.
- **One person's page:**
  - When they joined, and when they were last active.
  - Their devices and sign-ins: website or iPhone, and the app version.
  - Their groups and roles.
  - How much file space they've used.
  - The admin log entries about them.
- **Things you can do** (each one goes in the admin log):

  | Action | What it does |
  |---|---|
  | **Make an account** | Name, username and email. 3den emails them a link to set their own password, so you never know it |
  | **Reset password** | Emails them a link to set a new one |
  | **Sign out everywhere** | Ends all their sign-ins, for a lost phone |
  | **Suspend** | They can't sign in, but nothing is deleted. You can undo it |
  | **Delete account** | The same as their own "Delete my account" (Cycle 20): gone right away, and their messages stay as "Deleted account" |
  | **Make a group invite** | An invite link to any group, to get a new pilot user started |

- **Groups:** a list of every group, with its members, its activity and
  its storage. You can also delete a group (in the admin log).

### 4. Usage

Every chart has **1 day, 1 week, 1 month and all time** buttons.

- **Who's on now:** people with the website or the app open right now
  (from live updates), and people active in the last 15 minutes.
- **Active people:**
  - Today, this week and this month.
  - Split by website and iPhone.
  - A chart over time.
- **New people:** accounts made each day or week, and how they came in
  (which group's invite).
- **Lapsed people:**
  - Not active for 1 week, and not active for 1 month.
  - A list with names, so you can check in with them.
  - A chart of how many lapsed each week.
- **Coming back:** of the people who joined in a given week, how many are
  still active 1, 2 and 4 weeks later.
- **When people use 3den:** time of day and day of the week.
- **App versions:** which iPhone versions people have, so you know when
  it's safe to drop an old one.

**This needs something new on the server.** Today the server only keeps
"last used" for each sign-in, which shows who's around now but not history.
The plan adds a small **activity table**:

- One row per person, per day, per device type (website or iPhone).
- Just the date, never what they did.
- 100 people for a year is about 36,000 short rows, which is tiny.
- History starts the day it's turned on. Before that, there's only each
  account's join date and last sign-in.

### 5. Features

Counts over time (1 day, 1 week, 1 month, all time) for each feature:

| Feature | Counted |
|---|---|
| **Chat and Messages** | Messages sent, group chats vs. direct messages, conversations started |
| **Events** | Events made, RSVPs, invitations sent |
| **Tasks** | Tasks made, tasks done, task lists |
| **Files** | Files uploaded, total size, folders |
| **Board and Forum** | Posts, comments, threads and replies |
| **Groups** | Groups made, invites sent, invites used, join requests |
| **Profiles** | People with a photo or a bio |
| **Notifications** | Emails and pushes sent; how many people turned email off |

Also:

- **Most and least used:** which features are growing and which no one
  uses. This helps decide what to build next.
- **Per group:** each group's feature counts, to see which groups are
  thriving and which have gone quiet.

These come from what's already saved (each message, task and file has a
date), so they go back to the start. Things that were deleted aren't
counted.

---

## More things worth having

Ideas beyond what you listed, roughly in order of usefulness:

1. **Warnings by email.** A short email to you when something needs you:
   - a backup missed;
   - the disk over 80% full;
   - the certificate expiring within 14 days;
   - the cost over budget;
   - the email bounce rate too high;
   - the server down for 5 minutes.
2. **A weekly summary email** every Monday: active people, new people,
   lapsed people, the busiest groups and the cost.
3. **The admin log.** Every admin action: who, what, to whom, when. It
   can't be edited or deleted from the site.
4. **Security:**
   - Failed sign-ins and blocked attempts (the rate limits).
   - New admin sign-ins.
   - Accounts with many failed sign-ins, which may be under attack.
5. **A notice for everyone.** A banner on the website and the app, such
   as "3den will be down for 10 minutes tonight at 9pm."
6. **Maintenance mode.** Turn the site to "back soon" during a big change,
   with admins still able to get in.
7. **Feature switches.** Turn a new feature on for some groups first (say
   PBallers), before everyone.
8. **Sign-up settings.** Switch sign-up between invite-only and open, and
   see each group's invite links, with a way to turn any of them off.
9. **Backups you can trust.**
   - Shows when a backup was last restored for practice.
   - A reminder once a month to do it again, as in the practice rebuild of
     Dec 2.
10. **Data requests.** Download everything one person has made, if they
    ask (privacy laws give people that right in some places).
11. **Feedback from users.** A "Send feedback" button in the app and the
    website, with the messages listed here instead of by email or text.
12. **Reports, once Safety is built:** messages and people reported by
    users, waiting for someone to look (dev_plan_3, "After this plan").

---

## Privacy

People trust 3den with their groups' messages and files. So:

- **Admins see counts, sizes and dates, not contents.** The admin site
  never shows a message, a post, a file or an event's details. It shows a
  group's name and its members, because those are needed to help people.
- **The activity table keeps dates, not actions.** It records that someone
  used 3den on Dec 11, not what they looked at.
- **Old activity is summed up.** After a year, daily rows become monthly
  counts with no names.
- **3den's privacy page says so.** It says what admins can see, before
  pilot users join.

---

## What changes, and what it might cost

| What | Change |
|---|---|
| **Server code** | A new admin area (`/api/admin/…`), a site-admin mark on accounts (a migration), the activity table, and the admin log table |
| **Website** | A new admin site in `prod/admin/`, separate from the 3den website |
| **The server** | Caddy answers `admin.testing.threeden.com` too: a new DNS name and certificate |
| **AWS** (needs your OK) | Read-only access for the server to costs, S3 sizes, SES numbers and server metrics; the cost tag turned on in Billing; an `Environment` tag on each piece |
| **Cost** | About $0.60 a month for asking AWS about costs. Nothing else new with option A |

---

## How it might be built

Rough cycles. Each would get its own design note and "try it" step, as in
the dev plans.

| | Cycle | What you get |
|---|---|---|
| ✅ | **Admin 1: The admin site and People** | The admin address, admin sign-in, the admin log, the People section (list, details, sign out everywhere, suspend, delete, reset password) |
| ✅ | **Admin 2: Usage** | The activity table, Overview, and the Usage section with its charts |
| ✅ | **Admin 3: Features** | The Features section, and per-group activity |
| ✅ | **Admin 4: Infrastructure and cost** | The Infrastructure section, the AWS read-only access and the cost tags |
| ✅ | **Admin 5: Warnings and the weekly email** | The warning emails and the Monday summary |
| ⬜ | **Later** | Whatever you choose from "More things worth having" |

Cycle 20 (Delete my account) was planned first, because the admin "Delete
account" reuses it. Instead, the server's part of deleting an account was
built here (`app/accounts/deleting.py`), with Cycle 20's rules. Cycle 20
adds the button for people themselves.

---

## How it was built (Dec 11)

**On the server** (`server/app/admin/`, migration 0016):

- **Signing in:** only accounts marked site admin. The admin sign-in lasts
  8 hours, has its own cookie, and works nowhere else. A 3den sign-in
  doesn't work on the admin site either.
- **Making admins:** `make make-admin u=leo` on your Mac, or
  `./ssh.sh testing make-admin leo` for the testing server
  (`--remove leo` to undo, `--list` to see who).
- **Suspended accounts** can't sign in, and are signed out everywhere.
- **Deleting an account** happens right away. Groups only they were in
  go too. If they own a group with other people in it, the admin is told
  to hand it over or delete it first. Their messages stay, from "Former
  member".
- **Password links:** "Make an account" and "Reset password" email a link
  to a new page, `set-password.html`. It works once, for 3 days (new
  accounts) or an hour (resets), and signs the person out everywhere. Where
  email isn't set up, the admin site shows the link to pass on instead.
- **Activity:** one row per person, per day, per device type (website or
  iPhone), with the hours they used it. It's noted at most every 5 minutes.
  Admin sign-ins don't count. The migration filled in each sign-in's last
  day, so the charts aren't empty to start with.
- **App versions:** the iPhone app now sends its version with each
  request (from the next TestFlight build on).
- **Infrastructure:** the server reads its own disk, memory, load and
  database. It notes each version it runs (for the list of deploys) and
  every request that fails with a 500. With the read-only AWS key, it also
  reads backups, SES, the instance and costs, and keeps the answers for an
  hour (or a day for costs and the instance).
- **Warnings:** the worker checks every 15 minutes and emails site admins.
  Each warning is emailed at most once a day while it lasts. The weekly
  summary goes on Mondays at 8:00 (New York time). One gap: a server that's
  down can't send its own warning. That needs a watcher outside it (later).
- **Not in the API description** (`shared/openapi.json`): the apps never
  use the admin site.

**The admin site** (`prod/admin/`): plain pages, no outside libraries, and
charts drawn by the page itself. It has the sections above, plus Groups
and the Admin log.

**Checked:** server tests (`tests/test_admin.py`), and a browser check
(`e2e/web_admin.py`).

## Trying it (on your Mac)

1. `make make-admin u=leo` (the demo's Leo is already an admin after
   `make seed`).
2. Open http://localhost:8090 and sign in as `leo` with `password`.
3. **Overview:** the warnings. On a Mac, expect none, or one about the
   worker if it isn't running.
4. **People:** search for someone. Make an account: the email lands in
   Mailpit (http://localhost:8025). Open its link, and pick a password.
   Then suspend that person, unsuspend them, and delete them.
5. **Groups:** open 14 Juniper Lane. Make an invite link and copy it.
6. **Usage** and **Features:** try 1 day, 1 week, 1 month and All time.
7. **Infrastructure:** the server's numbers. The AWS parts say "AWS isn't
   connected here", which is expected on a Mac.
8. **Admin log:** everything you just did is listed.

## Putting it on the testing server (waits for your OK)

These change AWS, so they wait for you:

1. **`./admin_setup.sh testing`** (from `prod/infra/aws/`). It makes:
   - the DNS name `admin.testing.threeden.com`;
   - a read-only AWS user, and its key in Parameter Store;
   - the cost tags on the server.

   `--check` first shows what it would make. That look costs a cent: it
   asks Cost Explorer about the tags.
2. **Commit, push, and deploy** (`./deploy.sh testing`). Do this after
   step 1, or Caddy can't get the admin site's certificate.
3. **Make the admins:** `./ssh.sh testing make-admin tony` and
   `./ssh.sh testing make-admin leo` (your real usernames there).
4. Open https://admin.testing.threeden.com and sign in.
5. **The next day,** run `./admin_setup.sh testing` once more. AWS only
   lets the cost tags be turned on a day or so after they're first used.

The website and the server don't need a new TestFlight build. The iPhone
app only gains the version header, which can wait for the next build.

## Later

- **A watcher outside the server,** to email when it's down (for example
  a Route 53 health check, about $0.50 a month).
- The rest of "More things worth having": the notice for everyone,
  maintenance mode, feature switches, data requests, feedback, reports.
- **A second step at admin sign-in** (a passkey or a code).
- **Say on 3den's privacy page what admins can see,** before pilot users
  join (see "Privacy").
- **Production:** when it exists, it gets its own `admin.threeden.com`, and
  the switch at the top links the two.
