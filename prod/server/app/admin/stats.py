"""The admin site's Usage and Features pages (docs/dev_plan_admin.md).

Every chart has four ranges:

    day     today, hour by hour (24 bars)
    week    the last 7 days, day by day
    month   the last 30 days, day by day
    all     every week since the first account

Days and hours are in the admin time zone (ADMIN_TIME_ZONE).

Usage comes from account_activity (which days, and which hours, each person
used 3den). Features come from the dates already saved on each message,
event, task and file, so they go back to the start; deleted things aren't
counted.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.admin.access import CurrentAdmin
from app.admin.activity import local, today, zone
from app.admin.models import AccountActivity, ActivityMonthly
from app.admin.people import last_active_by_account
from app.auth.models import AuthSession
from app.board.models import BoardComment, BoardPost
from app.chat.models import Conversation, Message
from app.core.db import get_db
from app.events.models import Event, EventRsvp
from app.files.models import Folder, StoredFile
from app.forum.models import ForumReply, ForumThread
from app.notifications.models import Job
from app.spaces.models import Invite, JoinRequest, Membership, Space
from app.tasks.models import Task, TaskList

router = APIRouter(prefix="/api/admin", tags=["admin"], include_in_schema=False)

DB = Annotated[Session, Depends(get_db)]
Range = Literal["day", "week", "month", "all"]

ONLINE = timedelta(minutes=15)
LAPSED_WEEK = 7
LAPSED_MONTH = 30


# ─── Buckets ────────────────────────────────────────────────────────────────


@dataclass
class Buckets:
    """The bars of a chart: each one's start (local time), and its size."""

    unit: Literal["hour", "day", "week"]
    starts: list[datetime]  # naive, local

    @property
    def step(self) -> timedelta:
        return {"hour": timedelta(hours=1), "day": timedelta(days=1), "week": timedelta(weeks=1)}[
            self.unit
        ]

    @property
    def first(self) -> datetime:
        return self.starts[0]

    @property
    def first_utc(self) -> datetime:
        return self.first.replace(tzinfo=zone()).astimezone(UTC)

    @property
    def length(self) -> timedelta:
        return self.step * len(self.starts)

    def index(self, moment: datetime) -> int | None:
        """Which bar a local (naive) time falls in."""
        if moment < self.first:
            return None
        at = int((moment - self.first) / self.step)
        return at if at < len(self.starts) else None

    def labels(self) -> list[str]:
        if self.unit == "hour":
            return [s.strftime("%-I%p").lower() for s in self.starts]
        return [s.strftime("%b %-d") for s in self.starts]


def buckets_for(db: Session, span: Range) -> Buckets:
    day = today()
    midnight = datetime.combine(day, time())
    if span == "day":
        return Buckets("hour", [midnight + timedelta(hours=h) for h in range(24)])
    if span in ("week", "month"):
        days = 7 if span == "week" else 30
        return Buckets("day", [midnight - timedelta(days=d) for d in range(days - 1, -1, -1)])
    first = db.scalar(select(func.min(Account.created_at)))
    start_day = local(first).date() if first else day
    monday = start_day - timedelta(days=start_day.weekday())
    this_monday = day - timedelta(days=day.weekday())
    weeks = (this_monday - monday).days // 7 + 1
    return Buckets(
        "week", [datetime.combine(monday + timedelta(weeks=w), time()) for w in range(weeks)]
    )


def series(db: Session, column: Any, buckets: Buckets, *where: ColumnElement[bool]) -> list[int]:
    """How many rows fall in each bar, by `column` (a timestamp)."""
    tz = zone().key
    local_time = func.timezone(tz, column)
    bar = func.date_trunc(buckets.unit, local_time)
    rows = db.execute(
        select(bar, func.count()).where(column >= buckets.first_utc, *where).group_by(bar)
    ).all()
    counts = [0] * len(buckets.starts)
    for start, n in rows:
        at = buckets.index(start)
        if at is not None:
            counts[at] += n
    return counts


def count(db: Session, column: Any, start: datetime | None, end: datetime | None, *where) -> int:
    query = select(func.count()).where(*where)
    if start is not None:
        query = query.where(column >= start)
    if end is not None:
        query = query.where(column < end)
    return int(db.scalar(query) or 0)


