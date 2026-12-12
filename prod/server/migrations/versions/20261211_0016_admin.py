"""The admin site: site admins, suspensions, activity, the admin log (docs/dev_plan_admin.md)

Revision ID: 0016
Revises: 0015
Created: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _now() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.add_column(
        "accounts",
        sa.Column("is_site_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column("accounts", sa.Column("suspended_at", sa.DateTime(timezone=True)))
    op.add_column("sessions", sa.Column("app_version", sa.String(20)))

    op.create_table(
        "password_links",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("purpose", sa.String(10), nullable=False),
        _now(),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("purpose IN ('welcome', 'reset')", name="purpose"),
    )
    op.create_index("ix_password_links_account_id", "password_links", ["account_id"])

    op.create_table(
        "admin_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _now(),
        sa.Column("admin_id", sa.Uuid()),
        sa.Column("admin_name", sa.String(100), nullable=False),
        sa.Column("action", sa.String(40), nullable=False),
        sa.Column("target_kind", sa.String(20), nullable=False, server_default=""),
        sa.Column("target_id", sa.Uuid()),
        sa.Column("target_label", sa.String(200), nullable=False, server_default=""),
        sa.Column(
            "details",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_index("ix_admin_log_created_at", "admin_log", ["created_at"])
    op.create_index("ix_admin_log_target_id", "admin_log", ["target_id"])
    # The log can't be changed or deleted, even by a mistake in the code.
    # (TRUNCATE, which only the tests use, still works.)
    op.execute(
        """
        CREATE FUNCTION admin_log_keep() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'The admin log can''t be changed or deleted.';
        END $$;
        """
    )
    op.execute(
        "CREATE TRIGGER admin_log_keep BEFORE UPDATE OR DELETE ON admin_log "
        "FOR EACH ROW EXECUTE FUNCTION admin_log_keep()"
    )

    op.create_table(
        "account_activity",
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("client", sa.String(10), primary_key=True),
        sa.Column("hours", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_account_activity_day", "account_activity", ["day"])
    op.create_table(
        "activity_monthly",
        sa.Column("month", sa.Date(), primary_key=True),
        sa.Column("client", sa.String(10), primary_key=True),
        sa.Column("people", sa.Integer(), nullable=False),
    )
    op.create_table(
        "server_errors",
        sa.Column("id", sa.Uuid(), primary_key=True),
        _now(),
        sa.Column("method", sa.String(10), nullable=False),
        sa.Column("path", sa.String(300), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("error", sa.String(300), nullable=False, server_default=""),
    )
    op.create_index("ix_server_errors_created_at", "server_errors", ["created_at"])
    op.create_table(
        "versions_seen",
        sa.Column("version", sa.String(40), primary_key=True),
        sa.Column(
            "first_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_table(
        "admin_cache",
        sa.Column("key", sa.String(40), primary_key=True),
        sa.Column("value", postgresql.JSONB(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "admin_alerts",
        sa.Column("kind", sa.String(40), primary_key=True),
        sa.Column("last_sent_at", sa.DateTime(timezone=True), nullable=False),
    )

    # Activity before today: one row for each session's last day, so the
    # first charts aren't empty. (Only the last day is known.)
    op.execute(
        """
        INSERT INTO account_activity (account_id, day, client, hours)
        SELECT account_id, (last_used_at AT TIME ZONE 'UTC')::date,
               CASE WHEN client = 'web' THEN 'web' ELSE 'ios' END,
               bit_or(1 << extract(hour FROM last_used_at AT TIME ZONE 'UTC')::int)
        FROM sessions
        GROUP BY 1, 2, 3
        ON CONFLICT DO NOTHING
        """
    )


def downgrade() -> None:
    op.drop_table("admin_alerts")
    op.drop_table("admin_cache")
    op.drop_table("versions_seen")
    op.drop_index("ix_server_errors_created_at", "server_errors")
    op.drop_table("server_errors")
    op.drop_table("activity_monthly")
    op.drop_index("ix_account_activity_day", "account_activity")
    op.drop_table("account_activity")
    op.execute("DROP TRIGGER admin_log_keep ON admin_log")
    op.execute("DROP FUNCTION admin_log_keep()")
    op.drop_index("ix_admin_log_target_id", "admin_log")
    op.drop_index("ix_admin_log_created_at", "admin_log")
    op.drop_table("admin_log")
    op.drop_index("ix_password_links_account_id", "password_links")
    op.drop_table("password_links")
    op.drop_column("sessions", "app_version")
    op.drop_column("accounts", "suspended_at")
    op.drop_column("accounts", "is_site_admin")
