"""Tasks on Home (Cycle 11): yours, and the ones nobody has taken.

my_tasks        open tasks you're on (said yes, or still asked) in your
                groups, and everything open on your own list; soonest due first
tasks_to_take   open tasks in your groups that nobody is on, due within
                14 days or added in the last 7 ("For you", with Take it)
"""

import uuid
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import exists, or_, select
from sqlalchemy.orm import Session

from app.spaces.models import Membership
from app.spaces.schemas import SpaceBrief
from app.tasks.models import Task, TaskAssignee, TaskList
from app.tasks.routes import tasks_out
from app.tasks.schemas import TaskOut

MOST = 100
SOON = timedelta(days=14)
NEW = timedelta(days=7)


class HomeTask(BaseModel):
    task: TaskOut
    list_id: uuid.UUID
    list_name: str
    space: SpaceBrief | None


def _out(db: Session, tasks: list[Task], me: uuid.UUID) -> list[HomeTask]:
    return [
        HomeTask(
            task=out,
            list_id=task.list_id,
            list_name=task.task_list.name,
            space=SpaceBrief.model_validate(task.task_list.space) if task.task_list.space else None,
        )
        for task, out in zip(tasks, tasks_out(db, tasks, me, edit=True), strict=True)
    ]


def my_tasks(db: Session, me: uuid.UUID) -> list[HomeTask]:
    in_my_groups = exists().where(
        Membership.space_id == TaskList.space_id, Membership.account_id == me
    )
    on_it = exists().where(TaskAssignee.task_id == Task.id, TaskAssignee.account_id == me)
    found = db.scalars(
        select(Task)
        .join(TaskList, TaskList.id == Task.list_id)
        .where(
            Task.done.is_(False),
            Task.deleted_at.is_(None),
            or_(TaskList.owner_id == me, in_my_groups & on_it),
        )
        .order_by(Task.due.asc().nulls_last(), Task.created_at)
        .limit(MOST)
    ).all()
    return _out(db, list(found), me)


def tasks_to_take(db: Session, me: uuid.UUID) -> list[HomeTask]:
    today = datetime.now(UTC).date()
    in_my_groups = exists().where(
        Membership.space_id == TaskList.space_id, Membership.account_id == me
    )
    anyone_on_it = exists().where(TaskAssignee.task_id == Task.id)
    found = db.scalars(
        select(Task)
        .join(TaskList, TaskList.id == Task.list_id)
        .where(
            TaskList.space_id.is_not(None),
            in_my_groups,
            Task.done.is_(False),
            Task.deleted_at.is_(None),
            ~anyone_on_it,
            or_(Task.due <= today + SOON, Task.created_at >= datetime.now(UTC) - NEW),
        )
        .order_by(Task.due.asc().nulls_last(), Task.created_at.desc())
        .limit(MOST)
    ).all()
    return _out(db, list(found), me)
