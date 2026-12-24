"""the whole database schema, in one file

Revision ID: 0001
Revises:
Create Date: 2026-06-16

Creates: users, refresh_tokens, connections, migrations, migration_tables,
migration_logs, migration_checkpoints.

Edit this file to change the schema, instead of adding another one. Databases
that already ran it won't notice an edit, so run it again on each of them:

    alembic stamp --purge base
    alembic upgrade head

This keeps all data and also repairs a database left at any other version. It
only works while every statement here is safe to repeat.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from app.models.enums import (
    DBType,
    LogLevel,
    MigrationStatus,
    Role,
    SSLMode,
    TableStatus,
    UserStatus,
)

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Text columns that may only hold the members of an enum.
ENUM_COLUMNS = (
    ("users", "role", Role),
    ("users", "status", UserStatus),
    ("connections", "db_type", DBType),
    ("connections", "ssl_mode", SSLMode),
    ("migrations", "status", MigrationStatus),
    ("migration_tables", "status", TableStatus),
    ("migration_logs", "level", LogLevel),
)


def upgrade() -> None:
    # ── users ────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("hashed_password", sa.String(length=255), nullable=False),
        sa.Column("full_name", sa.String(length=255), nullable=True),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column(
            "preferences", postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"), nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name="pk_users"),
        if_not_exists=True,
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True, if_not_exists=True)

    # ── refresh_tokens ───────────────────────────────────────────
    op.create_table(
        "refresh_tokens",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("jti", sa.String(length=64), nullable=False),
        sa.Column("user_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_refresh_tokens"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"],
            name="fk_refresh_tokens_user_id_users", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("jti", name="uq_refresh_tokens_jti"),
        if_not_exists=True,
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"], if_not_exists=True)
    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"], if_not_exists=True)

    # ── connections ──────────────────────────────────────────────
    op.create_table(
        "connections",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("db_type", sa.String(length=32), nullable=False),
        sa.Column("host", sa.String(length=255), nullable=True),
        sa.Column("port", sa.Integer(), nullable=True),
        sa.Column("database_name", sa.String(length=255), nullable=False),
        sa.Column("username", sa.String(length=255), nullable=True),
        sa.Column("encrypted_password", sa.Text(), nullable=True),
        sa.Column("ssl_mode", sa.String(length=32), nullable=False),
        sa.Column("extra_params", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_connections"),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"],
            name="fk_connections_owner_id_users", ondelete="CASCADE",
        ),
        if_not_exists=True,
    )
    op.create_index("ix_connections_owner_id", "connections", ["owner_id"], if_not_exists=True)

    # ── migrations ───────────────────────────────────────────────
    op.create_table(
        "migrations",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("source_connection_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("target_connection_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("options", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("total_rows", sa.BigInteger(), nullable=False),
        sa.Column("processed_rows", sa.BigInteger(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("celery_task_id", sa.String(length=64), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("owner_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_migrations"),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"],
            name="fk_migrations_owner_id_users", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["source_connection_id"], ["connections.id"],
            name="fk_migrations_source_connection_id_connections", ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["target_connection_id"], ["connections.id"],
            name="fk_migrations_target_connection_id_connections", ondelete="RESTRICT",
        ),
        if_not_exists=True,
    )
    op.create_index("ix_migrations_status", "migrations", ["status"], if_not_exists=True)
    op.create_index("ix_migrations_owner_id", "migrations", ["owner_id"], if_not_exists=True)
    op.create_index(
        "ix_migrations_source_connection_id", "migrations", ["source_connection_id"],
        if_not_exists=True,
    )
    op.create_index(
        "ix_migrations_target_connection_id", "migrations", ["target_connection_id"],
        if_not_exists=True,
    )

    # ── migration_tables ─────────────────────────────────────────
    op.create_table(
        "migration_tables",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("migration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("source_table", sa.String(length=255), nullable=False),
        sa.Column("target_table", sa.String(length=255), nullable=False),
        sa.Column("selected_columns", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("column_mapping", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("filters", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("rows_total", sa.BigInteger(), nullable=False),
        sa.Column("rows_processed", sa.BigInteger(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_migration_tables"),
        sa.ForeignKeyConstraint(
            ["migration_id"], ["migrations.id"],
            name="fk_migration_tables_migration_id_migrations", ondelete="CASCADE",
        ),
        if_not_exists=True,
    )
    op.create_index("ix_migration_tables_migration_id", "migration_tables", ["migration_id"], if_not_exists=True)

    # ── migration_logs (monotonic BigInteger PK) ─────────────────
    op.create_table(
        "migration_logs",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("migration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("level", sa.String(length=32), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("context", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_migration_logs"),
        sa.ForeignKeyConstraint(
            ["migration_id"], ["migrations.id"],
            name="fk_migration_logs_migration_id_migrations", ondelete="CASCADE",
        ),
        if_not_exists=True,
    )
    op.create_index("ix_migration_logs_migration_id_id", "migration_logs", ["migration_id", "id"], if_not_exists=True)

    # ── migration_checkpoints ────────────────────────────────────
    op.create_table(
        "migration_checkpoints",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("migration_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("table_name", sa.String(length=255), nullable=False),
        sa.Column("last_offset", sa.BigInteger(), nullable=False),
        sa.Column("rows_processed", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_migration_checkpoints"),
        sa.ForeignKeyConstraint(
            ["migration_id"], ["migrations.id"],
            name="fk_migration_checkpoints_migration_id_migrations", ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "migration_id", "table_name", name="uq_checkpoint_migration_table"
        ),
        if_not_exists=True,
    )

    # ── older databases ──────────────────────────────────────────
    # "if_not_exists" skips a table that is already there, so any later change
    # to an existing table must be repeated here.
    op.execute(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS "
        "preferences JSONB NOT NULL DEFAULT '{}'::jsonb"
    )
    op.execute("DROP INDEX IF EXISTS ix_refresh_tokens_jti")  # same as uq_refresh_tokens_jti

    # ── allowed values ───────────────────────────────────────────
    # Replaced on every run, so that new enum members are picked up.
    for table, column, enum in ENUM_COLUMNS:
        name = f"ck_{table}_{enum.__name__.lower()}"
        values = ", ".join(f"'{member.value}'" for member in enum)
        op.execute(
            f"ALTER TABLE {table} DROP CONSTRAINT IF EXISTS {name}, "
            f"ADD CONSTRAINT {name} CHECK ({column} IN ({values}))"
        )


def downgrade() -> None:
    for table in (
        "migration_checkpoints", "migration_logs", "migration_tables", "migrations",
        "connections", "refresh_tokens", "users",
    ):
        op.drop_table(table)
