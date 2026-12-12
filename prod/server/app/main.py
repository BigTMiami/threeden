"""The FastAPI application. Caddy sends /api/* here, so every route starts with /api."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.routing import APIRoute

from app import health
from app.accounts import photos
from app.accounts import routes as me
from app.admin import access as admin_access
from app.admin import infra as admin_infra
from app.admin import people as admin_people
from app.admin import stats as admin_stats
from app.admin.watch import ErrorsMiddleware
from app.auth import password_links
from app.auth import routes as auth
from app.board import routes as board
from app.chat import routes as chat
from app.core import ratelimit
from app.core.openapi import simplify_optionals
from app.core.origin import OriginCheckMiddleware
from app.core.settings import get_settings
from app.core.version import VERSION
from app.events import home
from app.events import routes as events
from app.files import routes as files
from app.forum import routes as forum
from app.hello import routes as hello
from app.live import changes  # noqa: F401  (watches every session's changes)
from app.live import routes as live
from app.live.hub import hub
from app.notifications import routes as notifications
from app.pages import routes as pages
from app.spaces import invitations, joining, manage
from app.spaces import routes as spaces
from app.tasks import routes as tasks

settings = get_settings()
ratelimit.RateLimiter.scale = settings.rate_limit_scale


def operation_id(route: APIRoute) -> str:
    """Each endpoint's OpenAPI id is its function's name ("answer_event"), so the
    iOS app's generated client reads well."""
    return route.name


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Each API process listens for live changes while it runs (app/live/hub.py)."""
    listener = asyncio.create_task(hub.listen()) if settings.live_listen else None
    yield
    if listener is not None:
        listener.cancel()
        with suppress(asyncio.CancelledError):
            await listener


app = FastAPI(
    lifespan=lifespan,
    title="3den API",
    version=VERSION,
    # Interactive docs only in development.
    docs_url="/api/docs" if settings.is_development else None,
    redoc_url=None,
    openapi_url="/api/openapi.json" if settings.is_development else None,
    generate_unique_id_function=operation_id,
)

_fastapi_openapi = app.openapi


def openapi() -> dict:
    """FastAPI's OpenAPI document, with optional fields made plain (app/core/openapi.py)."""
    if app.openapi_schema is None:
        app.openapi_schema = simplify_optionals(_fastapi_openapi())
    return app.openapi_schema


app.openapi = openapi  # type: ignore[method-assign]

app.add_middleware(OriginCheckMiddleware)
# Outermost: notes requests that fail with a 500 (app/admin/watch.py).
app.add_middleware(ErrorsMiddleware)

app.include_router(health.router)
app.include_router(hello.router)
app.include_router(auth.router)
app.include_router(password_links.router)
app.include_router(me.router)
app.include_router(me.people)
app.include_router(photos.router)
app.include_router(spaces.router)
app.include_router(manage.router)
app.include_router(joining.router)
app.include_router(invitations.router)
app.include_router(events.router)
app.include_router(events.in_spaces)
app.include_router(home.router)
app.include_router(tasks.router)
app.include_router(pages.router)
app.include_router(chat.router)
app.include_router(board.router)
app.include_router(forum.router)
app.include_router(files.router)
app.include_router(notifications.router)
app.include_router(live.router)
# The admin site (docs/dev_plan_admin.md). Not in the API description
# (shared/openapi.json): the apps never use it.
app.include_router(admin_access.router)
app.include_router(admin_people.router)
app.include_router(admin_stats.router)
app.include_router(admin_infra.router)
