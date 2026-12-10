"""A group's Files: folders, uploads, and links to open files (Cycle 15).

    GET    /spaces/{id}/files/{module}              any member
    POST   /spaces/{id}/files/{module}/folders      createInVault
    PATCH  /folders/{id}                            createInVault (rename, move)
    DELETE /folders/{id}                            moderate, or its maker if all inside is theirs
    POST   /spaces/{id}/files/{module}/uploads      createInVault: an upload link
    POST   /spaces/{id}/cover/uploads               customizeAppearance: one for the cover
    POST   /spaces/{id}/event-covers/uploads        createEvents: one for an event's cover
    POST   /files/{id}/done                         its uploader, once it's in storage
    PATCH  /files/{id}                              createInVault (rename, move)
    PUT    /files/{id}/move, /folders/{id}/move     createInVault (move; the app's way)
    DELETE /files/{id}                              its uploader, or moderate
    GET    /files/{id}/link                         any member: a download link (the app)
    GET    /files/{id}/open                         any member: sent on to one (the website)

An event's cover can be opened by anyone who can see the event, members
or not (Cycle 18).

docs/dev_plan_files.md has the design: files go straight between the app
and storage, with short-lived links signed here.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.sessions import CurrentAuth
from app.core.db import get_db
from app.core.ids import uuid7
from app.files import covers
from app.files.models import MAX_FILE_BYTES, MAX_GROUP_BYTES, Folder, StoredFile
from app.files.schemas import (
    CoverUploadIn,
    FileChanges,
    FileOut,
    FilesAllowed,
    FilesOut,
    FolderChanges,
    FolderIn,
    FolderOut,
    ItemAllowed,
    LinkOut,
    MoveIn,
    UploadIn,
    UploadOut,
)
from app.files.storage import DOWNLOAD_SECONDS, UPLOAD_SECONDS, Storage, get_storage, key_for
from app.pages.models import PageModule
from app.spaces.access import can, require, role_in, space_for
from app.spaces.models import Space
from app.spaces.schemas import Person, errors

router = APIRouter(prefix="/api/v1", tags=["files"])

DB = Annotated[Session, Depends(get_db)]
MaybeStorage = Annotated[Storage | None, Depends(get_storage)]

MEMBERS_ONLY = "Only the group’s members can see its files."
NO_FILES = "There’s no Files module with that id on this group’s page."
NOT_FOUND = "This file doesn’t exist, or it isn’t yours to see."
FOLDER_NOT_FOUND = "This folder doesn’t exist, or it isn’t yours to see."
NOT_SET_UP = "Files isn’t set up on this server yet."
CANT_ADD = "Only some members can add files and folders here."
CANT_DELETE = "Only whoever uploaded it, or a moderator, can delete it."
CANT_DELETE_FOLDER = "Only a moderator can delete a folder with other people’s files in it."
CANT_COVER = "Only some members can change this group’s cover."
CANT_EVENT_COVER = "Only some members can add events to this group, or change their covers."
INTO_ITSELF = "A folder can’t go inside itself."
TAKEN = "There’s already a file or folder with that id."
NOT_ARRIVED = "The file didn’t arrive. Try uploading it again."
WRONG_SIZE = "The file that arrived isn’t the size it should be. Try uploading it again."
NOT_YOURS = "Only whoever is uploading it can finish the upload."
COVER_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
NOT_A_PICTURE = "A cover has to be a picture: JPEG, PNG, WebP or GIF."


def _mb(size: int) -> str:
    mb = size / (1024 * 1024)
    return f"{mb:.0f} MB" if mb >= 10 else f"{mb:.1f} MB"


# ─── Finding things ──────────────────────────────────────────────────────────


class Found:
    """Where something is, and what you may do there."""

    def __init__(self, space: Space, role: str, me: uuid.UUID) -> None:
        self.space, self.role, self.me = space, role, me
        self.may_add = can(space, role, "createInVault")
        self.moderator = can(space, role, "moderate")

    def file_allowed(self, uploader: uuid.UUID | None) -> ItemAllowed:
        return ItemAllowed(edit=self.may_add, delete=uploader == self.me or self.moderator)


def _member(db: Session, space_id: uuid.UUID, me: uuid.UUID) -> Found:
    space, role = space_for(db, space_id, me)
    require(role is not None, MEMBERS_ONLY)
    return Found(space, role, me)  # type: ignore[arg-type]


def _module(db: Session, space_id: uuid.UUID, module_id: str, me: uuid.UUID) -> Found:
    """The Files module, if you're in the group; 404 otherwise."""
    found = _member(db, space_id, me)
    module = db.get(PageModule, (found.space.id, module_id))
    if module is None or module.deleted_at is not None or module.type != "vault":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_FILES)
    return found


