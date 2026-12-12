"""Warning emails and the weekly summary, sent by the worker to every site
admin (docs/dev_plan_admin.md, "More things worth having", 1 and 2).

- `check` (every 15 minutes): refreshes what's read from AWS and Caddy, then
  emails any warning (app/admin/infra.py, `warnings`) that wasn't emailed
  in the last day. A warning that stays is emailed again once a day.
- `weekly` (each pass): on Mondays from 8:00 in the admin time zone, the
  week's summary, once.

Nothing goes out where email isn't set up (no SMTP_HOST).
"""

import logging
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.admin import infra
from app.admin.activity import today, zone
from app.admin.models import AccountActivity, AdminAlert
from app.admin.stats import last_days
from app.chat.models import Conversation, Message
from app.core.settings import get_settings
from app.notifications import mail
from app.spaces.models import Space

log = logging.getLogger("worker")

AGAIN_AFTER = timedelta(days=1)
WEEKLY_HOUR = 8


def admins(db: Session) -> list[Account]:
    return list(
        db.scalars(
            select(Account).where(Account.is_site_admin.is_(True), Account.suspended_at.is_(None))
        )
    )


def _sent_at(db: Session, kind: str) -> datetime | None:
    row = db.get(AdminAlert, kind)
    return row.last_sent_at if row else None


def _mark_sent(db: Session, kind: str, at: datetime) -> None:
    statement = insert(AdminAlert).values(kind=kind, last_sent_at=at)
    db.execute(statement.on_conflict_do_update(index_elements=["kind"], set_={"last_sent_at": at}))


def _send_all(db: Session, subject: str, lines: list[str]) -> int:
    settings = get_settings()
    button = (settings.admin_url.rstrip("/") + "/", "Open the admin site")
    footer = "You get this because you’re a site admin on 3den."
    sent = 0
    for admin in admins(db):
        message = mail.compose(admin.name, admin.email, subject, lines, button, footer)
        if mail.deliver(message):
            sent += 1
    return sent


def check(db: Session) -> int:
    """Refresh, then email new warnings. Returns how many emails went."""
    infra.refresh_all(db)
    now = datetime.now(UTC)
    due = [
        w
        for w in infra.warnings(db)
        if (last := _sent_at(db, w.kind)) is None or now - last >= AGAIN_AFTER
    ]
    if not due or not get_settings().smtp_host:
        return 0
    env = get_settings().app_env
    subject = f"3den {env}: {due[0].text}" if len(due) == 1 else f"3den {env}: {len(due)} warnings"
    sent = _send_all(db, subject, [w.text for w in due])
    for w in due:
        _mark_sent(db, w.kind, now)
    db.commit()
    return sent


def _this_monday_8am() -> datetime:
    day = today()
    monday = day - timedelta(days=day.weekday())
    return datetime.combine(monday, time(WEEKLY_HOUR), tzinfo=zone()).astimezone(UTC)


def summary_lines(db: Session) -> list[str]:
    """The weekly email: the last 7 days, compared with the 7 before."""
    day = today()
    week_start = day - timedelta(days=7)
    before_start = day - timedelta(days=14)

    def active(start, end) -> int:
        return int(
            db.scalar(
                select(func.count(func.distinct(AccountActivity.account_id))).where(
                    AccountActivity.day >= start, AccountActivity.day < end
                )
            )
            or 0
        )

    now = datetime.now(UTC)
    this_week = active(week_start, day)
    last_week = active(before_start, week_start)
    new = int(
        db.scalar(select(func.count()).where(Account.created_at >= now - timedelta(days=7))) or 0
    )
    people = list(db.scalars(select(Account).where(Account.suspended_at.is_(None))))
    days = last_days(db)
    lapsed = sum(1 for a in people if (d := days.get(a.id)) is not None and (day - d).days >= 7)
    busiest = db.execute(
        select(Space.name, func.count())
        .join(Conversation, Conversation.space_id == Space.id)
        .join(Message, Message.conversation_id == Conversation.id)
        .where(Message.created_at >= now - timedelta(days=7))
        .group_by(Space.name)
        .order_by(func.count().desc())
        .limit(3)
    ).all()
    lines = [
        f"Active people: {this_week} this week ({last_week} the week before).",
        f"New people: {new}.",
        f"Not seen for a week or more: {lapsed} of {len(people)}.",
    ]
    if busiest:
        groups = ", ".join(f"{name} ({n} messages)" for name, n in busiest)
        lines.append(f"Busiest groups in Chat: {groups}.")
    cost, _ = infra.cached(db, "cost")
    if cost and "error" not in cost:
        lines.append(
            f"AWS this month so far: ${cost['month_to_date']:.2f} "
            f"(budget ${get_settings().budget_usd:.0f})."
        )
    warnings = infra.warnings(db)
    if warnings:
        lines.append("Warnings now: " + " ".join(w.text for w in warnings))
    return lines


def weekly(db: Session) -> int:
    """The Monday summary, once a week. Returns how many emails went."""
    start = _this_monday_8am()
    now = datetime.now(UTC)
    last = _sent_at(db, "weekly")
    if now < start or (last is not None and last >= start) or not get_settings().smtp_host:
        return 0
    env = get_settings().app_env
    sent = _send_all(db, f"3den {env}: the week", summary_lines(db))
    _mark_sent(db, "weekly", now)
    db.commit()
    return sent
