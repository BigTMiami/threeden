"""A group's page: reading it, saving its layout, and saving a Document's
words (Cycle 12).

    GET  /spaces/{id}/page                            any member
    PUT  /spaces/{id}/page                            editHomepage (the cover: customizeAppearance)
    PUT  /spaces/{id}/cover                           customizeAppearance: just the cover (Cycle 17)
    PUT  /spaces/{id}/page/modules/{module}/document  editHomepage

A page is made the first time it's asked for (`ensure_page`).
docs/dev_plan_3.md, Cycle 12's design note, has the details.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.sessions import CurrentAuth
from app.core.db import get_db
from app.files.models import StoredFile
from app.pages.clean import clean_html
from app.pages.models import HOME, Page, PageModule
from app.pages.schemas import (
    Cover,
    DocumentConflictOut,
    DocumentIn,
    DocumentOut,
    ModuleIn,
    PageAllowed,
    PageConflictOut,
    PageIn,
    PageOut,
    document_out,
    page_out,
)
from app.spaces.access import can, require, space_for, space_out
from app.spaces.models import Space
from app.spaces.schemas import SpaceOut, errors
from app.tasks.models import TaskList

router = APIRouter(prefix="/api/v1", tags=["pages"])

DB = Annotated[Session, Depends(get_db)]

MEMBERS_ONLY = "Only the group’s members can see its page."
CANT_EDIT = "Only some members can change this group’s page."
CANT_COVER = "Only some members can change this group’s cover."
NO_COVER_PHOTO = "That cover photo isn’t there. Upload it again."
EDITED = "Someone else changed this page while you were changing it."
DOC_EDITED = "Someone else changed this Document while you were writing."
NOT_FOUND = "This module isn’t on the page."
HOME_FIRST = "The Home tab stays first."
SAME_ID = "Two tabs or two modules have the same id."
CALENDAR = "The Calendar stays: it holds the group’s events."
NOT_A_LIST = "A Tasks module needs one of this group’s lists."
OTHER_TYPE = "That module id is already used by a different kind of module."


# ─── Making a page ──────────────────────────────────────────────────────────


def _starters(space: Space, lists: list[TaskList]) -> list[PageModule]:
    """What a page starts with: today's three modules, and a Tasks module for
    each list the group already has (web/js/api/sync.js, newGroupCopy)."""
    base = [
        ("upnext", f"{space.id}--upnext", "Up next", 12, 7),
        ("events", f"{space.id}--events", "Upcoming events", 8, 12),
        ("calendar", f"{space.id}--calendar", "Calendar", 4, 12),
    ]
    modules = [
        PageModule(id=id_, type=type_, title=title, span=span, rows=rows, position=i)
        for i, (type_, id_, title, span, rows) in enumerate(base)
    ]
    for task_list in lists:
        modules.append(_tasks_module(task_list, len(modules)))
    return modules


def _tasks_module(task_list: TaskList, position: int) -> PageModule:
    return PageModule(
        id=f"tasks-{task_list.id}",
        type="todo",
        title=task_list.name,
        span=6,
        rows=10,
        position=position,
        tab=HOME,
        list_id=task_list.id,
        created_by=task_list.created_by,
    )


def ensure_page(db: Session, space: Space) -> Page:
    """The group's page, made now if it's the first time anyone asks."""
    page = db.get(Page, space.id)
    if page is not None:
        return page
    lists = list(
        db.scalars(
            select(TaskList).where(TaskList.space_id == space.id).order_by(TaskList.created_at)
        )
    )
    page = Page(space_id=space.id, tabs=[{"id": HOME, "name": "Home"}], cover={"kind": "none"})
    page.modules = _starters(space, lists)
    try:
        with db.begin_nested():
            db.add(page)
    except IntegrityError:  # someone else's request made it just now
        page = db.get(Page, space.id)
        assert page is not None
    return page


def add_list_to_page(db: Session, space: Space, task_list: TaskList) -> None:
    """A list made on the phone goes at the end of the Home tab."""
    page = ensure_page(db, space)
    if any(m.list_id == task_list.id for m in page.modules):
        return
    last = max((m.position for m in page.modules if m.tab == HOME), default=-1)
    page.modules.append(_tasks_module(task_list, last + 1))
    page.version += 1


def list_removed(db: Session, space_id: uuid.UUID | None) -> None:
    """A list was deleted for everyone: its module goes (the database does
    that), and the page's version moves on, so open pages reload."""
    page = db.get(Page, space_id) if space_id else None
    if page is not None:
        page.version += 1


# ─── Reading ────────────────────────────────────────────────────────────────


def _allowed(space: Space, role: str | None) -> PageAllowed:
    return PageAllowed(
        edit=can(space, role, "editHomepage"), customize=can(space, role, "customizeAppearance")
    )


