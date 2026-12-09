# 3den: open items

Things we've decided to come back to later. Each one says what it is, why
it matters, and when to pick it up. When one is done, move it to "Closed"
with the date.

---

## Open

### Small previews of photos in Files

*Added Dec 8, 2026 (Cycle 15).*

**What:** the worker makes a small copy of each uploaded photo. The website's
grid and an iPhone grid view then show those, not the full photo.

**Why it matters:** today the website loads each full photo (up to about
1 MB after shrinking) just to show it small, and the iPhone app shows Files
only as a list.

**When:** the next plan, with PDF previews.

### File storage for `make prod-local`

*Added Dec 8, 2026 (Cycle 15).*

**What:** give the production stack on the Mac somewhere to keep files, so
Files works there too.

**Why it matters:** today Files says "isn't set up" on `make prod-local`, so
uploads are only tried on the dev stack and the testing server.

**When:** if `make prod-local` is used to try Files before a deploy.

### Continuous database backups with wal-g

*Added Dec 4, 2026. On hold.*

**What:** copy every database change to S3 every few minutes, instead of
only one backup each night. Then a restore loses at most 5 minutes of
changes, and the database can go back to any minute of the last 7 days
(for example, to undo a group deleted by mistake).

**Why it matters:** today, the testing server backs up once a night, so
losing the server could lose up to a day of changes. That's fine for
testing, but not once real people's data is on it.

**When:** before the pilot (real people's data on the server).

**Decided already:** no RDS for the pilot. wal-g costs under $1 a month,
against about $14 a month for RDS.

**Details:** [dev_plan_infrastructure.md](dev_plan_infrastructure.md),
Phase H (steps 8.23 to 8.29). "To the minute: wal-g" (under "Backups and
restore") explains how it works, and "Before the pilot" has the costs.

### Weekly and daily emails

*Added Dec 4, 2026. Later.*

**What:** the prototype's other email choices. **A weekly email** comes on
Sunday evening, with what needs you and the week ahead. **A daily email**
comes only on days when something needs you.

**Why it matters:** "As it happens" can mean a lot of email in a busy group.
A digest lets people hear about everything without that. The prototype
makes weekly the default.

**When:** after Cycle 9, once people in the pilot say what they'd like.

**Details:** [dev_plan_notifications.md](dev_plan_notifications.md),
"Decided (Dec 4)", and the prototype's `weeklyDigest()` in
`prototype/js/state/delivery.js`.

### Quiet hours

*Added Dec 5, 2026. Later.*

**What:** a time each night, say 10 pm to 8 am, when pushes wait in the
bell instead of buzzing the phone. The prototype has it, and reminders still
come through.

**Why it matters:** a late change to an event shouldn't wake people up.

**When:** after Cycle 9, once people in the pilot get pushes and say whether
they want it.

**Details:** [dev_plan_notifications.md](dev_plan_notifications.md), "What
people can choose" and the design note's question 2.

### A push setting for each group

*Added Dec 5, 2026. Later.*

**What:** choose pushes per group: the same as your main setting,
everything, only things that need you, or nothing. Today you choose once for
all groups, and can mute a group.

**Why it matters:** someone in a busy group and a quiet one may want
everything from the quiet one but not the busy one.

**When:** after Cycle 9, if muting isn't enough for people in the pilot.

**Details:** [dev_plan_notifications.md](dev_plan_notifications.md), "What
people can choose" and the design note's question 2.

### Blocking outside messages

*Added Dec 8, 2026 (Cycle 14).*

**What:** make blocking reach the rest of 3den. Since Cycle 14, it hides
your direct conversation with that person and stops messages and message
pushes between you, but nothing else.

**Why it matters:** in the prototype, blocking also hides people from each
other's member lists and searches. On the server, the Board, Forum, events
and member lists don't change with blocking yet.

**When:** before the pilot, if someone in it needs to block someone.

### What's new in your groups, on Home

*Added Dec 9, 2026 (Cycle 16).*

**What:** let Home's Group chats grow into a "what's new in your groups"
list: new Board posts and Forum threads too, each with its group's name.

**Why it matters:** with several groups, Board and Forum posts are only on
each group's own page, so they get buried. Cycle 16 fixed this for chat
only.

**When:** after you've used Group chats on Home for a while. If it works
well, it's a candidate for the next plan.

---

## Closed

None yet.
