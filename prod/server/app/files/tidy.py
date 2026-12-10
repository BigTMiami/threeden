"""The worker's part in Files (app/worker.py runs these).

- `delete_stored`: deletes from storage each file the database let go of
  (`storage_deletions`, filled by a trigger whenever a row of `files` is
  deleted). Once a minute or so.
- `tidy`: once an hour, lets go of files nobody will use:
  - uploads never finished, after a day;
  - cover pictures uploaded but never used as a group's or an event's
    cover (or its small square), after a day;
  - profile photos no one uses (never saved, or replaced), after a day;
  - the files and folders of a Files module removed from the page more
    than a week ago (until then, putting the module back brings them back).
"""

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import String, and_, delete, or_, select
from sqlalchemy.orm import Session

from app.accounts.photos import unused_photos
from app.files import covers
from app.files.models import Folder, StorageDeletion, StoredFile
from app.files.storage import get_storage
from app.pages.models import PageModule

log = logging.getLogger("worker")

UNFINISHED = timedelta(days=1)
REMOVED_MODULE = timedelta(days=7)
PER_PASS = 200


def delete_stored(db: Session) -> int:
    """Deletes up to PER_PASS files from storage. Returns how many."""
    storage = get_storage()
    if storage is None:
        return 0
    keys = db.scalars(
        select(StorageDeletion.key).order_by(StorageDeletion.added_at).limit(PER_PASS)
    ).all()
    done = 0
    for key in keys:
        try:
            storage.delete(key)  # nothing there is fine too
        except Exception:
            log.exception("couldn't delete %s from storage; trying again later", key)
            continue
        db.execute(delete(StorageDeletion).where(StorageDeletion.key == key))
        done += 1
    db.commit()
    return done


def tidy(db: Session, now: datetime | None = None) -> int:
    """Lets go of unused files (their stored copies follow). Returns how many rows."""
    now = now or datetime.now(UTC)
    covers_in_use = covers.in_use()
    unused = db.execute(
        delete(StoredFile).where(
            StoredFile.created_at < now - UNFINISHED,
            or_(
                StoredFile.status == "uploading",
                and_(
                    StoredFile.module_id.is_(None),
                    StoredFile.id.cast(String).not_in(covers_in_use),
                ),
            ),
        )
    ).rowcount
    unused += db.execute(unused_photos(now, UNFINISHED)).rowcount
    # A module removed over a week ago: its folders (the database takes
    # their files with them) and the files at its top level.
    removed = select(PageModule.space_id, PageModule.id).where(
        PageModule.type == "vault", PageModule.deleted_at < now - REMOVED_MODULE
    )
    gone = 0
    for space_id, module_id in db.execute(removed).all():
        for table in (Folder, StoredFile):
            gone += db.execute(
                delete(table).where(table.space_id == space_id, table.module_id == module_id)
            ).rowcount
    db.commit()
    return unused + gone
