"""human_authorization

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-25 01:07:55.534381

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""

    op.create_table(
        "authenticators",
        sa.Column("credential_id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("sign_count", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("sign_count BETWEEN 0 AND 4294967295"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("credential_id"),
        sa.UniqueConstraint("credential_id", "user_id"),
    )
    op.create_index(
        op.f("ix_authenticators_user_id"), "authenticators", ["user_id"], unique=False
    )
    op.create_table(
        "human_sessions",
        sa.Column("session_hash", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("csrf_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("expires_at > created_at"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
        ),
        sa.PrimaryKeyConstraint("session_hash"),
        sa.UniqueConstraint("session_hash", "user_id"),
    )
    op.create_index(
        op.f("ix_human_sessions_user_id"), "human_sessions", ["user_id"], unique=False
    )
    op.create_table(
        "authorization_challenges",
        sa.Column("challenge_hash", sa.String(), nullable=False),
        sa.Column("session_hash", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("purpose", sa.String(), nullable=False),
        sa.Column("target_id", sa.String(), nullable=True),
        sa.Column("snapshot_hash", sa.String(), nullable=True),
        sa.Column("origin", sa.String(), nullable=False),
        sa.Column("rp_id", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("invalidated_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(purpose='ENROLL' AND target_id IS NULL AND snapshot_hash IS NULL) OR (purpose IN ('BUDGET_OVERRIDE','CHECKOUT','HIGH_VALUE') AND target_id IS NOT NULL AND snapshot_hash IS NOT NULL)"
        ),
        sa.CheckConstraint("expires_at > created_at"),
        sa.ForeignKeyConstraint(
            ["session_hash", "user_id"],
            ["human_sessions.session_hash", "human_sessions.user_id"],
        ),
        sa.PrimaryKeyConstraint("challenge_hash"),
        sa.UniqueConstraint(
            "challenge_hash", "user_id", "purpose", "target_id", "snapshot_hash"
        ),
    )
    op.create_index(
        "uq_order_confirmations_binding",
        "order_confirmations",
        ["token_hash", "user_id", "snapshot_hash"],
        unique=True,
    )
    op.create_index(
        "uq_budget_proposals_binding",
        "budget_proposals",
        ["id", "user_id", "snapshot_hash"],
        unique=True,
    )
    op.create_table(
        "authorization_events",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("challenge_hash", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=False),
        sa.Column("credential_id", sa.String(), nullable=False),
        sa.Column("assertion_hash", sa.String(), nullable=False),
        sa.Column("purpose", sa.String(), nullable=False),
        sa.Column("target_id", sa.String(), nullable=False),
        sa.Column("confirmation_token_hash", sa.String(), nullable=True),
        sa.Column("proposal_id", sa.String(), nullable=True),
        sa.Column("snapshot_hash", sa.String(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "(purpose='BUDGET_OVERRIDE' AND proposal_id IS NOT NULL AND target_id=proposal_id AND confirmation_token_hash IS NULL) OR (purpose IN ('CHECKOUT','HIGH_VALUE') AND confirmation_token_hash IS NOT NULL AND target_id=confirmation_token_hash AND proposal_id IS NULL)"
        ),
        sa.CheckConstraint("expires_at > created_at"),
        sa.ForeignKeyConstraint(
            ["challenge_hash", "user_id", "purpose", "target_id", "snapshot_hash"],
            [
                "authorization_challenges.challenge_hash",
                "authorization_challenges.user_id",
                "authorization_challenges.purpose",
                "authorization_challenges.target_id",
                "authorization_challenges.snapshot_hash",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["confirmation_token_hash", "user_id", "snapshot_hash"],
            [
                "order_confirmations.token_hash",
                "order_confirmations.user_id",
                "order_confirmations.snapshot_hash",
            ],
        ),
        sa.ForeignKeyConstraint(
            ["credential_id", "user_id"],
            ["authenticators.credential_id", "authenticators.user_id"],
        ),
        sa.ForeignKeyConstraint(
            ["proposal_id", "user_id", "snapshot_hash"],
            [
                "budget_proposals.id",
                "budget_proposals.user_id",
                "budget_proposals.snapshot_hash",
            ],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("assertion_hash"),
        sa.UniqueConstraint("challenge_hash"),
        sa.UniqueConstraint("purpose", "target_id"),
    )


def downgrade() -> None:
    """Downgrade schema."""

    if op.get_context().as_sql:
        raise RuntimeError("Offline downgrade cannot check authorization data")
    db = op.get_bind()
    tables = (
        "authorization_events",
        "authorization_challenges",
        "authenticators",
        "human_sessions",
    )
    if db.dialect.name == "postgresql":
        op.execute("LOCK TABLE " + ", ".join(tables) + " IN ACCESS EXCLUSIVE MODE")
    for table in tables:
        if db.scalar(sa.text(f"SELECT 1 FROM {table} LIMIT 1")):
            raise RuntimeError(f"Cannot discard authorization data in {table}")
    op.drop_table("authorization_events")
    op.drop_index("uq_budget_proposals_binding", table_name="budget_proposals")
    op.drop_index("uq_order_confirmations_binding", table_name="order_confirmations")
    op.drop_table("authorization_challenges")
    op.drop_index(op.f("ix_human_sessions_user_id"), table_name="human_sessions")
    op.drop_table("human_sessions")
    op.drop_index(op.f("ix_authenticators_user_id"), table_name="authenticators")
    op.drop_table("authenticators")
