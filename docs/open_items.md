# 3den: open items

Things we've decided to come back to later. Each one says what it is, why
it matters, and when to pick it up. When one is done, move it to "Closed"
with the date.

---

## Open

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

---

## Closed

None yet.
