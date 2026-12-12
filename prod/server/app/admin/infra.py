"""The admin site's Infrastructure and Overview pages (docs/dev_plan_admin.md).

What the server knows by itself: its disk, memory, load and uptime (the
container sees the machine's), the database's size, the files people
stored, emails and pushes sent, the worker's queue, server errors, the
versions that ran, and the HTTPS certificate (asked of Caddy).

What it asks AWS, with the read-only key from admin_setup.sh (none: those
parts say "AWS isn't connected here"):

    backups      the newest dump in BACKUP_BUCKET          every hour
    email        SES: sent, bounces and complaints          every hour
    instance     EC2: its type and when it started          every day
    cost         Cost Explorer: this month and last month   every day (a cent a time)

Answers are kept in admin_cache. The worker refreshes them (app/admin/
alerts.py), so pages don't wait for AWS.
"""

import os
import shutil
import socket
import ssl
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.accounts.models import Account, AccountPhoto
from app.admin.access import CurrentAdmin, log
from app.admin.activity import today
from app.admin.models import AccountActivity, AdminCache, ServerError, VersionSeen
from app.chat.models import Message
from app.core.db import get_db
from app.core.settings import get_settings
from app.core.version import VERSION
from app.files.models import StoredFile
from app.notifications.models import Job
from app.spaces.models import Space

router = APIRouter(prefix="/api/admin", tags=["admin"], include_in_schema=False)

DB = Annotated[Session, Depends(get_db)]

KEEP = {
    "backups": timedelta(hours=1),
    "email": timedelta(hours=1),
    "instance": timedelta(days=1),
    "cost": timedelta(days=1),
    "certificate": timedelta(hours=6),
}
# The Refresh button can ask for costs again, but not more than this often.
COST_REFRESH_EVERY = timedelta(hours=1)
WORKER_LATE = timedelta(minutes=5)


# ─── The cache ──────────────────────────────────────────────────────────────


def cached(db: Session, key: str) -> tuple[dict[str, Any] | None, datetime | None]:
    row = db.get(AdminCache, key)
    return (row.value, row.fetched_at) if row else (None, None)


def keep(db: Session, key: str, value: dict[str, Any]) -> None:
    statement = insert(AdminCache).values(key=key, value=value, fetched_at=datetime.now(UTC))
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["key"], set_={"value": value, "fetched_at": datetime.now(UTC)}
        )
    )
    db.commit()


def note_worker_alive(db: Session) -> None:
    """The worker calls this every minute; the Overview checks it."""
    keep(db, "worker", {"at": datetime.now(UTC).isoformat()})


# ─── AWS ────────────────────────────────────────────────────────────────────


def aws_connected() -> bool:
    s = get_settings()
    return bool(s.admin_aws_access_key_id and s.admin_aws_secret_access_key)


def aws(service: str) -> Any:
    import boto3

    s = get_settings()
    return boto3.client(
        service,
        region_name=s.aws_region,
        aws_access_key_id=s.admin_aws_access_key_id,
        aws_secret_access_key=s.admin_aws_secret_access_key,
    )


def fetch_backups() -> dict[str, Any]:
    s = get_settings()
    if not s.backup_bucket:
        return {"error": "BACKUP_BUCKET isn't set."}
    prefix = f"{s.app_env}/db/"
    newest, count, total = None, 0, 0
    pages = (
        aws("s3").get_paginator("list_objects_v2").paginate(Bucket=s.backup_bucket, Prefix=prefix)
    )
    for page in pages:
        for item in page.get("Contents", []):
            count += 1
            total += item["Size"]
            if newest is None or item["LastModified"] > newest["LastModified"]:
                newest = item
    return {
        "count": count,
        "total_bytes": total,
        "last_at": newest["LastModified"].isoformat() if newest else None,
        "last_bytes": newest["Size"] if newest else None,
        "last_key": newest["Key"] if newest else None,
    }


