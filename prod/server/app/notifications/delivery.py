"""Running delivery jobs: one email or one push each (the worker, app/worker.py).

Each job is taken in its own transaction with FOR UPDATE SKIP LOCKED, so two
workers never take the same one. If sending fails, the job tries again after
1 minute, 5 minutes, 30 minutes, and 2 hours, then gives up and keeps the error.
"""

import logging
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.notifications import mail, push
from app.notifications.models import Job, Notification

log = logging.getLogger("worker")

RETRY_AFTER = [
    timedelta(minutes=1),
    timedelta(minutes=5),
    timedelta(minutes=30),
    timedelta(hours=2),
]
KEEP_JOBS = timedelta(days=14)
KEEP_NOTIFICATIONS = timedelta(days=90)

# A sender takes a job's notification and returns "sent" or "skipped" (not
# set up, or the person turned it off), or raises to try again later.
Sender = Callable[[Session, Notification], str]


def not_set_up(db: Session, notification: Notification) -> str:
    return "skipped"


def default_senders() -> dict[str, Sender]:
    """Email through SMTP (mail.py) and pushes through Apple (push.py). Each
    skips when it isn't set up: no SMTP host, or no push key."""
    return {"email": mail.send, "push": push.send}


def run_one(db: Session, senders: dict[str, Sender] | None = None) -> bool:
    """Run the next due job, if any. True if there was one."""
    senders = senders or default_senders()
    now = datetime.now(UTC)
    job = db.scalar(
        select(Job)
        .where(Job.done_at.is_(None), Job.run_at <= now)
        .order_by(Job.run_at)
        .limit(1)
        .with_for_update(of=Job, skip_locked=True)
    )
    if job is None:
        db.rollback()
        return False
    try:
        outcome = senders[job.kind](db, job.notification)
    except Exception as error:  # any failure: try again later
        job.tries += 1
        job.last_error = f"{type(error).__name__}: {error}"[:2000]
        if job.tries > len(RETRY_AFTER):
            job.done_at, job.outcome = now, "failed"
            log.warning("job %s (%s) failed for good: %s", job.id, job.kind, job.last_error)
        else:
            job.run_at = now + RETRY_AFTER[job.tries - 1]
            log.info("job %s (%s) will try again: %s", job.id, job.kind, job.last_error)
    else:
        job.tries += 1
        job.done_at, job.outcome = now, outcome
    db.commit()
    return True


def run_due(db: Session, senders: dict[str, Sender] | None = None) -> int:
    """Run every due job. Returns how many ran."""
    count = 0
    while run_one(db, senders):
        count += 1
    return count


def tidy(db: Session) -> None:
    """Old jobs go after 14 days, and notifications after 90 days."""
    now = datetime.now(UTC)
    db.execute(delete(Job).where(Job.done_at < now - KEEP_JOBS))
    db.execute(delete(Notification).where(Notification.created_at < now - KEEP_NOTIFICATIONS))
    db.commit()