def _file(db: Session, file_id: uuid.UUID, me: uuid.UUID) -> tuple[StoredFile, Found]:
    """The file, if you're in its group; 404 otherwise (whether or not it exists)."""
    stored = db.get(StoredFile, file_id)
    space, role = space_for(db, stored.space_id, me) if stored else (None, None)
    if stored is None or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return stored, Found(space, role, me)  # type: ignore[arg-type]


def _viewable_file(db: Session, file_id: uuid.UUID, me: uuid.UUID) -> StoredFile:
    """A file to open: one of your group's, or the cover of an event you can
    see. 404 otherwise."""
    stored = db.get(StoredFile, file_id)
    if stored is not None:
        member = role_in(db, stored.space_id, me) is not None
        if member or covers.seen_with_event(db, stored, me):
            return stored
    raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)


def _folder(db: Session, folder_id: uuid.UUID, me: uuid.UUID) -> tuple[Folder, Found]:
    folder = db.get(Folder, folder_id)
    space, role = space_for(db, folder.space_id, me) if folder else (None, None)
    if folder is None or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=FOLDER_NOT_FOUND)
    return folder, Found(space, role, me)  # type: ignore[arg-type]


def _folder_in(db: Session, found: Found, module_id: str, folder_id: uuid.UUID | None) -> None:
    """A folder to put something in: in this module, or the top level."""
    if folder_id is None:
        return
    folder = db.get(Folder, folder_id)
    if folder is None or folder.space_id != found.space.id or folder.module_id != module_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=FOLDER_NOT_FOUND)


def _storage(storage: Storage | None) -> Storage:
    if storage is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=NOT_SET_UP)
    return storage


def _origin(request: Request) -> str:
    """The address this request came to (for links signed for it, on the Mac)."""
    return str(request.base_url).rstrip("/")


def used(db: Session, space_id: uuid.UUID) -> int:
    """Bytes the group uses: every file, uploading or ready, cover included."""
    return int(
        db.scalar(
            select(func.coalesce(func.sum(StoredFile.size), 0)).where(
                StoredFile.space_id == space_id
            )
        )
        or 0
    )


def _check_size(db: Session, space: Space, size: int) -> None:
    if size > MAX_FILE_BYTES:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail=f"This file is {_mb(size)}. Files can be up to {_mb(MAX_FILE_BYTES)}.",
        )
    left = MAX_GROUP_BYTES - used(db, space.id)
    if size > left:
        room = _mb(max(left, 0))
        detail = f"{space.name} has {room} of space left, and this file is {_mb(size)}."
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=detail)


# ─── What apps get ───────────────────────────────────────────────────────────


def file_out(stored: StoredFile, found: Found) -> FileOut:
    return FileOut(
        id=stored.id,
        space_id=stored.space_id,
        module_id=stored.module_id,
        folder_id=stored.folder_id,
        name=stored.name,
        type=stored.type,
        size=stored.size,
        status=stored.status,  # type: ignore[arg-type]
        uploaded_by=Person.model_validate(stored.uploader) if stored.uploader else None,
        created_at=stored.created_at,
        updated_at=stored.updated_at,
        allowed=found.file_allowed(stored.uploaded_by),
    )


def _folder_out(db: Session, folder: Folder, found: Found) -> FolderOut:
    return FolderOut(
        id=folder.id,
        parent_id=folder.parent_id,
        name=folder.name,
        created_by=Person.model_validate(folder.creator) if folder.creator else None,
        created_at=folder.created_at,
        allowed=ItemAllowed(edit=found.may_add, delete=_may_delete_folder(db, folder, found)),
    )