def fetch_email() -> dict[str, Any]:
    points = aws("ses").get_send_statistics().get("SendDataPoints", [])
    since = datetime.now(UTC) - timedelta(days=14)
    attempts = bounces = complaints = rejects = 0
    for p in points:
        if p["Timestamp"] >= since:
            attempts += p["DeliveryAttempts"]
            bounces += p["Bounces"]
            complaints += p["Complaints"]
            rejects += p["Rejects"]
    quota = aws("ses").get_send_quota()
    return {
        "attempts_14d": attempts,
        "bounces_14d": bounces,
        "complaints_14d": complaints,
        "rejects_14d": rejects,
        "bounce_rate": bounces / attempts if attempts else 0.0,
        "complaint_rate": complaints / attempts if attempts else 0.0,
        "max_24h": quota.get("Max24HourSend"),
        "sent_24h": quota.get("SentLast24Hours"),
    }


def fetch_instance() -> dict[str, Any]:
    name = get_settings().admin_instance_name
    if not name:
        return {"error": "ADMIN_INSTANCE_NAME isn't set."}
    found = aws("ec2").describe_instances(
        Filters=[
            {"Name": "tag:Name", "Values": [name]},
            {"Name": "instance-state-name", "Values": ["running", "stopped", "pending"]},
        ]
    )
    for reservation in found.get("Reservations", []):
        for i in reservation.get("Instances", []):
            return {
                "id": i["InstanceId"],
                "type": i["InstanceType"],
                "state": i["State"]["Name"],
                "launched_at": i["LaunchTime"].isoformat(),
                "zone": i.get("Placement", {}).get("AvailabilityZone"),
            }
    return {"error": f"No instance named {name!r}."}


def _money(amount: dict[str, Any]) -> float:
    return round(float(amount.get("Amount", 0)), 2)


def fetch_cost() -> dict[str, Any]:
    """This month so far and last month: the whole account by service, and
    3den's own (the Project=threeden tag) by environment. Two requests: two
    cents."""
    day = datetime.now(UTC).date()
    first = day.replace(day=1)
    last_first = (first - timedelta(days=1)).replace(day=1)
    period = {"Start": last_first.isoformat(), "End": (day + timedelta(days=1)).isoformat()}
    ce = aws("ce")
    by_service = ce.get_cost_and_usage(
        TimePeriod=period,
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        GroupBy=[{"Type": "DIMENSION", "Key": "SERVICE"}],
    )
    ours = ce.get_cost_and_usage(
        TimePeriod=period,
        Granularity="MONTHLY",
        Metrics=["UnblendedCost"],
        Filter={"Tags": {"Key": "Project", "Values": ["threeden"]}},
        GroupBy=[{"Type": "TAG", "Key": "Environment"}],
    )

    def months(answer: dict[str, Any]) -> dict[str, dict[str, float]]:
        out: dict[str, dict[str, float]] = {}
        for result in answer.get("ResultsByTime", []):
            start = result["TimePeriod"]["Start"]
            groups = {}
            for g in result.get("Groups", []):
                key = g["Keys"][0].split("$", 1)[-1] or "untagged"
                groups[key] = _money(g["Metrics"]["UnblendedCost"])
            out[start] = groups
        return out

    services = months(by_service)
    tagged = months(ours)
    this, last = first.isoformat(), last_first.isoformat()
    month_to_date = round(sum(services.get(this, {}).values()), 2)
    days_in_month = ((first + timedelta(days=32)).replace(day=1) - first).days
    return {
        "month_to_date": month_to_date,
        "last_month": round(sum(services.get(last, {}).values()), 2),
        # A straight line from the month so far.
        "forecast": round(month_to_date / day.day * days_in_month, 2),
        "by_service": dict(
            sorted(services.get(this, {}).items(), key=lambda kv: kv[1], reverse=True)
        ),
        "threeden_month_to_date": round(sum(tagged.get(this, {}).values()), 2),
        "threeden_last_month": round(sum(tagged.get(last, {}).values()), 2),
        "by_environment": tagged.get(this, {}),
    }


def fetch_certificate() -> dict[str, Any]:
    """Ask Caddy (the `web` container) for the site's certificate."""
    name, _, port = get_settings().site_address.partition(":")
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with (
        socket.create_connection(("web", int(port or 443)), timeout=5) as raw,
        context.wrap_socket(raw, server_hostname=name) as tls,
    ):
        der = tls.getpeercert(binary_form=True)
    assert der is not None
    from cryptography import x509

    cert = x509.load_der_x509_certificate(der)
    return {
        "name": name,
        "expires_at": cert.not_valid_after_utc.isoformat(),
        "issuer": cert.issuer.rfc4514_string(),
    }


