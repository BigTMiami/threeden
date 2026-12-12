"""GET /api/health: is the API up, can it reach the database, which version is
running, and who may make an account ("open", or "invite": only with a
group's invite link), so the apps show the right sign-up screen."""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.admin.watch import note_version
from app.core.db import get_db
from app.core.settings import get_settings
from app.core.version import VERSION

router = APIRouter()


@router.get("/api/health")
def health(response: Response, db: Annotated[Session, Depends(get_db)]) -> dict[str, str]:
    """Whether the API can reach the database, which version is running, and
    who may sign up (`signup`: "open", or "invite" for invite links only)."""
    about = {"version": VERSION, "signup": get_settings().signup_mode}
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {"status": "degraded", "database": "unavailable", **about}
    try:
        note_version(db)  # for the admin site's list of deploys
    except SQLAlchemyError:
        db.rollback()
    return {"status": "ok", "database": "ok", **about}
