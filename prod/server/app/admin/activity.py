"""Who used 3den on which day (docs/dev_plan_admin.md, "Usage").

`note` is called when someone signs in, and whenever their session's
last_used_at is touched (at most every 5 minutes: app/auth/sessions.py). It
adds the hour to that day's row for them and their kind of device. Days and
hours are in the admin time zone (ADMIN_TIME_ZONE), like the charts.

`summarize_old` (the worker, hourly) turns rows older than a year into
monthly counts with no names, and deletes them.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.admin.models import AccountActivity, ActivityMonthly
from app.core.settings import get_settings

KEEP_DAYS = 365


def zone() -> ZoneInfo:
    return ZoneInfo(get_settings().admin_time_zone)


def local(moment: datetime) -> datetime:
    return moment.astimezone(zone())


def today() -> date:
    return local(datetime.now(UTC)).date()


def device_kind(client: str) -> str:
    """Sessions' client ("web", "ios", "android") as the charts split them."""
    return "web" if client == "web" else "ios"


def note(db: Session, account_id: uuid.UUID, client: str, at: datetime | None = None) -> None:
    """Mark this hour as used (not committed). Admin sign-ins don't count."""
    if client == "admin":
        return
    moment = local(at or datetime.now(UTC))
    bit = 1 << moment.hour
    statement = insert(AccountActivity).values(
        account_id=account_id, day=moment.date(), client=device_kind(client), hours=bit
    )
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["account_id", "day", "client"],
            set_={"hours": AccountActivity.hours.op("|")(bit)},
        )
    )


def summarize_old(db: Session) -> int:
    """Rows older than a year become monthly counts (no names). Returns how
    many rows went."""
    cutoff = today() - timedelta(days=KEEP_DAYS)
    # Whole months only, so a month isn't counted twice.
    cutoff = cutoff.replace(day=1)
    month = func.date_trunc("month", AccountActivity.day).cast(AccountActivity.day.type)
    rows = db.execute(
        select(month, AccountActivity.client, func.count(func.distinct(AccountActivity.account_id)))
        .where(AccountActivity.day < cutoff)
        .group_by(month, AccountActivity.client)
    ).all()
    for first, client, people in rows:
        statement = insert(ActivityMonthly).values(month=first, client=client, people=people)
        db.execute(
            statement.on_conflict_do_update(
                index_elements=["month", "client"],
                set_={"people": ActivityMonthly.people + people},
            )
        )
    gone = db.execute(delete(AccountActivity).where(AccountActivity.day < cutoff)).rowcount
    db.commit()
    return gone