FETCHERS = {
    "backups": fetch_backups,
    "email": fetch_email,
    "instance": fetch_instance,
    "cost": fetch_cost,
    "certificate": fetch_certificate,
}


def needs_aws(key: str) -> bool:
    return key != "certificate"


def available(key: str) -> bool:
    if key == "certificate":
        return bool(get_settings().site_address)
    return aws_connected()


def refresh(db: Session, key: str, force: bool = False) -> None:
    """Ask again if the answer is old (or `force`). A failure is kept as
    {"error": …}, so the page can say what went wrong."""
    if not available(key):
        return
    _, fetched = cached(db, key)
    if not force and fetched and datetime.now(UTC) - fetched < KEEP[key]:
        return
    try:
        value = FETCHERS[key]()
    except Exception as error:  # AWS or the network said no
        value = {"error": f"{type(error).__name__}: {error}"[:300]}
    keep(db, key, value)


def refresh_all(db: Session) -> None:
    for key in FETCHERS:
        refresh(db, key)


class Part(BaseModel):
    """One part read from AWS or Caddy: its answer, when, and whether it can
    be had here at all."""

    available: bool
    fetched_at: datetime | None
    value: dict[str, Any] | None


def part(db: Session, key: str) -> Part:
    value, fetched = cached(db, key)
    return Part(available=available(key), fetched_at=fetched, value=value)


# ─── The machine ────────────────────────────────────────────────────────────


def machine() -> dict[str, Any]:
    out: dict[str, Any] = {"cpus": os.cpu_count()}
    try:
        out["load"] = [round(x, 2) for x in os.getloadavg()]
    except OSError:
        out["load"] = None
    try:
        with open("/proc/uptime") as f:
            out["uptime_seconds"] = int(float(f.read().split()[0]))
    except OSError:
        out["uptime_seconds"] = None
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                key, value = line.split(":", 1)
                info[key] = int(value.split()[0]) * 1024
        out["memory_total"] = info.get("MemTotal")
        out["memory_available"] = info.get("MemAvailable")
        out["swap_total"] = info.get("SwapTotal")
        out["swap_free"] = info.get("SwapFree")
    except OSError:
        out["memory_total"] = out["memory_available"] = None
    disk = shutil.disk_usage("/")
    out["disk_total"] = disk.total
    out["disk_used"] = disk.used
    return out


def disk_fraction() -> float:
    disk = shutil.disk_usage("/")
    return disk.used / disk.total if disk.total else 0.0


# ─── Warnings (the Overview, and the worker's emails) ──────────────────────


class Warning(BaseModel):
    kind: str
    text: str


