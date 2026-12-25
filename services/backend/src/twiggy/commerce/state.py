from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.orm import Session

from twiggy.database.models import BudgetProposal, OrderConfirmation, User, UserProfile


def lock_user(db: Session, uid: str) -> UserProfile:
    # All cart, profile and destination writers acquire the same lock first.
    if (
        db.get_bind().dialect.name == "sqlite"
        and not db.connection().connection.driver_connection.in_transaction
    ):
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    db.get(User, uid, with_for_update=True)
    profile = db.get(UserProfile, uid, with_for_update=True, populate_existing=True)
    if not profile:
        raise HTTPException(409, "Profile unavailable")
    return profile


def invalidate_confirmations(db: Session, uid: str):
    db.execute(
        update(OrderConfirmation)
        .where(
            OrderConfirmation.user_id == uid,
            OrderConfirmation.invalidated_at.is_(None),
            OrderConfirmation.consumed_at.is_(None),
        )
        .values(invalidated_at=datetime.now(UTC))
    )


def invalidate_proposals(db: Session, uid: str):
    db.execute(
        update(BudgetProposal)
        .where(
            BudgetProposal.user_id == uid,
            BudgetProposal.invalidated_at.is_(None),
            BudgetProposal.declined_at.is_(None),
            BudgetProposal.consumed_at.is_(None),
        )
        .values(invalidated_at=datetime.now(UTC))
    )


def invalidate(db: Session, uid: str):
    invalidate_confirmations(db, uid)
    invalidate_proposals(db, uid)
