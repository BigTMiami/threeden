"""Task lists and tasks: making, reading, changing, ticking off, taking one
on (or saying no), Remind me, and deleting (with Undo).

Who may do what is in rules.py; docs/dev_plan_3.md's Cycle 11 note has the rest.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.sessions import CurrentAuth
from app.core.db import get_db
from app.core.ids import uuid7
from app.notifications import notify
from app.pages import routes as pages
from app.spaces.access import require, space_for
from app.spaces.models import Membership
from app.spaces.schemas import errors
from app.tasks import rules
from app.tasks.models import Task, TaskAssignee, TaskList, TaskReminder
from app.tasks.schemas import (
    DoneIn,
    MeIn,
    ReminderIn,
    TaskChanges,
    TaskConflictOut,
    TaskIn,
    TaskListAllowed,
    TaskListChanges,
    TaskListIn,
    TaskListOut,
    TaskOut,
    list_out,
    task_out,
)

router = APIRouter(prefix="/api/v1", tags=["tasks"])

DB = Annotated[Session, Depends(get_db)]

LIST_NOT_FOUND = "This list doesn’t exist, or it isn’t yours to see."
NOT_FOUND = "This task doesn’t exist, or it isn’t yours to see."
MEMBERS_ONLY = "Only the group’s members can see its tasks."
CANT_MANAGE = "Only some members can make, rename or delete this group’s lists."
OWN_LIST = "Your own list can’t be deleted."
EDITED = "Someone else changed this task while you were editing."
DELETED = "Someone deleted this task while you were editing."
TAKEN = "There’s already a task (or list) with that id."
NOT_MEMBERS = "People on a task must be in the group."
ONLY_YOU = "Tasks on your own list can only be yours."
MY_LIST = "My tasks"


# ─── Finding things ──────────────────────────────────────────────────────────


def _list_for(db: Session, list_id: uuid.UUID, me: uuid.UUID) -> tuple[TaskList, rules.Access]:
    """The list, if you may see it; 404 otherwise (whether or not it exists)."""
    task_list = db.get(TaskList, list_id)
    found = rules.access(db, task_list, me) if task_list else None
    if found is None or not found.see:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=LIST_NOT_FOUND)
    return task_list, found  # type: ignore[return-value]


def _task_for(
    db: Session, task_id: uuid.UUID, me: uuid.UUID, *, include_deleted: bool = False
) -> tuple[Task, rules.Access]:
    """The task (locked, so changes to it take turns), if you may see it; 404
    otherwise. A deleted task is 404 unless `include_deleted`."""
    task = db.scalar(
        select(Task)
        .where(Task.id == task_id)
        .with_for_update(of=Task)
        .execution_options(populate_existing=True)
    )
    found = rules.access(db, task.task_list, me) if task else None
    if (
        task is None
        or found is None
        or not found.see
        or (task.deleted_at is not None and not include_deleted)
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return task, found


def _reminders(db: Session, me: uuid.UUID, task_ids: list[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not task_ids:
        return {}
    rows = db.execute(
        select(TaskReminder.task_id, TaskReminder.lead).where(
            TaskReminder.account_id == me, TaskReminder.task_id.in_(task_ids)
        )
    ).all()
    return dict(rows)  # type: ignore[arg-type]


def tasks_out(db: Session, tasks: list[Task], me: uuid.UUID, *, edit: bool) -> list[TaskOut]:
    reminders = _reminders(db, me, [t.id for t in tasks])
    return [task_out(t, me, edit=edit, reminder=reminders.get(t.id)) for t in tasks]


def _list_out(db: Session, task_list: TaskList, found: rules.Access) -> TaskListOut:
    live = [t for t in task_list.tasks if t.deleted_at is None]
    return list_out(
        task_list,
        tasks_out(db, live, found.me, edit=found.edit),
        TaskListAllowed(add=found.edit, manage=found.manage),
    )


def _task_reply(db: Session, task_id: uuid.UUID, me: uuid.UUID) -> TaskOut:
    db.expire_all()
    task = db.get(Task, task_id)
    assert task is not None
    found = rules.access(db, task.task_list, me)
    return tasks_out(db, [task], me, edit=found.edit)[0]


# ─── People on a task ────────────────────────────────────────────────────────


def _check_people(db: Session, task_list: TaskList, me: uuid.UUID, ids: list[uuid.UUID]) -> None:
    if not ids:
        return
    if task_list.space_id is None:
        if set(ids) != {me}:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=ONLY_YOU)
        return
    found = set(
        db.scalars(
            select(Membership.account_id).where(
                Membership.space_id == task_list.space_id, Membership.account_id.in_(ids)
            )
        )
    )
    if found != set(ids):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_MEMBERS)


def _set_people(db: Session, task: Task, actor: Account, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Make the task's people `ids`. You're on it at once; anyone else is
    asked. Returns who was asked (for notifications). True if it changed."""
    _check_people(db, task.task_list, actor.id, ids)
    wanted = list(dict.fromkeys(ids))  # no repeats, in the order sent
    current = {a.account_id for a in task.assignees}
    task.assignees[:] = [a for a in task.assignees if a.account_id in wanted]
    asked = set()
    for account_id in wanted:
        if account_id in current:
            continue
        mine = account_id == actor.id
        task.assignees.append(
            TaskAssignee(account_id=account_id, accepted=mine, assigned_by=actor.id)
        )
        if not mine:
            asked.add(account_id)
    return asked


