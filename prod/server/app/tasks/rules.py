"""Who may see and change task lists and tasks, and when a repeating task
comes back (Cycle 11; docs/dev_plan_3.md, the design note).

    see, add, edit, tick off,    a group's members (your own list: only you)
    assign, delete
    make, rename, delete a list  `editHomepage` (each list is a module on
                                 the group's page); your own list: only you,
                                 and it can't be deleted
"""

import calendar
import uuid
from datetime import date, timedelta

from sqlalchemy.orm import Session

from app.spaces.access import can, role_in
from app.tasks.models import TaskList


class Access:
    """One person's access to one list."""

    def __init__(self, task_list: TaskList, me: uuid.UUID, role: str | None) -> None:
        self.list = task_list
        self.me = me
        self.role = role

    @property
    def mine(self) -> bool:
        return self.list.owner_id == self.me

    @property
    def see(self) -> bool:
        return self.mine or (self.list.space_id is not None and self.role is not None)

    @property
    def edit(self) -> bool:
        """Add, change, tick off, assign and delete tasks."""
        return self.see

    @property
    def manage(self) -> bool:
        """Rename the list, or delete it."""
        if self.list.space is None:
            return self.mine
        return can(self.list.space, self.role, "editHomepage")


def access(db: Session, task_list: TaskList, me: uuid.UUID) -> Access:
    role = role_in(db, task_list.space_id, me) if task_list.space_id else None
    return Access(task_list, me, role)


def next_due(due: date | None, repeat: str, today: date) -> date:
    """The next due date after `due` (or today): a day, a week, or a month on.
    A month on from the 31st is the last day of a shorter month."""
    start = due or today
    if repeat == "daily":
        return start + timedelta(days=1)
    if repeat == "weekly":
        return start + timedelta(days=7)
    year, month = (start.year + 1, 1) if start.month == 12 else (start.year, start.month + 1)
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))
