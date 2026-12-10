"""Profile photos (Cycle 19).

    POST /me/photo/uploads      an upload link for a new photo (at most 2 MB)
    POST /me/photo/{id}/done    the upload has finished
    GET  /photos/{id}/link      a link to a photo, for 10 minutes (the app)
    GET  /photos/{id}/open      sent on to one (the website)

Anyone signed in can see anyone's photo, like their name. A new photo is
yours once it's done, and it shows once you save it with PATCH /me. The
photo it replaces is deleted then; photos never saved are deleted after a
day (app/files/tidy.py).
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.accounts.models import Account, AccountPhoto
from app.accounts.schemas import PhotoUploadIn, PhotoUploadOut
from app.auth.sessions import CurrentAuth
from app.core.db import get_db
from app.core.ids import uuid7
from app.files.schemas import LinkOut
from app.files.storage import DOWNLOAD_SECONDS, UPLOAD_SECONDS, Storage, get_storage, photo_key_for
from app.spaces.schemas import errors

router = APIRouter(prefix="/api/v1", tags=["me"])

DB = Annotated[Session, Depends(get_db)]
MaybeStorage = Annotated[Storage | None, Depends(get_storage)]

MAX_PHOTO_BYTES = 2 * 1024 * 1024
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
NOT_A_PICTURE = "A profile photo has to be a picture: JPEG, PNG, WebP or GIF."
TOO_BIG = "That picture is too big. Profile photos can be up to 2 MB."
NOT_SET_UP = "Photos aren’t set up on this server yet."
NOT_FOUND = "There’s no photo with that id."
NOT_ARRIVED = "The photo didn’t arrive. Try uploading it again."
WRONG_SIZE = "The photo that arrived isn’t the size it should be. Try uploading it again."


def _storage(storage: Storage | None) -> Storage:
    if storage is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=NOT_SET_UP)
    return storage


def _origin(request: Request) -> str:
    return str(request.base_url).rstrip("/")


def _mine(db: Session, photo_id: uuid.UUID, me: uuid.UUID) -> AccountPhoto:
    photo = db.get(AccountPhoto, photo_id)
    if photo is None or photo.account_id != me:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return photo


def ready_photo(db: Session, photo_id: uuid.UUID, me: uuid.UUID) -> bool:
    """A finished upload of yours, to save as your photo."""
    photo = db.get(AccountPhoto, photo_id)
    return photo is not None and photo.account_id == me and photo.status == "ready"


def drop_photo(db: Session, photo_id: uuid.UUID | None) -> None:
    """Delete a photo no longer used (its stored copy follows)."""
    if photo_id is not None:
        db.execute(delete(AccountPhoto).where(AccountPhoto.id == photo_id))


@router.post(
    "/me/photo/uploads",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 503),
)
def start_photo_upload(
    body: PhotoUploadIn, request: Request, auth: CurrentAuth, db: DB, storage: MaybeStorage
) -> PhotoUploadOut:
    """An upload link for a new profile photo: a square picture, at most 2 MB.
    The apps send a 256 × 256 JPEG."""
    if body.type not in PHOTO_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_A_PICTURE)
    if body.size > MAX_PHOTO_BYTES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=TOO_BIG)
    store = _storage(storage)
    me = auth.account.id
    photo_id = uuid7()
    photo = AccountPhoto(
        id=photo_id,
        account_id=me,
        type=body.type,
        size=body.size,
        key=photo_key_for(me, photo_id),
    )
    db.add(photo)
    db.commit()
    form = store.upload_form(photo.key, photo.type, photo.size, _origin(request))
    return PhotoUploadOut(
        photo_id=photo_id,
        url=form.url,
        fields=form.fields,
        expires_at=datetime.now(UTC) + timedelta(seconds=UPLOAD_SECONDS),
    )


@router.post(
    "/me/photo/{photo_id}/done",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(400, 401, 404, 503),
)
def finish_photo_upload(
    photo_id: uuid.UUID, auth: CurrentAuth, db: DB, storage: MaybeStorage
) -> Response:
    """The photo has arrived in storage. Save it as yours with PATCH /me."""
    photo = _mine(db, photo_id, auth.account.id)
    if photo.status == "ready":
        return Response(status_code=status.HTTP_204_NO_CONTENT)  # sent twice
    arrived = _storage(storage).size(photo.key)
    if arrived is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_ARRIVED)
    if arrived != photo.size:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=WRONG_SIZE)
    photo.status = "ready"
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _viewable(db: Session, photo_id: uuid.UUID) -> AccountPhoto:
    """Someone's photo, once it has arrived in storage."""
    photo = db.get(AccountPhoto, photo_id)
    if photo is None or photo.status != "ready":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return photo


def _link(photo: AccountPhoto, storage: Storage | None, request: Request) -> str:
    return _storage(storage).download_url(photo.key, "photo.jpg", photo.type, _origin(request))


@router.get("/photos/{photo_id}/link", responses=errors(401, 404, 503))
def photo_link(
    photo_id: uuid.UUID, request: Request, auth: CurrentAuth, db: DB, storage: MaybeStorage
) -> LinkOut:
    """A link to someone's profile photo that works for 10 minutes."""
    photo = _viewable(db, photo_id)
    return LinkOut(
        url=_link(photo, storage, request),
        expires_at=datetime.now(UTC) + timedelta(seconds=DOWNLOAD_SECONDS),
    )


@router.get(
    "/photos/{photo_id}/open",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses=errors(401, 404, 503),
)
def open_photo(
    photo_id: uuid.UUID, request: Request, auth: CurrentAuth, db: DB, storage: MaybeStorage
) -> RedirectResponse:
    """Sends the browser on to a fresh link to the photo. A photo never
    changes (a new one gets a new id), so the browser may keep it a while."""
    photo = _viewable(db, photo_id)
    response = RedirectResponse(_link(photo, storage, request), status.HTTP_302_FOUND)
    response.headers["Cache-Control"] = "private, max-age=300"
    return response


def unused_photos(now: datetime, after: timedelta):  # noqa: ANN201 (a DELETE)
    """Photos older than `after` that no account uses: never saved, or replaced."""
    in_use = select(Account.photo_id).where(Account.photo_id.isnot(None))
    return delete(AccountPhoto).where(
        AccountPhoto.created_at < now - after, AccountPhoto.id.not_in(in_use)
    )
