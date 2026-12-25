"""request_budgets

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-25 00:56:32.898370

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "budget_proposals",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("review_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("originating_token_hash", sa.String(), nullable=False),
        sa.Column("cart_id", sa.String(), nullable=False),
        sa.Column("base_cart_version", sa.Integer(), nullable=False),
        sa.Column("profile_version", sa.Integer(), nullable=False),
        sa.Column("proposed_items", sa.JSON(), nullable=False),
        sa.Column("proposed_total", sa.Integer(), nullable=False),
        sa.Column("original_default_budget", sa.Integer(), nullable=True),
        sa.Column("original_request_budget", sa.Integer(), nullable=True),
        sa.Column("requested_limit", sa.Integer(), nullable=False),
        sa.Column("override_scope", sa.String(), nullable=False),
        sa.Column("snapshot_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("applied_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("applied_cart_version", sa.Integer(), nullable=True),
        sa.Column("applied_snapshot_hash", sa.String(), nullable=True),
        sa.Column("override_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("declined_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "override_scope IN ('PROFILE_LIMIT','REQUEST_LIMIT','BOTH_LIMITS')"
        ),
        sa.CheckConstraint("base_cart_version>=0 AND expires_at>created_at"),
        sa.CheckConstraint("proposed_total>0 AND proposed_total=requested_limit"),
        sa.ForeignKeyConstraint(
            ["cart_id"],
            ["carts.id"],
        ),
        sa.ForeignKeyConstraint(
            ["originating_token_hash"],
            ["access_tokens.token_hash"],
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("review_id"),
    )
    op.create_index(
        op.f("ix_budget_proposals_user_id"),
        "budget_proposals",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        "one_open_budget_proposal",
        "budget_proposals",
        ["cart_id"],
        unique=True,
        sqlite_where=sa.text(
            "invalidated_at IS NULL AND consumed_at IS NULL AND declined_at IS NULL AND applied_at IS NULL"
        ),
        postgresql_where=sa.text(
            "invalidated_at IS NULL AND consumed_at IS NULL AND declined_at IS NULL AND applied_at IS NULL"
        ),
    )
    # Inline constraint keeps this additive on SQLite (no carts rebuild).
    op.execute(
        "ALTER TABLE carts ADD COLUMN request_budget INTEGER CONSTRAINT ck_cart_request_budget CHECK (request_budget >= 0)"
    )


def downgrade() -> None:
    """Downgrade schema."""
    if op.get_context().as_sql:
        raise RuntimeError("Offline downgrade cannot verify budget data")
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("LOCK TABLE carts, budget_proposals IN ACCESS EXCLUSIVE MODE")
    elif not bind.connection.driver_connection.in_transaction:
        bind.exec_driver_sql("BEGIN IMMEDIATE")
    if bind.scalar(
        sa.text("SELECT 1 FROM carts WHERE request_budget IS NOT NULL LIMIT 1")
    ) or bind.scalar(sa.text("SELECT 1 FROM budget_proposals LIMIT 1")):
        raise RuntimeError("Cannot downgrade while budget data exists")
    op.drop_column("carts", "request_budget")
    op.drop_index(
        "one_open_budget_proposal",
        table_name="budget_proposals",
        sqlite_where=sa.text(
            "invalidated_at IS NULL AND consumed_at IS NULL AND declined_at IS NULL AND applied_at IS NULL"
        ),
        postgresql_where=sa.text(
            "invalidated_at IS NULL AND consumed_at IS NULL AND declined_at IS NULL AND applied_at IS NULL"
        ),
    )
    op.drop_index(op.f("ix_budget_proposals_user_id"), table_name="budget_proposals")
    op.drop_table("budget_proposals")
