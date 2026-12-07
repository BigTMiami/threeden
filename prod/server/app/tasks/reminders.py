"""Remind me: the worker sends task reminders when they're due (Cycle 11).

A reminder goes off at 9 am on the day the task is due (`morning`) or 6 pm
the evening before (`evening`), in the time zone of whoever set it. It's
sent once for each due date, and only if the task isn't done and isn't
deleted, and the day it's due hasn't ended. A repeating task gets a new due
date when it's ticked off, so its reminder goes out again for the next one.
"""

from sqlalchemy import Date, case, cast, func, select, text
from sqlalchemy.orm import Session

from app.notifications import notify
from app.tasks.models import Task, TaskReminder

# Local time on the day, as Postgres intervals from midnight.
MORNING = text("interval '9 hours'")
EVENING = text("interval '-6 hours'")  # 6 pm the day before


def send_due(db: Session) -> int:
    """Send every reminder that's due now. Returns how many were sent."""
    local_midnight = cast(Task.due, Date)
    goes_off = func.timezone(
        TaskReminder.time_zone,
        local_midnight + case((TaskReminder.lead == "morning", MORNING), else_=EVENING),
    )
    day_ends = func.timezone(TaskReminder.time_zone, local_midnight + text("interval '1 day'"))
    due = db.execute(
        select(TaskReminder, Task)
        .join(Task, Task.id == TaskReminder.task_id)
        .where(
            Task.due.is_not(None),
            Task.done.is_(False),
            Task.deleted_at.is_(None),
            TaskReminder.sent_for.is_distinct_from(Task.due),
            goes_off <= func.now(),
            func.now() < day_ends,
        )
        .with_for_update(of=TaskReminder, skip_locked=True)
    ).all()
    for reminder, task in due:
        notify.task_due(db, task, reminder.account_id, reminder.lead)
        reminder.sent_for = task.due
    db.commit()
    return len(due)
