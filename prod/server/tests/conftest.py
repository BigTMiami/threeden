"""Tests run against a separate database (TEST_DATABASE_URL), created if missing
and migrated with Alembic, so the migrations are tested too. Tables are emptied
before each test."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url
from sqlalchemy.orm import Session, sessionmaker

from app.auth import passwords
from app.core import ratelimit
from app.core.db import Base, get_db
from app.core.settings import get_settings
from app.main import app
from tests.event_world import world  # noqa: F401  (the events tests' fixture)

# No live listener in the tests: test_live.py listens for itself.
get_settings().live_listen = False

SERVER_DIR = Path(__file__).resolve().parent.parent

# Real Argon2 takes about 50 ms a hash (much more on a busy Docker VM).
passwords.use_cheapest_settings()
# The real limits, whatever the stack sets for the browser checks.
ratelimit.RateLimiter.scale = 1.0


def _test_url() -> str:
    url = get_settings().test_database_url
    if not url:
        pytest.exit("TEST_DATABASE_URL isn't set (see prod/.env.example)", returncode=1)
    if url == get_settings().database_url:
        pytest.exit("TEST_DATABASE_URL must differ from DATABASE_URL", returncode=1)
    return url


def _create_database_if_missing(url: str) -> None:
    target = make_url(url)
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": target.database}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    url = _test_url()
    _create_database_if_missing(url)
    config = Config(str(SERVER_DIR / "alembic.ini"))
    config.attributes["url"] = url
    command.upgrade(config, "head")
    eng = create_engine(url)
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    maker = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with maker() as session:
        yield session


@pytest.fixture(autouse=True)
def fresh_rate_limits() -> None:
    for limiter in ratelimit.ALL:
        limiter.reset()


ORIGIN = "http://testserver"  # TestClient's own address


def _client(db: Session, **kwargs) -> TestClient:
    app.dependency_overrides[get_db] = lambda: db
    return TestClient(app, **kwargs)


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    """Like an app: no Origin header, no cookies unless a test adds them."""
    with _client(db) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def browser(db: Session) -> Iterator[TestClient]:
    """Like a browser on the site: sends Origin, keeps cookies."""
    with _client(db, headers={"Origin": ORIGIN, "User-Agent": SAFARI_MAC}) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def other_browser(db: Session) -> Iterator[TestClient]:
    """A second browser (its own cookies)."""
    with _client(db, headers={"Origin": ORIGIN}) as c:
        yield c


SAFARI_MAC = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/26.0 Safari/605.1.15"
)
