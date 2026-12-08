"""What the page endpoints take and give back (Cycle 12)."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.pages.clean import plain_text
from app.pages.models import Page, PageModule
from app.spaces.schemas import Person

TAB_ID = r"^[A-Za-z0-9_-]{1,40}$"
MODULE_ID = r"^[A-Za-z0-9_.:-]{1,80}$"
PRESET = r"^[a-z0-9-]{1,40}$"


class ModuleType(StrEnum):
    upnext = "upnext"
    events = "events"
    calendar = "calendar"
    todo = "todo"
    note = "note"
    announcements = "announcements"  # the Board (Cycle 13)
    forum = "forum"
    vault = "vault"  # Files (Cycle 15)
    chat = "chat"  # a group's chat (Cycle 14)


class CoverKind(StrEnum):
    none = "none"
    preset = "preset"
    photo = "photo"  # an uploaded picture (Cycle 15)


class CoverHeight(StrEnum):
    short = "short"
    tall = "tall"


class Tab(BaseModel):
    id: str = Field(pattern=TAB_ID)
    name: str = Field(min_length=1, max_length=40)


class Cover(BaseModel):
    """The banner at the top of the page: none, one of the website's preset
    pictures (web/js/groups/appearance.js, COVER_PRESETS), or an uploaded
    photo (POST /spaces/{id}/cover/uploads; shown from /files/{id}/open)."""

    kind: CoverKind = CoverKind.none
    preset: str = Field(default="", pattern=r"^([a-z0-9-]{1,40})?$")
    file_id: uuid.UUID | None = Field(default=None, description="The photo, when kind is photo")
    height: CoverHeight = CoverHeight.short


class ModuleIn(BaseModel):
    id: str = Field(pattern=MODULE_ID)
    type: ModuleType
    title: str = Field(default="", max_length=100)
    span: int = Field(default=6, description="Width in columns, 3–12")
    rows: int = Field(default=10, description="Height in grid rows, 5–40")
    tab: str = Field(default="home", pattern=TAB_ID)
    list_id: uuid.UUID | None = Field(default=None, description="A Tasks module's list")


class PageIn(BaseModel):
    """The whole page: its tabs, cover and modules, in order. `version` is
    the one you started from."""

    version: int
    tabs: list[Tab] = Field(min_length=1, max_length=12)
    cover: Cover = Field(default_factory=Cover)
    modules: list[ModuleIn] = Field(max_length=60)


class DocumentIn(BaseModel):
    """A Document's words. `version` is the document's own, as you got it."""

    version: int
    title: str = Field(default="", max_length=200)
    html: str = Field(max_length=200_000)


class DocumentOut(BaseModel):
    title: str
    html: str
    preview: str = Field(description="Its first words as plain text, for summaries")
    version: int
    edited_by: Person | None
    edited_at: datetime | None


class ModuleOut(BaseModel):
    id: str
    type: ModuleType
    title: str
    span: int
    rows: int
    tab: str
    list_id: uuid.UUID | None
    document: DocumentOut | None = Field(description="A Document's words; empty for other types")


class PageAllowed(BaseModel):
    edit: bool = Field(description="Change tabs, modules and Documents (editHomepage)")
    customize: bool = Field(description="Change the cover (customizeAppearance)")


class PageOut(BaseModel):
    space_id: uuid.UUID
    tabs: list[Tab]
    cover: Cover
    modules: list[ModuleOut] = Field(description="Every tab's modules, each tab's in order")
    version: int
    updated_by: Person | None
    updated_at: datetime
    allowed: PageAllowed


class PageConflictOut(BaseModel):
    detail: str
    page: PageOut


class DocumentConflictOut(BaseModel):
    detail: str
    document: DocumentOut


def document_out(module: PageModule) -> DocumentOut:
    return DocumentOut(
        title=module.doc_title,
        html=module.doc_html,
        preview=plain_text(module.doc_html),
        version=module.doc_version,
        edited_by=Person.model_validate(module.doc_editor) if module.doc_editor else None,
        edited_at=module.doc_edited_at,
    )


def page_out(page: Page, allowed: PageAllowed, list_names: dict[uuid.UUID, str]) -> PageOut:
    """The page as apps see it. A Tasks module's title is its list's name."""
    tabs = [Tab(**tab) for tab in page.tabs]
    order = {tab.id: index for index, tab in enumerate(tabs)}
    live = [m for m in page.modules if m.deleted_at is None]
    live.sort(key=lambda m: (order.get(m.tab, 0), m.position))
    return PageOut(
        space_id=page.space_id,
        tabs=tabs,
        cover=Cover(**page.cover),
        modules=[
            ModuleOut(
                id=m.id,
                type=ModuleType(m.type),
                title=list_names.get(m.list_id, m.title) if m.list_id else m.title,
                span=m.span,
                rows=m.rows,
                tab=m.tab if m.tab in order else "home",
                list_id=m.list_id,
                document=document_out(m) if m.type == "note" else None,
            )
            for m in live
        ],
        version=page.version,
        updated_by=Person.model_validate(page.updater) if page.updater else None,
        updated_at=page.updated_at,
        allowed=allowed,
    )