def _inside(db: Session, folder: Folder) -> tuple[list[uuid.UUID], list[StoredFile]]:
    """The folder and every folder inside it (ids), and all their files."""
    ids, look = [folder.id], [folder.id]
    while look:
        look = list(db.scalars(select(Folder.id).where(Folder.parent_id.in_(look))))
        ids += look
    files = list(db.scalars(select(StoredFile).where(StoredFile.folder_id.in_(ids))))
    return ids, files


def _may_delete_folder(db: Session, folder: Folder, found: Found) -> bool:
    if found.moderator:
        return True
    if folder.created_by != found.me:
        return False
    ids, files = _inside(db, folder)
    others = db.scalar(
        select(func.count())
        .select_from(Folder)
        .where(Folder.id.in_(ids), Folder.created_by != found.me)
    )
    return not others and all(f.uploaded_by == found.me for f in files)


# ─── Reading ─────────────────────────────────────────────────────────────────


@router.get("/spaces/{space_id}/files/{module_id}", responses=errors(401, 403, 404))
def files(
    space_id: uuid.UUID, module_id: str, auth: CurrentAuth, db: DB, storage: MaybeStorage
) -> FilesOut:
    """A Files module's folders and ready files (members only)."""
    found = _module(db, space_id, module_id, auth.account.id)
    where = (Folder.space_id == found.space.id, Folder.module_id == module_id)
    folders = db.scalars(select(Folder).where(*where).order_by(func.lower(Folder.name))).all()
    stored = db.scalars(
        select(StoredFile)
        .where(
            StoredFile.space_id == found.space.id,
            StoredFile.module_id == module_id,
            StoredFile.status == "ready",
        )
        .order_by(func.lower(StoredFile.name))
    ).all()
    return FilesOut(
        space_id=found.space.id,
        module_id=module_id,
        folders=[_folder_out(db, f, found) for f in folders],
        files=[file_out(f, found) for f in stored],
        used=used(db, found.space.id),
        ready=storage is not None,
        allowed=FilesAllowed(add=found.may_add, moderate=found.moderator),
    )


# ─── Folders ─────────────────────────────────────────────────────────────────


@router.post(
    "/spaces/{space_id}/files/{module_id}/folders",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409),
)
def create_folder(
    space_id: uuid.UUID, module_id: str, body: FolderIn, auth: CurrentAuth, db: DB
) -> FolderOut:
    """Make a folder (createInVault)."""
    me = auth.account.id
    found = _module(db, space_id, module_id, me)
    require(found.may_add, CANT_ADD)
    if body.id is not None and (existing := db.get(Folder, body.id)) is not None:
        if existing.space_id != found.space.id or existing.created_by != me:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return _folder_out(db, existing, found)  # sent twice
    _folder_in(db, found, module_id, body.parent_id)
    folder = Folder(
        id=body.id or uuid7(),
        space_id=found.space.id,
        module_id=module_id,
        parent_id=body.parent_id,
        name=body.name,
        created_by=me,
    )
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return _folder_out(db, folder, found)


@router.patch("/folders/{folder_id}", responses=errors(400, 401, 403, 404))
def update_folder(
    folder_id: uuid.UUID, body: FolderChanges, auth: CurrentAuth, db: DB
) -> FolderOut:
    """Rename a folder, or move it (`parent_id`; null for the top level)."""
    folder, found = _folder(db, folder_id, auth.account.id)
    require(found.may_add, CANT_ADD)
    if body.name is not None:
        folder.name = body.name
    if "parent_id" in body.model_fields_set and body.parent_id != folder.parent_id:
        _folder_in(db, found, folder.module_id, body.parent_id)
        inside, _ = _inside(db, folder)
        if body.parent_id in inside:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=INTO_ITSELF)
        folder.parent_id = body.parent_id
    db.commit()
    db.refresh(folder)
    return _folder_out(db, folder, found)