def _out(db: Session, space: Space, role: str | None, page: Page) -> PageOut:
    ids = [m.list_id for m in page.modules if m.list_id]
    names = (
        {
            row.id: row.name
            for row in db.execute(select(TaskList.id, TaskList.name).where(TaskList.id.in_(ids)))
        }
        if ids
        else {}
    )
    return page_out(page, _allowed(space, role), names)


def _member_space(db: Session, space_id: uuid.UUID, me: uuid.UUID) -> tuple[Space, str]:
    space, role = space_for(db, space_id, me)
    require(role is not None, MEMBERS_ONLY)
    return space, role  # type: ignore[return-value]


@router.get("/spaces/{space_id}/page", responses=errors(401, 403, 404))
def group_page(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> PageOut:
    """The group's page: its tabs, cover and modules (members only)."""
    space, role = _member_space(db, space_id, auth.account.id)
    page = ensure_page(db, space)
    db.commit()
    return _out(db, space, role, page)


# ─── Saving the layout ──────────────────────────────────────────────────────


def _bad(detail: str) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail=detail)


def _check(db: Session, space: Space, body: PageIn, current: dict[str, PageModule]) -> None:
    """Refuse a page the server can't keep."""
    tab_ids = [tab.id for tab in body.tabs]
    if tab_ids[0] != HOME:
        raise _bad(HOME_FIRST)
    module_ids = [m.id for m in body.modules]
    if len(set(tab_ids)) != len(tab_ids) or len(set(module_ids)) != len(module_ids):
        raise _bad(SAME_ID)
    if sum(m.type == "calendar" for m in body.modules) != 1:
        raise _bad(CALENDAR)
    for module in body.modules:
        known = current.get(module.id)
        if known is not None and known.type != module.type:
            raise _bad(OTHER_TYPE)
    list_ids = {m.list_id for m in body.modules if m.type == "todo"}
    if any(m.type == "todo" and m.list_id is None for m in body.modules):
        raise _bad(NOT_A_LIST)
    if list_ids:
        found = set(
            db.scalars(
                select(TaskList.id).where(TaskList.id.in_(list_ids), TaskList.space_id == space.id)
            )
        )
        if found != list_ids:
            raise _bad(NOT_A_LIST)


def _check_cover(db: Session, space: Space, cover: Cover) -> None:
    """A photo cover is a finished upload of this group's, from the cover's
    upload link (not a file from a Files module)."""
    if cover.kind != "photo":
        return
    stored = db.get(StoredFile, cover.file_id) if cover.file_id else None
    if (
        stored is None
        or stored.space_id != space.id
        or stored.module_id is not None
        or stored.status != "ready"
    ):
        raise _bad(NO_COVER_PHOTO)


def _live(page: Page) -> list[PageModule]:
    """The modules on the page now, tab by tab, each tab's in order."""
    order = {tab["id"]: i for i, tab in enumerate(page.tabs)}
    live = [m for m in page.modules if m.deleted_at is None]
    return sorted(live, key=lambda m: (order.get(m.tab, 0), m.position))


def _layout(page_tabs: list[dict], modules: list[PageModule]) -> list:
    """What `editHomepage` covers, to tell whether it changed."""
    tabs = [(t["id"], t["name"]) for t in page_tabs]
    return [tabs, [(m.id, m.tab, m.type, m.title, m.span, m.rows, m.list_id) for m in modules]]


def _wanted(body: PageIn) -> list:
    tab_ids = {tab.id for tab in body.tabs}
    return [
        [(t.id, t.name) for t in body.tabs],
        [
            (
                m.id,
                m.tab if m.tab in tab_ids else HOME,
                m.type.value,
                m.title,
                _clamp(m.span, 3, 12),
                _clamp(m.rows, 5, 40),
                m.list_id if m.type == "todo" else None,
            )
            for m in _ordered(body)
        ],
    ]


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


def _ordered(body: PageIn) -> list[ModuleIn]:
    """The modules tab by tab, each tab's in the order sent."""
    order = {tab.id: i for i, tab in enumerate(body.tabs)}
    return sorted(body.modules, key=lambda m: order.get(m.tab, 0))