# ─── Usage ──────────────────────────────────────────────────────────────────


class PersonBrief(BaseModel):
    id: uuid.UUID
    name: str
    username: str


class OnlinePerson(PersonBrief):
    client: str
    last_used_at: datetime


class NewPerson(PersonBrief):
    created_at: datetime
    # The first group they joined (usually the invite they came in with).
    came_in_through: str | None


class LapsedPerson(PersonBrief):
    last_active: date
    # Made, but never signed in (an account an admin made, say).
    never_used: bool


class Cohort(BaseModel):
    week_start: date
    joined: int
    # Of them, how many used 3den in the 1st, 2nd and 4th week after.
    week1: int
    week2: int
    week4: int


class VersionCount(BaseModel):
    version: str
    people: int


class Usage(BaseModel):
    range: Range
    labels: list[str]
    online: list[OnlinePerson]
    active_today: int
    active_week: int
    active_month: int
    active_week_web: int
    active_week_ios: int
    people: int
    suspended: int
    # Each bar: people active (any device), on the website, on the iPhone, and new accounts.
    active: list[int]
    web: list[int]
    ios: list[int]
    new: list[int]
    new_people: list[NewPerson]
    lapsed_week: list[LapsedPerson]
    lapsed_month: list[LapsedPerson]
    # For each of the last 12 weeks: people whose last day on 3den was that week.
    lapsed_weeks: list[int]
    lapsed_week_labels: list[str]
    cohorts: list[Cohort]
    # When people use 3den, over the last 30 days: [weekday 0 (Monday)–6][hour 0–23].
    when: list[list[int]]
    app_versions: list[VersionCount]
    # Activity older than a year, summed by month with no names.
    older_months: list[dict[str, Any]]


def _activity(db: Session, since: date | None) -> list[tuple[uuid.UUID, date, str, int]]:
    query = select(
        AccountActivity.account_id,
        AccountActivity.day,
        AccountActivity.client,
        AccountActivity.hours,
    )
    if since is not None:
        query = query.where(AccountActivity.day >= since)
    return [tuple(r) for r in db.execute(query).all()]  # type: ignore[misc]


def last_days(db: Session) -> dict[uuid.UUID, date]:
    """Each account's last day on 3den: activity, else a sign-in."""
    days: dict[uuid.UUID, date] = dict(
        db.execute(  # type: ignore[arg-type]
            select(AccountActivity.account_id, func.max(AccountActivity.day)).group_by(
                AccountActivity.account_id
            )
        ).all()
    )
    for account_id, at in last_active_by_account(db).items():
        day = local(at).date()
        if account_id not in days or day > days[account_id]:
            days[account_id] = day
    return days


def _lapsed(
    accounts: list[Account], days: dict[uuid.UUID, date], low: int, high: int | None
) -> list[LapsedPerson]:
    now = today()
    found = []
    for a in accounts:
        last = days.get(a.id)
        day = last or local(a.created_at).date()
        quiet = (now - day).days
        if quiet >= low and (high is None or quiet < high):
            found.append(
                LapsedPerson(
                    id=a.id, name=a.name, username=a.username, last_active=day, never_used=not last
                )
            )
    return sorted(found, key=lambda p: p.last_active, reverse=True)