@router.put("/folders/{folder_id}/move", responses=errors(400, 401, 403, 404))
def move_folder(folder_id: uuid.UUID, body: MoveIn, auth: CurrentAuth, db: DB) -> FolderOut:
    """Move a folder into another (`to`), or to the top level (no `to`)."""
    return update_folder(folder_id, FolderChanges(parent_id=body.to), auth, db)


@router.delete(
    "/folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(401, 403, 404)
)
def delete_folder(folder_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Delete a folder and everything in it (its stored files go too)."""
    folder, found = _folder(db, folder_id, auth.account.id)
    require(_may_delete_folder(db, folder, found), CANT_DELETE_FOLDER)
    # The files first, so each deletion is seen (live updates); the database
    # takes the folders inside with it.
    _, inside = _inside(db, folder)
    for stored in inside:
        db.delete(stored)
    db.flush()
    db.delete(folder)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─── Uploading ───────────────────────────────────────────────────────────────


def _upload_out(stored: StoredFile, found: Found, storage: Storage, request: Request) -> UploadOut:
    form = storage.upload_form(stored.key, stored.type, stored.size, _origin(request))
    return UploadOut(
        file=file_out(stored, found),
        url=form.url,
        fields=form.fields,
        expires_at=datetime.now(UTC) + timedelta(seconds=UPLOAD_SECONDS),
    )


def _start_upload(
    db: Session,
    found: Found,
    module_id: str | None,
    body: UploadIn | CoverUploadIn,
    folder_id: uuid.UUID | None,
    storage: Storage,
    request: Request,
) -> UploadOut:
    me = found.me
    if body.id is not None and (existing := db.get(StoredFile, body.id)) is not None:
        if existing.space_id != found.space.id or existing.uploaded_by != me:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return _upload_out(existing, found, storage, request)  # sent twice: a fresh link
    _check_size(db, found.space, body.size)
    file_id = body.id or uuid7()
    stored = StoredFile(
        id=file_id,
        space_id=found.space.id,
        module_id=module_id,
        folder_id=folder_id,
        name=body.name,
        type=body.type,
        size=body.size,
        key=key_for(found.space.id, file_id),
        uploaded_by=me,
    )
    db.add(stored)
    db.commit()
    db.refresh(stored)
    return _upload_out(stored, found, storage, request)


@router.post(
    "/spaces/{space_id}/files/{module_id}/uploads",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409, 503),
)
def start_upload(
    space_id: uuid.UUID,
    module_id: str,
    body: UploadIn,
    request: Request,
    auth: CurrentAuth,
    db: DB,
    storage: MaybeStorage,
) -> UploadOut:
    """An upload link for one file (createInVault): at most 25 MB, and only
    while the group stays under 1 GB. Others see it once it's done."""
    found = _module(db, space_id, module_id, auth.account.id)
    require(found.may_add, CANT_ADD)
    _folder_in(db, found, module_id, body.folder_id)
    return _start_upload(db, found, module_id, body, body.folder_id, _storage(storage), request)


@router.post(
    "/spaces/{space_id}/cover/uploads",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409, 503),
)
def start_cover_upload(
    space_id: uuid.UUID,
    body: CoverUploadIn,
    request: Request,
    auth: CurrentAuth,
    db: DB,
    storage: MaybeStorage,
) -> UploadOut:
    """An upload link for a cover picture (customizeAppearance). Once it's
    done, save the page with `cover: {"kind": "photo", "file_id": …}`."""
    found = _member(db, space_id, auth.account.id)
    require(can(found.space, found.role, "customizeAppearance"), CANT_COVER)
    if body.type not in COVER_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_A_PICTURE)
    return _start_upload(db, found, None, body, None, _storage(storage), request)


@router.post(
    "/spaces/{space_id}/event-covers/uploads",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409, 503),
)
def start_event_cover_upload(
    space_id: uuid.UUID,
    body: CoverUploadIn,
    request: Request,
    auth: CurrentAuth,
    db: DB,
    storage: MaybeStorage,
) -> UploadOut:
    """An upload link for an event's cover photo, or its small square
    (Cycle 18). It works before the event is made. Once it's done, send it
    as the event's `cover`. If it isn't used within a day, it's deleted."""
    found = _member(db, space_id, auth.account.id)
    require(can(found.space, found.role, "createEvents"), CANT_EVENT_COVER)
    if body.type not in COVER_TYPES:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_A_PICTURE)
    return _start_upload(db, found, None, body, None, _storage(storage), request)


