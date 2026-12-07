"""The bell, notification settings, muting a group, and iPhones for pushes."""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.models import AuthSession
from app.auth.sessions import CurrentAuth
from app.core.db import get_db
from app.live.changes import note_bell
from app.notifications import bell
from app.notifications.models import Device, Notification
from app.notifications.preferences import NotificationSettings, settings_of
from app.notifications.schemas import (
    DeviceIn,
    MarkRead,
    MuteIn,
    MuteOut,
    NotificationPage,
    SettingsChanges,
    UnreadCount,
    line_out,
)
from app.spaces.access import refuse, space_for
from app.spaces.models import Membership
from app.spaces.schemas import errors
from app.tasks.models import TaskAssignee

router = APIRouter(prefix="/api/v1", tags=["notifications"])

DB = Annotated[Session, Depends(get_db)]


# ─── The bell ────────────────────────────────────────────────────────────────


@router.get("/me/notifications", responses=errors(401))
def read_notifications(
    auth: CurrentAuth, db: DB, until: Annotated[datetime | None, Query()] = None
) -> NotificationPage:
    """The bell's lines, newest first, 30 at a time. Answers to an event
    within three days of each other are one line ("Maya and 3 others are
    going"). For more, ask again with `until` set to `next`."""
    lines, after = bell.page(db, auth.account.id, until)
    asked = [line.first.task_id for line in lines if line.first.kind == "task_assigned"]
    waiting = (
        set(
            db.scalars(
                select(TaskAssignee.task_id).where(
                    TaskAssignee.account_id == auth.account.id,
                    TaskAssignee.accepted.is_(False),
                    TaskAssignee.task_id.in_([t for t in asked if t]),
                )
            )
        )
        if asked
        else set()
    )
    return NotificationPage(lines=[line_out(line, waiting) for line in lines], next=after)


@router.get("/me/notifications/unread-count", responses=errors(401))
def unread_count(auth: CurrentAuth, db: DB) -> UnreadCount:
    """How many lines are unread: the bell's dot and the app's badge. Small,
    so the website can ask every minute."""
    return UnreadCount(count=bell.unread_count(db, auth.account.id))


@router.post("/me/notifications/read", responses=errors(401))
def mark_read(body: MarkRead, auth: CurrentAuth, db: DB) -> UnreadCount:
    """Mark a line read: send all its `ids`. Returns the new unread count."""
    if body.ids:
        db.execute(
            update(Notification)
            .where(
                Notification.account_id == auth.account.id,
                Notification.id.in_(body.ids),
                Notification.read_at.is_(None),
            )
            .values(read_at=datetime.now(UTC))
        )
        note_bell(db, auth.account.id)  # your other devices' bells
        db.commit()
    return UnreadCount(count=bell.unread_count(db, auth.account.id))


@router.post("/me/notifications/read-all", responses=errors(401))
def mark_all_read(auth: CurrentAuth, db: DB) -> UnreadCount:
    """Mark everything read."""
    db.execute(
        update(Notification)
        .where(Notification.account_id == auth.account.id, Notification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
    note_bell(db, auth.account.id)  # your other devices' bells
    db.commit()
    return UnreadCount(count=0)


# ─── Settings ────────────────────────────────────────────────────────────────


@router.get("/me/notification-settings", responses=errors(401))
def read_notification_settings(auth: CurrentAuth) -> NotificationSettings:
    """How you hear about things: email on or off, and which pushes."""
    return settings_of(auth.account.notification_settings)


@router.patch("/me/notification-settings", responses=errors(401))
def update_notification_settings(
    body: SettingsChanges, auth: CurrentAuth, db: DB
) -> NotificationSettings:
    """Change your settings: send only what changes. Returns all of them."""
    changes = body.model_dump(exclude_none=True)
    settings = settings_of(auth.account.notification_settings).model_copy(update=changes)
    # A new dict, so SQLAlchemy sees the change.
    auth.account.notification_settings = settings.model_dump()
    db.commit()
    return settings


@router.put("/spaces/{space_id}/mute", responses=errors(401, 403, 404))
def mute_space(space_id: uuid.UUID, body: MuteIn, auth: CurrentAuth, db: DB) -> MuteOut:
    """Mute a group (for you): no notifications about its new events.
    Invitations and changes to events you're going to still come."""
    me = auth.account.id
    space, role = space_for(db, space_id, me)
    if role is None:
        raise refuse("Only members can mute a group.")
    membership = db.get(Membership, (space.id, me))
    assert membership is not None
    membership.muted = body.muted
    db.commit()
    return MuteOut(muted=body.muted)


# ─── iPhones ─────────────────────────────────────────────────────────────────


@router.put("/me/devices", status_code=status.HTTP_204_NO_CONTENT, responses=errors(401))
def register_device(body: DeviceIn, auth: CurrentAuth, db: DB) -> Response:
    """The app sends Apple's push token each time it starts. The token
    belongs to this sign-in: signing out stops this phone's pushes. If
    another sign-in on the same phone had it, this one takes it over."""
    token = body.token.lower()
    device = db.scalar(select(Device).where(Device.token == token))
    if device is None:
        device = Device(token=token, session_id=auth.session.id)
        db.add(device)
    device.session_id = auth.session.id
    device.environment = body.environment
    device.app_version = body.app_version
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/me/devices/{token}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(401, 404)
)
def remove_device(token: str, auth: CurrentAuth, db: DB) -> Response:
    """The app turns pushes off for this phone."""
    device = db.scalar(
        select(Device)
        .join(AuthSession, AuthSession.id == Device.session_id)
        .where(Device.token == token.lower(), AuthSession.account_id == auth.account.id)
    )
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such device.")
    db.delete(device)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