def usage(db: Session, span: Range) -> Usage:
    buckets = buckets_for(db, span)
    now = datetime.now(UTC)
    day = today()
    accounts = list(db.scalars(select(Account).where(Account.suspended_at.is_(None))))
    suspended = int(db.scalar(select(func.count()).where(Account.suspended_at.isnot(None))) or 0)
    by_id = {a.id: a for a in accounts}

    online_rows = db.execute(
        select(AuthSession.account_id, AuthSession.client, AuthSession.last_used_at)
        .where(
            AuthSession.client != "admin",
            AuthSession.revoked_at.is_(None),
            AuthSession.last_used_at >= now - ONLINE,
        )
        .order_by(AuthSession.last_used_at.desc())
    ).all()
    online: dict[uuid.UUID, OnlinePerson] = {}
    for account_id, client, at in online_rows:
        a = by_id.get(account_id)
        if a and account_id not in online:
            online[account_id] = OnlinePerson(
                id=a.id, name=a.name, username=a.username, client=client, last_used_at=at
            )

    since = None if span == "all" else min(buckets.first.date(), day - timedelta(days=60))
    rows = _activity(db, since)

    def people(first: date, client: str | None = None) -> int:
        return len({a for a, d, c, _ in rows if d >= first and (client is None or c == client)})

    week_start = day - timedelta(days=6)
    active: list[set] = [set() for _ in buckets.starts]
    web: list[set] = [set() for _ in buckets.starts]
    ios: list[set] = [set() for _ in buckets.starts]
    for account_id, d, client, hours in rows:
        if buckets.unit == "hour":
            if d != day:
                continue
            spots = [h for h in range(24) if hours & (1 << h)]
        else:
            at = buckets.index(datetime.combine(d, time()))
            spots = [at] if at is not None else []
        for at in spots:
            active[at].add(account_id)
            (web if client == "web" else ios)[at].add(account_id)

    new_series = series(db, Account.created_at, buckets)
    newcomers = db.scalars(
        select(Account)
        .where(Account.created_at >= buckets.first_utc)
        .order_by(Account.created_at.desc())
        .limit(200)
    ).all()
    first_group: dict[uuid.UUID, str] = {}
    for account_id, name, _joined in db.execute(
        select(Membership.account_id, Space.name, Membership.joined_at)
        .join(Space, Space.id == Membership.space_id)
        .where(Membership.account_id.in_([a.id for a in newcomers]), Space.kind == "group")
        .order_by(Membership.joined_at)
    ).all():
        first_group.setdefault(account_id, name)

    days = last_days(db)
    lapsed_weeks, lapsed_labels = [], []
    this_monday = day - timedelta(days=day.weekday())
    for w in range(11, -1, -1):
        start = this_monday - timedelta(weeks=w)
        end = start + timedelta(days=7)
        # Gone quiet that week: last seen in it, and not since. (This week
        # isn't over, so it only counts once it is.)
        lapsed_weeks.append(
            0 if w == 0 else sum(1 for a in accounts if (d := days.get(a.id)) and start <= d < end)
        )
        lapsed_labels.append(start.strftime("%b %-d"))

    cohorts = []
    all_rows = rows if since is None else _activity(db, this_monday - timedelta(weeks=14))
    seen: dict[uuid.UUID, set[date]] = defaultdict(set)
    for account_id, d, _client, _hours in all_rows:
        seen[account_id].add(d)
    for w in range(8, 0, -1):
        start = this_monday - timedelta(weeks=w)
        joined = [a for a in accounts if start <= local(a.created_at).date() < start + timedelta(7)]

        def back(after: int, group: list[Account] = joined, start: date = start) -> int:
            first = start + timedelta(weeks=after)
            if first > day:
                return 0
            return sum(
                1 for a in group if any(first <= d < first + timedelta(7) for d in seen[a.id])
            )

        cohorts.append(
            Cohort(
                week_start=start, joined=len(joined), week1=back(1), week2=back(2), week4=back(4)
            )
        )

    when = [[0] * 24 for _ in range(7)]
    for _account_id, d, _client, hours in rows:
        if d >= day - timedelta(days=29):
            for h in range(24):
                if hours & (1 << h):
                    when[d.weekday()][h] += 1

    versions = db.execute(
        select(AuthSession.app_version, func.count(func.distinct(AuthSession.account_id)))
        .where(
            AuthSession.client == "ios",
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > now,
        )
        .group_by(AuthSession.app_version)
        .order_by(AuthSession.app_version.desc())
    ).all()
    older = [
        {"month": m.isoformat(), "client": c, "people": p}
        for m, c, p in db.execute(
            select(ActivityMonthly.month, ActivityMonthly.client, ActivityMonthly.people).order_by(
                ActivityMonthly.month
            )
        ).all()
    ]

    return Usage(
        range=span,
        labels=buckets.labels(),
        online=list(online.values()),
        active_today=people(day),
        active_week=people(week_start),
        active_month=people(day - timedelta(days=29)),
        active_week_web=people(week_start, "web"),
        active_week_ios=people(week_start, "ios"),
        people=len(accounts),
        suspended=suspended,
        active=[len(s) for s in active],
        web=[len(s) for s in web],
        ios=[len(s) for s in ios],
        new=new_series,
        new_people=[
            NewPerson(
                id=a.id,
                name=a.name,
                username=a.username,
                created_at=a.created_at,
                came_in_through=first_group.get(a.id),
            )
            for a in newcomers
        ],
        lapsed_week=_lapsed(accounts, days, LAPSED_WEEK, LAPSED_MONTH),
        lapsed_month=_lapsed(accounts, days, LAPSED_MONTH, None),
        lapsed_weeks=lapsed_weeks,
        lapsed_week_labels=lapsed_labels,
        cohorts=cohorts,
        when=when,
        app_versions=[VersionCount(version=v or "older", people=n) for v, n in versions],
        older_months=older,
    )