@router.post("/files/{file_id}/done", responses=errors(400, 401, 403, 404, 503))
def finish_upload(file_id: uuid.UUID, auth: CurrentAuth, db: DB, storage: MaybeStorage) -> FileOut:
    """The upload is finished: checked in storage, then shown to the group."""
    stored, found = _file(db, file_id, auth.account.id)
    if stored.status == "ready":
        return file_out(stored, found)  # sent twice
    require(stored.uploaded_by == found.me, NOT_YOURS)
    arrived = _storage(storage).size(stored.key)
    if arrived is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_ARRIVED)
    if arrived != stored.size:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=WRONG_SIZE)
    stored.status = "ready"
    stored.updated_at = datetime.now(UTC)
    db.commit()
    db.refresh(stored)
    return file_out(stored, found)


# ─── Changing ────────────────────────────────────────────────────────────────


@router.patch("/files/{file_id}", responses=errors(400, 401, 403, 404))
def update_file(file_id: uuid.UUID, body: FileChanges, auth: CurrentAuth, db: DB) -> FileOut:
    """Rename a file, or move it (`folder_id`; null for the top level)."""
    stored, found = _file(db, file_id, auth.account.id)
    require(found.may_add and stored.module_id is not None, CANT_ADD)
    changed = False
    if body.name is not None and body.name != stored.name:
        stored.name, changed = body.name, True
    if "folder_id" in body.model_fields_set and body.folder_id != stored.folder_id:
        _folder_in(db, found, stored.module_id, body.folder_id)  # type: ignore[arg-type]
        stored.folder_id, changed = body.folder_id, True
    if changed:
        stored.updated_at = datetime.now(UTC)
        db.commit()
        db.refresh(stored)
    return file_out(stored, found)


@router.put("/files/{file_id}/move", responses=errors(400, 401, 403, 404))
def move_file(file_id: uuid.UUID, body: MoveIn, auth: CurrentAuth, db: DB) -> FileOut:
    """Move a file into a folder (`to`), or to the top level (no `to`)."""
    return update_file(file_id, FileChanges(folder_id=body.to), auth, db)


@router.delete(
    "/files/{file_id}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(401, 403, 404)
)
def delete_file(file_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Delete a file (its uploader, or moderate). It leaves storage within a
    minute; S3 keeps a copy for 30 days."""
    stored, found = _file(db, file_id, auth.account.id)
    require(found.file_allowed(stored.uploaded_by).delete, CANT_DELETE)
    db.delete(stored)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─── Opening ─────────────────────────────────────────────────────────────────


def _link(stored: StoredFile, storage: Storage | None, request: Request) -> str:
    if stored.status != "ready":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return _storage(storage).download_url(stored.key, stored.name, stored.type, _origin(request))


@router.get("/files/{file_id}/link", responses=errors(401, 404, 503))
def file_link(
    file_id: uuid.UUID, request: Request, auth: CurrentAuth, db: DB, storage: MaybeStorage
) -> LinkOut:
    """A download link that works for 10 minutes (members, and anyone who
    can see the event it's the cover of)."""
    stored = _viewable_file(db, file_id, auth.account.id)
    return LinkOut(
        url=_link(stored, storage, request),
        expires_at=datetime.now(UTC) + timedelta(seconds=DOWNLOAD_SECONDS),
    )


@router.get(
    "/files/{file_id}/open",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses=errors(401, 404, 503),
)
def open_file(
    file_id: uuid.UUID, request: Request, auth: CurrentAuth, db: DB, storage: MaybeStorage
) -> RedirectResponse:
    """Sends the browser on to a fresh download link, so pages can show
    pictures and link to files without holding links that run out."""
    stored = _viewable_file(db, file_id, auth.account.id)
    response = RedirectResponse(_link(stored, storage, request), status.HTTP_302_FOUND)
    # The browser may reuse this for 5 minutes; the link it points at lasts 10.
    response.headers["Cache-Control"] = "private, max-age=300"
    return response
