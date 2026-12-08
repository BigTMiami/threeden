"""The bell's lines: notifications grouped by the three-day rule.

The prototype's rule (groupNotifications in web/js/editor/notification-bell.js):
rows with the same group key, from different people, within three days of
the newest one, show as one line: "Maya and 3 others are going to “Potluck”".
A line is unread if any of its rows is, and opening it marks them all read.
"""

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.notifications.models import Notification
from app.notifications.text import ANSWER_WORDS, quoted, several

WINDOW = timedelta(days=3)
PAGE = 30
# Rows read to make one page of lines (a page of grouped RSVPs can use many).
ROWS_PER_PAGE = 300


@dataclass
class Line:
    rows: list[Notification]  # newest first
    actors: list[Account] = field(default_factory=list)  # newest first, no repeats

    @property
    def first(self) -> Notification:
        return self.rows[0]

    @property
    def unread(self) -> bool:
        return any(r.read_at is None for r in self.rows)

    @property
    def text(self) -> str:
        first = self.first
        if first.kind == "rsvp" and len(self.actors) > 1:
            answer = first.data.get("answer", "going")
            title = first.data.get("event_title", "")
            names = several([a.name for a in self.actors])
            return f"{names} {ANSWER_WORDS[answer][1]} {quoted(title)}"
        return first.text


def group(rows: list[Notification]) -> list[Line]:
    """Rows (newest first) into lines (newest first)."""
    lines: list[Line] = []
    for row in rows:
        line = None
        if row.group_key and row.actor_id:
            line = next(
                (
                    li
                    for li in lines
                    if li.first.group_key == row.group_key
                    and li.first.created_at - row.created_at < WINDOW
                ),
                None,
            )
        if line is None:
            line = Line(rows=[])
            lines.append(line)
        line.rows.append(row)
        if row.actor is not None and all(a.id != row.actor.id for a in line.actors):
            line.actors.append(row.actor)
    return lines


# Message pushes (Cycle 14) aren't in the bell: Messages has its own counts.
NOT_IN_BELL = ("message",)


def _rows(account_id: uuid.UUID, *, until: datetime | None, since: datetime | None):
    query = select(Notification).where(
        Notification.account_id == account_id, Notification.kind.not_in(NOT_IN_BELL)
    )
    if until is not None:
        query = query.where(Notification.created_at <= until)
    if since is not None:
        query = query.where(Notification.created_at >= since)
    return query.order_by(Notification.created_at.desc(), Notification.id.desc())


def page(
    db: Session, account_id: uuid.UUID, until: datetime | None = None
) -> tuple[list[Line], datetime | None]:
    """Up to PAGE lines, newest first, and where the next page starts (None
    if there are no more).

    The next page starts at the first line not shown. A grouped line's older
    rows can show again there, on their own: rarely, and better than
    skipping lines.
    """
    rows = list(db.scalars(_rows(account_id, until=until, since=None).limit(ROWS_PER_PAGE)))
    lines = group(rows)
    if len(lines) > PAGE:
        return lines[:PAGE], lines[PAGE].first.created_at
    if len(rows) == ROWS_PER_PAGE:
        oldest = rows[-1].created_at
        # Every row read was shown; carry on just before the oldest.
        return lines, oldest - timedelta(microseconds=1)
    return lines, None


def unread_count(db: Session, account_id: uuid.UUID) -> int:
    """The number of unread lines: for the bell's dot and the app's badge."""
    oldest_unread = db.scalar(
        select(func.min(Notification.created_at)).where(
            Notification.account_id == account_id,
            Notification.read_at.is_(None),
            Notification.kind.not_in(NOT_IN_BELL),
        )
    )
    if oldest_unread is None:
        return 0
    # Read rows newer than that can share a line with unread ones.
    rows = db.scalars(_rows(account_id, until=None, since=oldest_unread - WINDOW))
    return sum(1 for line in group(list(rows)) if line.unread)