@router.get("/usage")
def admin_usage(admin: CurrentAdmin, db: DB, range: Range = "week") -> Usage:  # noqa: A002
    return usage(db, range)


# ─── Features ───────────────────────────────────────────────────────────────


@dataclass
class Metric:
    key: str
    label: str
    area: str
    column: Any
    where: tuple = ()
    # How to find each row's group, for the per-group table (None: not per group).
    space: Any = None
    joins: tuple = ()


def metrics() -> list[Metric]:
    sent = Job.outcome == "sent"
    return [
        Metric(
            "messages_group",
            "Group chat messages",
            "Chat and Messages",
            Message.created_at,
            (Conversation.kind == "group",),
            Conversation.space_id,
            ((Conversation, Conversation.id == Message.conversation_id),),
        ),
        Metric(
            "messages_direct",
            "Direct and small-chat messages",
            "Chat and Messages",
            Message.created_at,
            (Conversation.kind != "group",),
            None,
            ((Conversation, Conversation.id == Message.conversation_id),),
        ),
        Metric(
            "conversations",
            "Conversations started",
            "Chat and Messages",
            Conversation.created_at,
            (Conversation.kind != "group",),
        ),
        Metric("events", "Events made", "Events", Event.created_at, (), Event.space_id),
        Metric(
            "rsvps",
            "RSVPs",
            "Events",
            EventRsvp.answered_at,
            (),
            Event.space_id,
            ((Event, Event.id == EventRsvp.event_id),),
        ),
        Metric(
            "tasks",
            "Tasks made",
            "Tasks",
            Task.created_at,
            (),
            TaskList.space_id,
            ((TaskList, TaskList.id == Task.list_id),),
        ),
        Metric(
            "tasks_done",
            "Tasks done",
            "Tasks",
            Task.done_at,
            (Task.done_at.isnot(None),),
            TaskList.space_id,
            ((TaskList, TaskList.id == Task.list_id),),
        ),
        Metric("task_lists", "Task lists", "Tasks", TaskList.created_at),
        Metric(
            "files",
            "Files uploaded",
            "Files",
            StoredFile.created_at,
            (StoredFile.status == "ready",),
            StoredFile.space_id,
        ),
        Metric("folders", "Folders", "Files", Folder.created_at),
        Metric(
            "board_posts",
            "Board posts",
            "Board and Forum",
            BoardPost.created_at,
            (),
            BoardPost.space_id,
        ),
        Metric("board_comments", "Board comments", "Board and Forum", BoardComment.created_at),
        Metric(
            "forum_threads",
            "Forum threads",
            "Board and Forum",
            ForumThread.created_at,
            (),
            ForumThread.space_id,
        ),
        Metric("forum_replies", "Forum replies", "Board and Forum", ForumReply.created_at),
        Metric("groups", "Groups made", "Groups", Space.created_at, (Space.kind == "group",)),
        Metric("invites", "Invite links made", "Groups", Invite.created_at),
        Metric("join_requests", "Join requests", "Groups", JoinRequest.created_at),
        Metric(
            "joined",
            "People joining groups",
            "Groups",
            Membership.joined_at,
            (),
            Membership.space_id,
        ),
        Metric("emails", "Emails sent", "Notifications", Job.done_at, (Job.kind == "email", sent)),
        Metric("pushes", "Pushes sent", "Notifications", Job.done_at, (Job.kind == "push", sent)),
    ]