# ─── Lists ───────────────────────────────────────────────────────────────────


@router.get("/spaces/{space_id}/task-lists", responses=errors(401, 403, 404))
def space_task_lists(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> list[TaskListOut]:
    """A group's lists, oldest first, each with its tasks (members only)."""
    me = auth.account.id
    space, role = space_for(db, space_id, me)
    require(role is not None, MEMBERS_ONLY)
    lists = db.scalars(
        select(TaskList).where(TaskList.space_id == space.id).order_by(TaskList.created_at)
    ).all()
    return [_list_out(db, task_list, rules.Access(task_list, me, role)) for task_list in lists]


@router.post(
    "/spaces/{space_id}/task-lists",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409),
)
def create_task_list(
    space_id: uuid.UUID, body: TaskListIn, auth: CurrentAuth, db: DB
) -> TaskListOut:
    """Make a list in a group (`editHomepage`: each list is a Tasks module on
    the group's page)."""
    me = auth.account.id
    space, role = space_for(db, space_id, me)
    require(role is not None, MEMBERS_ONLY)
    task_list = TaskList(
        id=body.id or uuid7(), space_id=space.id, name=body.name, board=body.board, created_by=me
    )
    task_list.space = space
    require(rules.Access(task_list, me, role).manage, CANT_MANAGE)
    if body.id is not None and (existing := db.get(TaskList, body.id)) is not None:
        if existing.space_id != space.id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return _list_out(db, existing, rules.Access(existing, me, role))  # sent twice
    db.add(task_list)
    if body.add_to_page:
        db.flush()
        pages.add_list_to_page(db, space, task_list)
    db.commit()
    return _list_out(db, task_list, rules.Access(task_list, me, role))


@router.get("/me/task-list", responses=errors(401))
def my_task_list(auth: CurrentAuth, db: DB) -> TaskListOut:
    """Your own list ("My tasks"), made the first time you ask. Only you see it."""
    me = auth.account.id
    task_list = db.scalar(select(TaskList).where(TaskList.owner_id == me))
    if task_list is None:
        task_list = TaskList(owner_id=me, name=MY_LIST, created_by=me)
        db.add(task_list)
        try:
            db.commit()
        except IntegrityError:  # made by another request just now
            db.rollback()
            task_list = db.scalar(select(TaskList).where(TaskList.owner_id == me))
    assert task_list is not None
    return _list_out(db, task_list, rules.Access(task_list, me, None))


@router.patch("/task-lists/{list_id}", responses=errors(400, 401, 403, 404))
def update_task_list(
    list_id: uuid.UUID, body: TaskListChanges, auth: CurrentAuth, db: DB
) -> TaskListOut:
    """Rename a list, or save its Board view. The last save wins."""
    task_list, found = _list_for(db, list_id, auth.account.id)
    require(found.manage or (body.name is None and found.edit), CANT_MANAGE)
    changed = False
    if body.name is not None and body.name != task_list.name:
        task_list.name = body.name
        changed = True
    if body.board is not None and body.board != task_list.board:
        task_list.board = body.board
        changed = True
    if changed:
        task_list.version += 1
    db.commit()
    return _list_out(db, task_list, found)


