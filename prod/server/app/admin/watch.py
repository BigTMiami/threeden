"""What the API notes for the admin site's Infrastructure page as it runs:

- `ErrorsMiddleware`: each request that fails with a 500, in server_errors
  (kept 30 days: `tidy`).
- `note_version`: the version this API runs, in versions_seen, so the page
  can list deploys. /api/health calls it (Docker asks every few seconds);
  each process writes once, then once an hour.
"""

import logging
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.admin.models import ServerError, VersionSeen
from app.core.db import SessionLocal
from app.core.version import VERSION

log = logging.getLogger("uvicorn.error")

KEEP_ERRORS = timedelta(days=30)
VERSION_EVERY = 60 * 60  # seconds
_version_noted = 0.0


def note_version(db: Session) -> None:
    global _version_noted
    if time.monotonic() - _version_noted < VERSION_EVERY and _version_noted:
        return
    statement = insert(VersionSeen).values(version=VERSION)
    db.execute(
        statement.on_conflict_do_update(
            index_elements=["version"], set_={"last_seen_at": datetime.now(UTC)}
        )
    )
    db.commit()
    _version_noted = time.monotonic()


# Where errors are written. The tests point it at their own database.
session_maker: Callable[[], Session] = SessionLocal


def record_error(method: str, path: str, status: int, error: str) -> None:
    try:
        with session_maker() as db:
            db.add(ServerError(method=method, path=path[:300], status=status, error=error[:300]))
            db.commit()
    except Exception:  # never let noting an error cause another
        log.exception("couldn't note a server error")


class ErrorsMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        status_code = 0

        async def watch(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, watch)
        except Exception as error:
            record_error(scope["method"], scope["path"], 500, f"{type(error).__name__}: {error}")
            raise
        if status_code >= 500 and status_code != 503:
            record_error(scope["method"], scope["path"], status_code, "")


def tidy(db: Session) -> None:
    db.execute(delete(ServerError).where(ServerError.created_at < datetime.now(UTC) - KEEP_ERRORS))
    db.commit()
