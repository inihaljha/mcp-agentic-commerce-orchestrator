"""Add nullable order history fields without rebuilding populated tables."""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

# Inline references work on SQLite without dropping parent tables.
columns = {
    "order_confirmations": {
        "review_id": "VARCHAR",
        "originating_token_hash": "VARCHAR REFERENCES access_tokens(token_hash)",
        "proposal_id": "VARCHAR REFERENCES budget_proposals(id)",
        "created_at": "TIMESTAMP WITH TIME ZONE",
    },
    "orders": {
        "confirmation_token_hash": "VARCHAR REFERENCES order_confirmations(token_hash)",
        "snapshot_hash": "VARCHAR",
        "restaurant_snapshot": "JSON",
        "budget_snapshot": "JSON",
    },
    "order_items": {"dish_snapshot": "JSON"},
}
indexes = {
    "uq_confirmation_review": ("order_confirmations", ["review_id"]),
    "uq_order_confirmation": ("orders", ["confirmation_token_hash"]),
    "uq_order_event_status": ("order_events", ["order_id", "status"]),
}


def lock_tables():
    if op.get_context().dialect.name == "postgresql":
        op.execute(
            "LOCK TABLE order_confirmations, orders, order_items, order_events IN ACCESS EXCLUSIVE MODE"
        )


def upgrade():
    lock_tables()
    if not op.get_context().as_sql and op.get_bind().scalar(
        sa.text(
            "SELECT 1 FROM order_events GROUP BY order_id,status HAVING count(*)>1 LIMIT 1"
        )
    ):
        raise RuntimeError("Duplicate lifecycle events require manual review")
    for table, fields in columns.items():
        for name, kind in fields.items():
            if name == "created_at" and op.get_context().dialect.name == "sqlite":
                kind = "DATETIME"
            op.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    for name, (table, keys) in indexes.items():
        op.create_index(name, table, keys, unique=True)


def downgrade():
    if op.get_context().as_sql:
        raise RuntimeError("Offline downgrade cannot check order data")
    lock_tables()
    for table, fields in columns.items():
        predicate = " OR ".join(f"{name} IS NOT NULL" for name in fields)
        if op.get_bind().scalar(
            sa.text(f"SELECT 1 FROM {table} WHERE {predicate} LIMIT 1")
        ):
            raise RuntimeError(f"Cannot discard order completion data in {table}")
    for name, (table, _) in indexes.items():
        op.drop_index(name, table_name=table)
    for table, fields in reversed(columns.items()):
        for name in reversed(fields):
            op.drop_column(table, name)