@router.put(
    "/spaces/{space_id}/page",
    responses={**errors(400, 401, 403, 404), 409: {"model": PageConflictOut}},
)
def save_page(space_id: uuid.UUID, body: PageIn, auth: CurrentAuth, db: DB) -> PageOut:
    """Save the whole page. If someone else saved since `version`, nothing
    changes: 409, with the page as it is now."""
    me = auth.account.id
    space, role = _member_space(db, space_id, me)
    ensure_page(db, space)
    page = db.scalar(select(Page).where(Page.space_id == space.id).with_for_update())
    assert page is not None
    if body.version != page.version:
        conflict = PageConflictOut(detail=EDITED, page=_out(db, space, role, page))
        return JSONResponse(conflict.model_dump(mode="json"), status.HTTP_409_CONFLICT)  # type: ignore[return-value]
    current = {m.id: m for m in page.modules}
    live = _live(page)
    layout_changed = _layout(page.tabs, live) != _wanted(body)
    cover = body.cover.model_dump(mode="json")
    before = {"kind": "none", "preset": "", "file_id": None, "height": "short", **page.cover}
    cover_changed = cover != before
    if not (layout_changed or cover_changed):
        return _out(db, space, role, page)
    allowed = _allowed(space, role)
    require(not layout_changed or allowed.edit, CANT_EDIT)
    require(not cover_changed or allowed.customize, CANT_COVER)
    _check(db, space, body, current)
    if cover_changed:
        _check_cover(db, space, body.cover)

    now = datetime.now(UTC)
    tab_ids = {tab.id for tab in body.tabs}
    positions: dict[str, int] = {}
    sent: set[str] = set()
    for module in _ordered(body):
        tab = module.tab if module.tab in tab_ids else HOME
        position = positions[tab] = positions.get(tab, -1) + 1
        row = current.get(module.id)
        if row is None:
            row = PageModule(id=module.id, type=module.type.value, created_by=me)
            page.modules.append(row)
        row.tab, row.position, row.title = tab, position, module.title
        row.span, row.rows = _clamp(module.span, 3, 12), _clamp(module.rows, 5, 40)
        row.list_id = module.list_id if module.type == "todo" else None
        row.deleted_at = None
        sent.add(module.id)
        if row.list_id and module.title.strip():
            _rename_list(db, row.list_id, module.title.strip())
    for row in live:
        if row.id not in sent:
            row.deleted_at = now
    page.tabs = [tab.model_dump() for tab in body.tabs]
    _set_cover(db, page, before, cover)
    page.version += 1
    page.updated_by = me
    db.commit()
    db.refresh(page)
    return _out(db, space, role, page)


def _set_cover(db: Session, page: Page, before: dict, cover: dict) -> None:
    page.cover = cover
    if before.get("file_id") and before["file_id"] != cover.get("file_id"):
        # A replaced photo goes (its stored copy follows: app/files/tidy.py).
        db.execute(delete(StoredFile).where(StoredFile.id == uuid.UUID(before["file_id"])))


@router.put("/spaces/{space_id}/cover", responses=errors(400, 401, 403, 404))
def save_cover(space_id: uuid.UUID, body: Cover, auth: CurrentAuth, db: DB) -> SpaceOut:
    """Change just the group's cover, without sending the whole page: for
    the phone, and for a cover chosen while making a group (Cycle 17).
    Returns the group, with its new cover."""
    me = auth.account.id
    space, role = _member_space(db, space_id, me)
    require(can(space, role, "customizeAppearance"), CANT_COVER)
    ensure_page(db, space)
    page = db.scalar(select(Page).where(Page.space_id == space.id).with_for_update())
    assert page is not None
    cover = body.model_dump(mode="json")
    before = {"kind": "none", "preset": "", "file_id": None, "height": "short", **page.cover}
    if cover != before:
        _check_cover(db, space, body)
        _set_cover(db, page, before, cover)
        page.version += 1
        page.updated_by = me
        db.commit()
    return space_out(db, space, role, me)


def _rename_list(db: Session, list_id: uuid.UUID, name: str) -> None:
    """Renaming a Tasks module renames its list (both need editHomepage)."""
    task_list = db.get(TaskList, list_id)
    if task_list is not None and task_list.name != name:
        task_list.name = name[:100]
        task_list.version += 1


# ─── A Document's words ─────────────────────────────────────────────────────


@router.put(
    "/spaces/{space_id}/page/modules/{module_id}/document",
    responses={**errors(400, 401, 403, 404), 409: {"model": DocumentConflictOut}},
)
def save_document(
    space_id: uuid.UUID, module_id: str, body: DocumentIn, auth: CurrentAuth, db: DB
) -> DocumentOut:
    """Save a Document's title and words (cleaned first). If someone else
    saved since `version`: 409, with theirs."""
    me = auth.account.id
    space, role = _member_space(db, space_id, me)
    require(can(space, role, "editHomepage"), CANT_EDIT)
    module = db.scalar(
        select(PageModule)
        .where(PageModule.space_id == space.id, PageModule.id == module_id)
        .with_for_update()
    )
    if module is None or module.deleted_at is not None or module.type != "note":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    if body.version != module.doc_version:
        conflict = DocumentConflictOut(detail=DOC_EDITED, document=document_out(module))
        return JSONResponse(conflict.model_dump(mode="json"), status.HTTP_409_CONFLICT)  # type: ignore[return-value]
    html = clean_html(body.html)
    if (body.title, html) != (module.doc_title, module.doc_html):
        module.doc_title, module.doc_html = body.title, html
        module.doc_version += 1
        module.doc_edited_by, module.doc_edited_at = me, datetime.now(UTC)
        db.commit()
        db.refresh(module)
    return document_out(module)