def _query_count(db: Session, m: Metric, start: datetime | None, end: datetime | None) -> int:
    query = select(func.count()).select_from(m.column.class_)
    for model, on in m.joins:
        query = query.join(model, on)
    query = query.where(*m.where)
    if start is not None:
        query = query.where(m.column >= start)
    if end is not None:
        query = query.where(m.column < end)
    return int(db.scalar(query) or 0)


def _series(db: Session, m: Metric, buckets: Buckets) -> list[int]:
    tz = zone().key
    bar = func.date_trunc(buckets.unit, func.timezone(tz, m.column))
    query = select(bar, func.count()).select_from(m.column.class_)
    for model, on in m.joins:
        query = query.join(model, on)
    rows = db.execute(query.where(m.column >= buckets.first_utc, *m.where).group_by(bar)).all()
    counts = [0] * len(buckets.starts)
    for start, n in rows:
        at = buckets.index(start)
        if at is not None:
            counts[at] += n
    return counts


class FeatureOut(BaseModel):
    key: str
    label: str
    area: str
    total: int
    in_range: int
    # The same length of time just before, to see what's growing.
    previous: int
    series: list[int]


class GroupFeatures(BaseModel):
    id: uuid.UUID
    name: str
    members: int
    counts: dict[str, int]


class Profiles(BaseModel):
    people: int
    with_photo: int
    with_bio: int
    email_off: int


class Features(BaseModel):
    range: Range
    labels: list[str]
    features: list[FeatureOut]
    groups: list[GroupFeatures]
    # The per-group table's columns: [key, label].
    group_columns: list[list[str]]
    profiles: Profiles


def features(db: Session, span: Range) -> Features:
    buckets = buckets_for(db, span)
    start = buckets.first_utc
    now = datetime.now(UTC)
    end_previous = start
    start_previous = None if span == "all" else start - (now - start)
    out = []
    per_group: dict[uuid.UUID, dict[str, int]] = defaultdict(dict)
    columns = []
    for m in metrics():
        out.append(
            FeatureOut(
                key=m.key,
                label=m.label,
                area=m.area,
                total=_query_count(db, m, None, None),
                in_range=_query_count(db, m, start, None),
                previous=0
                if start_previous is None
                else _query_count(db, m, start_previous, end_previous),
                series=_series(db, m, buckets),
            )
        )
        if m.space is not None:
            columns.append([m.key, m.label])
            query = select(m.space, func.count()).select_from(m.column.class_)
            for model, on in m.joins:
                query = query.join(model, on)
            for space_id, n in db.execute(
                query.where(m.column >= start, *m.where).group_by(m.space)
            ).all():
                if space_id:
                    per_group[space_id][m.key] = n

    member_counts = dict(
        db.execute(  # type: ignore[arg-type]
            select(Membership.space_id, func.count()).group_by(Membership.space_id)
        ).all()
    )
    groups = [
        GroupFeatures(
            id=s.id, name=s.name, members=member_counts.get(s.id, 0), counts=per_group.get(s.id, {})
        )
        for s in db.scalars(select(Space).where(Space.kind == "group"))
    ]
    groups.sort(key=lambda g: (-sum(g.counts.values()), g.name.lower()))

    accounts = list(db.scalars(select(Account)))
    profiles = Profiles(
        people=len(accounts),
        with_photo=sum(1 for a in accounts if a.photo_id),
        with_bio=sum(1 for a in accounts if a.bio.strip()),
        email_off=sum(1 for a in accounts if (a.notification_settings or {}).get("email") == "off"),
    )
    return Features(
        range=span,
        labels=buckets.labels(),
        features=out,
        groups=groups,
        group_columns=columns,
        profiles=profiles,
    )


@router.get("/features")
def admin_features(admin: CurrentAdmin, db: DB, range: Range = "week") -> Features:  # noqa: A002
    return features(db, range)
