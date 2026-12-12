"""Alembic environment: connects with DATABASE_URL and knows the models."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine

# Importing the models registers their tables with Base.metadata.
import app.accounts.models  # noqa: F401
import app.admin.models  # noqa: F401
import app.auth.models  # noqa: F401
import app.board.models  # noqa: F401
import app.chat.models  # noqa: F401
import app.events.models  # noqa: F401
import app.files.models  # noqa: F401
import app.forum.models  # noqa: F401
import app.hello.models  # noqa: F401
import app.notifications.models  # noqa: F401
import app.pages.models  # noqa: F401
import app.spaces.models  # noqa: F401
import app.tasks.models  # noqa: F401
from app.core.db import Base
from app.core.settings import get_settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata

# Tests pass their own database address in config.attributes["url"].
url = config.attributes.get("url") or get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    engine = create_engine(url)
    with engine.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