@router.delete(
    "/task-lists/{list_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(400, 401, 403, 404),
)
def delete_task_list(list_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Delete a group's list and its tasks, for everyone. There's no Undo, so
    apps ask first."""
    task_list, found = _list_for(db, list_id, auth.account.id)
    if task_list.space_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=OWN_LIST)
    require(found.manage, CANT_MANAGE)
    pages.list_removed(db, task_list.space_id)
    db.delete(task_list)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─── Tasks ───────────────────────────────────────────────────────────────────


@router.post(
    "/task-lists/{list_id}/tasks",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409),
)
def create_task(list_id: uuid.UUID, body: TaskIn, auth: CurrentAuth, db: DB) -> TaskOut:
    """Add a task. Anyone else you put on it is asked, and hears about it."""
    me = auth.account.id
    task_list, found = _list_for(db, list_id, me)
    if body.id is not None and (existing := db.get(Task, body.id)) is not None:
        if existing.list_id != task_list.id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return _task_reply(db, existing.id, me)  # sent twice: the one it made the first time
    task = Task(
        id=body.id or uuid7(),
        list_id=task_list.id,
        text=body.text,
        done=body.done,
        done_at=datetime.now(UTC) if body.done else None,
        done_by=me if body.done else None,
        due=body.due,
        priority=body.priority.value,
        notes=body.notes,
        subtasks=[s.model_dump() for s in body.subtasks],
        repeat=body.repeat.value,
        column_id=body.column_id,
        color=body.color,
        created_by=me,
        updated_by=me,
    )
    task.task_list = task_list
    db.add(task)
    asked = _set_people(db, task, auth.account, body.assignees)
    db.flush()
    notify.task_assigned(db, task, auth.account, asked)
    db.commit()
    return _task_reply(db, task.id, me)


EDITABLE = ("text", "due", "priority", "notes", "subtasks", "repeat", "column_id", "color")


@router.patch(
    "/tasks/{task_id}",
    responses={**errors(400, 401, 404), 409: {"model": TaskConflictOut}},
)
def update_task(task_id: uuid.UUID, body: TaskChanges, auth: CurrentAuth, db: DB) -> TaskOut:
    """Change some of a task's fields: send only those, and the `version`
    you started from. 409 if it changed (or was deleted) since then, with the
    task as it is now. Ticking it off is `PUT …/done`, which never clashes."""
    me = auth.account.id
    task, found = _task_for(db, task_id, me, include_deleted=True)
    if task.deleted_at is not None or body.version != task.version:
        conflict = TaskConflictOut(
            detail=DELETED if task.deleted_at else EDITED,
            task=tasks_out(db, [task], me, edit=found.edit)[0],
        )
        return JSONResponse(  # type: ignore[return-value]
            conflict.model_dump(mode="json"), status_code=status.HTTP_409_CONFLICT
        )
    sent = body.model_dump(exclude_unset=True)
    sent.update(dict.fromkeys(body.clear))
    changed = False
    for field in EDITABLE:
        if field not in sent:
            continue
        value = sent[field]
        if value is None and field != "due":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"`{field}` can’t be empty.")
        if field in ("priority", "repeat"):
            value = value or ""
        if getattr(task, field) != value:
            setattr(task, field, value)
            changed = True
    asked: set[uuid.UUID] = set()
    if body.assignees is not None:
        before = {(a.account_id, a.accepted) for a in task.assignees}
        asked = _set_people(db, task, auth.account, body.assignees)
        changed |= before != {(a.account_id, a.accepted) for a in task.assignees}
    if changed:
        task.version += 1
        task.updated_by = me
    db.flush()
    notify.task_assigned(db, task, auth.account, asked)
    db.commit()
    return _task_reply(db, task.id, me)


@router.put("/tasks/{task_id}/done", responses=errors(401, 404))
def tick_task(task_id: uuid.UUID, body: DoneIn, auth: CurrentAuth, db: DB) -> TaskOut:
    """Tick a task off, or untick it.

    A repeating task doesn't stay done: it comes back with its next due date
    (a day, a week or a month on), its subtasks unticked. Unticking it then
    (Undo) puts back the date it had.
    """
    me = auth.account.id
    task, _ = _task_for(db, task_id, me)
    today = body.today or datetime.now(UTC).date()
    if task.repeat and body.done:
        task.last_done_due = task.due
        task.due = rules.next_due(task.due, task.repeat, today)
        task.subtasks = [{**s, "done": False} for s in task.subtasks]
        task.done_count += 1
        task.done_at = datetime.now(UTC)
        task.done_by = me
    elif task.repeat and not body.done and task.done_count and task.done_by is not None:
        task.due = task.last_done_due
        task.last_done_due = None
        task.done_count -= 1
        task.done_at = None
        task.done_by = None
    elif task.done != body.done:
        task.done = body.done
        task.done_at = datetime.now(UTC) if body.done else None
        task.done_by = me if body.done else None
    db.commit()
    return _task_reply(db, task.id, me)


@router.put("/tasks/{task_id}/me", responses=errors(400, 401, 404))
def answer_task(task_id: uuid.UUID, body: MeIn, auth: CurrentAuth, db: DB) -> TaskOut:
    """You and this task. `yes`: take it ("I'll take it"), or say yes to being
    asked. `no`: leave it, or say no to being asked (whoever asked hears)."""
    me = auth.account.id
    task, _ = _task_for(db, task_id, me)
    mine = next((a for a in task.assignees if a.account_id == me), None)
    if body.answer == "yes":
        if mine is None:
            _check_people(db, task.task_list, me, [me])
            task.assignees.append(TaskAssignee(account_id=me, accepted=True, assigned_by=me))
        else:
            mine.accepted = True
    elif mine is not None:
        asked_by = mine.assigned_by if not mine.accepted else None
        task.assignees.remove(mine)
        db.flush()
        if asked_by is not None and asked_by != me:
            notify.task_declined(db, task, auth.account, asked_by)
    db.commit()
    return _task_reply(db, task.id, me)


@router.put("/tasks/{task_id}/reminder", responses=errors(401, 404))
def set_task_reminder(task_id: uuid.UUID, body: ReminderIn, auth: CurrentAuth, db: DB) -> TaskOut:
    """Remind me: at 9 am on the day it's due (`morning`), or 6 pm the evening
    before (`evening`), in your time zone, unless it's done by then. `null`
    turns it off. A task with no due date has nothing to remind you of yet:
    the reminder waits until it has one."""
    me = auth.account.id
    task, _ = _task_for(db, task_id, me)
    reminder = db.get(TaskReminder, (task.id, me))
    if body.lead is None:
        if reminder is not None:
            db.delete(reminder)
    elif reminder is None:
        db.add(
            TaskReminder(
                task_id=task.id, account_id=me, lead=body.lead.value, time_zone=body.time_zone
            )
        )
    elif (reminder.lead, reminder.time_zone) != (body.lead.value, body.time_zone):
        reminder.lead = body.lead.value
        reminder.time_zone = body.time_zone
        reminder.sent_for = None  # a new time: it can go out again
    db.commit()
    return _task_reply(db, task.id, me)


@router.delete(
    "/tasks/{task_id}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(401, 404)
)
def delete_task(task_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Delete a task: it's gone for everyone. `POST …/restore` brings it back (Undo)."""
    me = auth.account.id
    task, _ = _task_for(db, task_id, me)
    task.deleted_at = datetime.now(UTC)
    task.updated_by = me
    task.version += 1
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/tasks/{task_id}/restore", responses=errors(401, 404))
def restore_task(task_id: uuid.UUID, auth: CurrentAuth, db: DB) -> TaskOut:
    """Undo a delete. Returns the task."""
    me = auth.account.id
    task, _ = _task_for(db, task_id, me, include_deleted=True)
    if task.deleted_at is not None:
        task.deleted_at = None
        task.updated_by = me
        task.version += 1
        db.commit()
    return _task_reply(db, task.id, me)
