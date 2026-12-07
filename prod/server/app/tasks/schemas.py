"""What the API sends and takes about task lists and tasks."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from app.spaces.schemas import Person, SpaceBrief
from app.tasks.models import Task, TaskList


class Priority(StrEnum):
    none = ""
    high = "high"
    medium = "medium"
    low = "low"


class Repeat(StrEnum):
    none = ""
    daily = "daily"
    weekly = "weekly"
    monthly = "monthly"


class Lead(StrEnum):
    """When "Remind me" goes off: 9 am on the day it's due, or 6 pm the evening before."""

    morning = "morning"
    evening = "evening"


class Subtask(BaseModel):
    id: str = Field(min_length=1, max_length=60)
    text: str = Field(max_length=500)
    done: bool = False


class AssigneeOut(BaseModel):
    account: Person
    accepted: bool = Field(description="False: asked, and hasn't said yes yet")
    assigned_by: uuid.UUID | None


class TaskAllowed(BaseModel):
    edit: bool = Field(description="Change it, tick it off, assign people, delete it")


class TaskOut(BaseModel):
    id: uuid.UUID
    list_id: uuid.UUID
    text: str
    done: bool
    done_at: datetime | None
    done_by: uuid.UUID | None
    due: date | None
    priority: Priority
    notes: str
    subtasks: list[Subtask]
    repeat: Repeat
    done_count: int
    last_done_due: date | None = Field(
        description="A repeating task: the due date it had before it was last ticked off "
        "(unticking it puts that back)"
    )
    column_id: str = Field(description="The Board view's column (website)")
    color: str
    assignees: list[AssigneeOut]
    my_reminder: Lead | None = Field(description="Your Remind me, if you set one")
    created_by: Person | None
    created_at: datetime
    updated_by: Person | None
    updated_at: datetime
    deleted_at: datetime | None = Field(description="Only set in a 409: it was deleted")
    version: int = Field(description="Send it back with a change; 409 if it changed since")
    allowed: TaskAllowed


class TaskListAllowed(BaseModel):
    add: bool = Field(description="Add tasks to it")
    manage: bool = Field(description="Rename or delete the list")


class TaskListOut(BaseModel):
    id: uuid.UUID
    space: SpaceBrief | None = Field(description="Empty for your own list")
    name: str
    board: dict[str, Any]
    version: int
    created_at: datetime
    tasks: list[TaskOut] = Field(description="Oldest first; done ones included")
    allowed: TaskListAllowed


class TaskConflictOut(BaseModel):
    """409 from a change: the task as it is now (`deleted_at` set if it was deleted)."""

    detail: str
    task: TaskOut


def _text(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        raise ValueError("Say what needs doing.")
    return value


def _name(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        raise ValueError("Give the list a name.")
    return value


class TaskListIn(BaseModel):
    id: uuid.UUID | None = Field(
        default=None, description="Made by the app (sending it again doesn't make a second list)"
    )
    name: str = Field(max_length=100)
    board: dict[str, Any] = Field(default={})
    add_to_page: bool = Field(
        default=True,
        description="Put a Tasks module for it at the end of the group's Home tab. "
        "The website, which makes the module itself, says no.",
    )

    _check_name = field_validator("name")(_name)


class TaskListChanges(BaseModel):
    """Only what changes. Lists have no conflicts: the last name saved wins."""

    name: str | None = Field(default=None, max_length=100)
    board: dict[str, Any] | None = None

    _check_name = field_validator("name")(_name)


class TaskIn(BaseModel):
    id: uuid.UUID | None = Field(
        default=None,
        description="Made by the app, so it can show the task before the server answers "
        "(sending the same one again doesn't make a second task)",
    )
    text: str = Field(max_length=500)
    done: bool = False
    due: date | None = None
    priority: Priority = Priority.none
    notes: str = Field(default="", max_length=10_000)
    subtasks: list[Subtask] = Field(default=[], max_length=100)
    repeat: Repeat = Repeat.none
    column_id: str = Field(default="", max_length=100)
    color: str = Field(default="", max_length=20)
    assignees: list[uuid.UUID] = Field(
        default=[], max_length=50, description="Group members; anyone but you is asked first"
    )

    _check_text = field_validator("text")(_text)


class TaskChanges(BaseModel):
    """Only what you changed, and the `version` you started from (409 with
    the task as it is now, if it changed since). `assignees`, when sent,
    replaces the list: new people are asked, and those left out come off."""

    version: int
    text: str | None = Field(default=None, max_length=500)
    due: date | None = None
    priority: Priority | None = None
    notes: str | None = Field(default=None, max_length=10_000)
    subtasks: list[Subtask] | None = Field(default=None, max_length=100)
    repeat: Repeat | None = None
    column_id: str | None = Field(default=None, max_length=100)
    color: str | None = Field(default=None, max_length=20)
    assignees: list[uuid.UUID] | None = Field(default=None, max_length=50)
    clear: list[Literal["due"]] = Field(
        default=[], description="Fields to empty (no due date), for apps that can't send null"
    )

    _check_text = field_validator("text")(_text)


class DoneIn(BaseModel):
    """Tick it off (`true`) or untick it. A repeating task, ticked off, comes
    back with its next due date; unticking it right after is Undo."""

    done: bool
    today: date | None = Field(
        default=None,
        description="Your date, for a repeating task with no due date (its next one is from today)",
    )


class MeIn(BaseModel):
    """`yes`: take it, or say yes to being asked. `no`: leave it, or say no
    (whoever asked you hears)."""

    answer: Literal["yes", "no"]


class ReminderIn(BaseModel):
    lead: Lead | None = Field(description="null turns it off")
    time_zone: str = Field(default="UTC", description="Yours, e.g. America/Chicago")

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"“{value}” isn’t a time zone (try America/Chicago).") from None
        return value


def task_out(task: Task, me: uuid.UUID, *, edit: bool, reminder: str | None) -> TaskOut:
    return TaskOut(
        id=task.id,
        list_id=task.list_id,
        text=task.text,
        done=task.done,
        done_at=task.done_at,
        done_by=task.done_by,
        due=task.due,
        priority=Priority(task.priority),
        notes=task.notes,
        subtasks=[Subtask.model_validate(s) for s in task.subtasks],
        repeat=Repeat(task.repeat),
        done_count=task.done_count,
        last_done_due=task.last_done_due,
        column_id=task.column_id,
        color=task.color,
        assignees=[
            AssigneeOut(
                account=Person.model_validate(a.account),
                accepted=a.accepted,
                assigned_by=a.assigned_by,
            )
            for a in task.assignees
        ],
        my_reminder=Lead(reminder) if reminder else None,
        created_by=Person.model_validate(task.creator) if task.creator else None,
        created_at=task.created_at,
        updated_by=Person.model_validate(task.editor) if task.editor else None,
        updated_at=task.updated_at,
        deleted_at=task.deleted_at,
        version=task.version,
        allowed=TaskAllowed(edit=edit),
    )


def list_out(
    task_list: TaskList,
    tasks: list[TaskOut],
    allowed: TaskListAllowed,
) -> TaskListOut:
    return TaskListOut(
        id=task_list.id,
        space=SpaceBrief.model_validate(task_list.space) if task_list.space else None,
        name=task_list.name,
        board=task_list.board,
        version=task_list.version,
        created_at=task_list.created_at,
        tasks=tasks,
        allowed=allowed,
    )