def _iso(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def warnings(db: Session) -> list[Warning]:
    """What needs someone, from what's known now (no AWS calls)."""
    found: list[Warning] = []
    now = datetime.now(UTC)
    budget = get_settings().budget_usd

    backups, _ = cached(db, "backups")
    if aws_connected() and backups and "error" not in backups:
        last = _iso(backups.get("last_at"))
        if last is None or now - last > timedelta(hours=26):
            when = f"since {last:%b %-d}" if last else "at all"
            found.append(Warning(kind="backup", text=f"No backup {when}."))
    if disk_fraction() > 0.8:
        found.append(Warning(kind="disk", text=f"The server’s disk is {disk_fraction():.0%} full."))
    cert, _ = cached(db, "certificate")
    if cert and "error" not in cert:
        expires = _iso(cert.get("expires_at"))
        if expires and expires - now < timedelta(days=14):
            days = max((expires - now).days, 0)
            found.append(
                Warning(kind="certificate", text=f"The HTTPS certificate expires in {days} days.")
            )
    cost, _ = cached(db, "cost")
    if cost and "error" not in cost:
        if cost.get("month_to_date", 0) > budget:
            found.append(
                Warning(
                    kind="cost",
                    text=f"AWS costs this month (${cost['month_to_date']:.2f}) are over the "
                    f"${budget:.0f} budget.",
                )
            )
        elif cost.get("forecast", 0) > budget:
            found.append(
                Warning(
                    kind="cost",
                    text=f"AWS costs may reach ${cost['forecast']:.2f} this month, over the "
                    f"${budget:.0f} budget.",
                )
            )
    email, _ = cached(db, "email")
    if email and "error" not in email and email.get("attempts_14d", 0) >= 20:
        if email.get("bounce_rate", 0) > 0.05:
            found.append(
                Warning(
                    kind="bounces",
                    text=f"{email['bounce_rate']:.0%} of emails bounced in the last 2 weeks. "
                    "Above 10%, Amazon may stop 3den’s email.",
                )
            )
        if email.get("complaint_rate", 0) > 0.001:
            found.append(Warning(kind="complaints", text="People marked 3den’s emails as spam."))
    errors = int(
        db.scalar(select(func.count()).where(ServerError.created_at >= now - timedelta(hours=1)))
        or 0
    )
    if errors:
        found.append(
            Warning(
                kind="errors",
                text=f"{errors} server error{'s' if errors != 1 else ''} in the last hour.",
            )
        )
    worker, _ = cached(db, "worker")
    seen = _iso(worker.get("at")) if worker else None
    if seen is None or now - seen > WORKER_LATE:
        found.append(Warning(kind="worker", text="The worker (emails, pushes) isn’t running."))
    stuck = int(
        db.scalar(
            select(func.count()).where(
                Job.done_at.is_(None), Job.run_at < now - timedelta(minutes=15)
            )
        )
        or 0
    )
    if stuck:
        found.append(
            Warning(kind="queue", text=f"{stuck} emails or pushes have waited over 15 minutes.")
        )
    return found


# ─── The pages ──────────────────────────────────────────────────────────────


class Overview(BaseModel):
    environment: str
    version: str
    database_ok: bool
    worker_seen_at: datetime | None
    active_today: int
    new_this_week: int
    messages_today: int
    people: int
    groups: int
    warnings: list[Warning]


def _start_of_today() -> datetime:
    from app.admin.activity import zone

    return datetime.combine(today(), datetime.min.time(), tzinfo=zone()).astimezone(UTC)


@router.get("/overview")
def admin_overview(admin: CurrentAdmin, db: DB) -> Overview:
    """Is everything OK? Health, today's numbers and warnings."""
    try:
        db.execute(text("SELECT 1"))
        database_ok = True
    except Exception:
        database_ok = False
    worker, _ = cached(db, "worker")
    day = today()
    return Overview(
        environment=get_settings().app_env,
        version=VERSION,
        database_ok=database_ok,
        worker_seen_at=_iso(worker.get("at")) if worker else None,
        active_today=int(
            db.scalar(
                select(func.count(func.distinct(AccountActivity.account_id))).where(
                    AccountActivity.day == day
                )
            )
            or 0
        ),
        new_this_week=int(
            db.scalar(
                select(func.count()).where(
                    Account.created_at >= datetime.now(UTC) - timedelta(days=7)
                )
            )
            or 0
        ),
        messages_today=int(
            db.scalar(select(func.count()).where(Message.created_at >= _start_of_today())) or 0
        ),
        people=int(db.scalar(select(func.count()).select_from(Account)) or 0),
        groups=int(db.scalar(select(func.count()).where(Space.kind == "group")) or 0),
        warnings=warnings(db),
    )


class Deploy(BaseModel):
    version: str
    first_seen_at: datetime
    last_seen_at: datetime


class TableSize(BaseModel):
    name: str
    bytes: int
    rows: int


class GroupStorage(BaseModel):
    id: str
    name: str
    bytes: int
    files: int


class ErrorRow(BaseModel):
    created_at: datetime
    method: str
    path: str
    status: int
    error: str


class Jobs(BaseModel):
    emails_today: int
    emails_week: int
    emails_failed_week: int
    pushes_today: int
    pushes_week: int
    pushes_failed_week: int
    waiting: int
    worker_seen_at: datetime | None


class Infrastructure(BaseModel):
    environment: str
    version: str
    aws_connected: bool
    budget_usd: float
    machine: dict[str, Any]
    deploys: list[Deploy]
    database_bytes: int
    tables: list[TableSize]
    storage_bytes: int
    storage_files: int
    photo_bytes: int
    storage_groups: list[GroupStorage]
    jobs: Jobs
    errors_day: int
    errors: list[ErrorRow]
    backups: Part
    email: Part
    instance: Part
    cost: Part
    certificate: Part


def _jobs(db: Session) -> Jobs:
    now = datetime.now(UTC)
    start = _start_of_today()
    week = now - timedelta(days=7)

    def n(*where) -> int:
        return int(db.scalar(select(func.count()).select_from(Job).where(*where)) or 0)

    worker, _ = cached(db, "worker")
    return Jobs(
        emails_today=n(Job.kind == "email", Job.outcome == "sent", Job.done_at >= start),
        emails_week=n(Job.kind == "email", Job.outcome == "sent", Job.done_at >= week),
        emails_failed_week=n(Job.kind == "email", Job.outcome == "failed", Job.done_at >= week),
        pushes_today=n(Job.kind == "push", Job.outcome == "sent", Job.done_at >= start),
        pushes_week=n(Job.kind == "push", Job.outcome == "sent", Job.done_at >= week),
        pushes_failed_week=n(Job.kind == "push", Job.outcome == "failed", Job.done_at >= week),
        waiting=n(Job.done_at.is_(None)),
        worker_seen_at=_iso(worker.get("at")) if worker else None,
    )


def infrastructure(db: Session) -> Infrastructure:
    now = datetime.now(UTC)
    tables = db.execute(
        text(
            "SELECT relname, pg_total_relation_size(relid), n_live_tup "
            "FROM pg_stat_user_tables ORDER BY 2 DESC LIMIT 10"
        )
    ).all()
    storage = db.execute(
        select(func.coalesce(func.sum(StoredFile.size), 0), func.count()).where(
            StoredFile.status == "ready"
        )
    ).one()
    photos = db.scalar(
        select(func.coalesce(func.sum(AccountPhoto.size), 0)).where(AccountPhoto.status == "ready")
    )
    top = db.execute(
        select(Space.id, Space.name, func.sum(StoredFile.size), func.count())
        .join(StoredFile, StoredFile.space_id == Space.id)
        .where(StoredFile.status == "ready")
        .group_by(Space.id, Space.name)
        .order_by(func.sum(StoredFile.size).desc())
        .limit(10)
    ).all()
    errors = db.scalars(select(ServerError).order_by(ServerError.created_at.desc()).limit(20)).all()
    return Infrastructure(
        environment=get_settings().app_env,
        version=VERSION,
        aws_connected=aws_connected(),
        budget_usd=get_settings().budget_usd,
        machine=machine(),
        deploys=[
            Deploy(version=v.version, first_seen_at=v.first_seen_at, last_seen_at=v.last_seen_at)
            for v in db.scalars(
                select(VersionSeen).order_by(VersionSeen.first_seen_at.desc()).limit(10)
            )
        ],
        database_bytes=int(db.scalar(text("SELECT pg_database_size(current_database())")) or 0),
        tables=[TableSize(name=name, bytes=size, rows=rows) for name, size, rows in tables],
        storage_bytes=int(storage[0]),
        storage_files=int(storage[1]),
        photo_bytes=int(photos or 0),
        storage_groups=[
            GroupStorage(id=str(i), name=name, bytes=int(size), files=int(files))
            for i, name, size, files in top
        ],
        jobs=_jobs(db),
        errors_day=int(
            db.scalar(select(func.count()).where(ServerError.created_at >= now - timedelta(days=1)))
            or 0
        ),
        errors=[
            ErrorRow(
                created_at=e.created_at,
                method=e.method,
                path=e.path,
                status=e.status,
                error=e.error,
            )
            for e in errors
        ],
        backups=part(db, "backups"),
        email=part(db, "email"),
        instance=part(db, "instance"),
        cost=part(db, "cost"),
        certificate=part(db, "certificate"),
    )


@router.get("/infrastructure")
def admin_infrastructure(admin: CurrentAdmin, db: DB) -> Infrastructure:
    return infrastructure(db)


@router.post("/infrastructure/refresh")
def admin_refresh(admin: CurrentAdmin, db: DB) -> Infrastructure:
    """Ask AWS and Caddy again now. Costs at most once an hour (a cent a time)."""
    for key in FETCHERS:
        if key == "cost":
            _, fetched = cached(db, key)
            if fetched and datetime.now(UTC) - fetched < COST_REFRESH_EVERY:
                continue
        refresh(db, key, force=True)
    log(db, admin, "infrastructure_refreshed")
    db.commit()
    return infrastructure(db)
