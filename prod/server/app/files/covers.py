"""Cover pictures: what groups and events share (Cycles 15, 17 and 18).

A cover photo is a file with no module, uploaded from a cover's upload
link. Each photo can come with a small square cut from it (128 px), for
lists that show many groups or events at once. The website and the phone
make that square before uploading; the server doesn't change pictures.

    ready(db, space_id, file_id)       → a finished cover upload of this group's?
    drop_replaced(db, before, after)   → delete the files a cover no longer uses
    in_use()                           → every file id a group or event cover uses
    seen_with_event(db, stored, me)    → is it the cover of an event you can see?
"""

import uuid

from sqlalchemy import delete, exists, or_, select, union
from sqlalchemy.orm import Session

from app.events.models import Event
from app.events.visibility import visible_to
from app.files.models import StoredFile
from app.pages.models import Page

# The cover fields that hold a file id.
FILE_FIELDS = ("file_id", "small_file_id")


def ready(db: Session, space_id: uuid.UUID, file_id: uuid.UUID | None) -> bool:
    """A finished upload of this group's, from a cover upload link (not a
    file from a Files module)."""
    stored = db.get(StoredFile, file_id) if file_id else None
    return (
        stored is not None
        and stored.space_id == space_id
        and stored.module_id is None
        and stored.status == "ready"
    )


def drop_replaced(db: Session, before: dict, after: dict) -> None:
    """Delete the photos the old cover had and the new one doesn't. Their
    stored copies follow (tidy.py)."""
    kept = {after.get(field) for field in FILE_FIELDS} - {None}
    gone = {before.get(field) for field in FILE_FIELDS} - {None} - kept
    if gone:
        ids = [uuid.UUID(str(file_id)) for file_id in gone]
        db.execute(delete(StoredFile).where(StoredFile.id.in_(ids)))


def in_use():  # noqa: ANN201 (a SELECT of text ids)
    """Every file id a group's or an event's cover uses, as text. Deleted
    events keep theirs, for Undo."""
    picks = []
    for field in FILE_FIELDS:
        picks.append(select(Page.cover[field].astext).where(Page.cover[field].astext.isnot(None)))
        picks.append(select(Event.cover[field].astext).where(Event.cover[field].astext.isnot(None)))
    return union(*picks)


def seen_with_event(db: Session, stored: StoredFile, me: uuid.UUID) -> bool:
    """True if this is the cover (or its small square) of an event you can
    see, so people invited from outside the group see it too."""
    text_id = str(stored.id)
    return bool(
        db.scalar(
            select(
                exists().where(
                    Event.space_id == stored.space_id,
                    or_(*(Event.cover[field].astext == text_id for field in FILE_FIELDS)),
                    visible_to(me),
                )
            )
        )
    )
