"""Order history, owner operations and durable scheduled transitions."""

import os
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from twiggy.database.models import Order, OrderEvent

State = Literal[
    "PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"
]
# Fraction of the original ETA spent in each nonterminal status.
STEPS = {
    "PLACED": ("ACCEPTED", 10),
    "ACCEPTED": ("PREPARING", 10),
    "PREPARING": ("OUT_FOR_DELIVERY", 50),
    "OUT_FOR_DELIVERY": ("DELIVERED", 30),
}


class Event(BaseModel):
    status: State
    occurred_at: datetime


class Tracking(BaseModel):
    order_id: str
    status: State
    eta_minutes: int
    next_transition_at: datetime | None
    events: list[Event]


def now() -> datetime:
    return datetime.now(UTC)


def utc(t: datetime) -> datetime:
    return t.astimezone(UTC) if t.tzinfo else t.replace(tzinfo=UTC)


def speed() -> int:
    factor = int(os.getenv("TWIGGY_SIM_SPEED", "1"))
    if not 1 <= factor <= 3600:
        raise ValueError("TWIGGY_SIM_SPEED must be between 1 and 3600")
    return factor


def schedule(order: Order, start: datetime, factor: int) -> datetime | None:
    if order.status not in STEPS:
        return None
    return utc(start) + timedelta(
        minutes=order.eta_minutes * STEPS[order.status][1] / (100 * factor)
    )


def begin_write(db: Session):
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def record(db: Session, order: Order, status: str, at: datetime, factor: int):
    db.add(
        OrderEvent(id=str(uuid4()), order_id=order.id, status=status, occurred_at=at)
    )
    order.status = status
    order.next_transition_at = schedule(order, at, factor)


def reconcile(db: Session, order: Order, at: datetime, factor: int):
    if order.status not in STEPS:
        return
    if order.next_transition_at is None:
        # Recover unscheduled legacy rows from the last persisted event.
        start = db.scalar(
            select(OrderEvent.occurred_at).where(
                OrderEvent.order_id == order.id, OrderEvent.status == order.status
            )
        )
        order.next_transition_at = schedule(order, start or order.created_at, factor)
    while order.next_transition_at is not None and utc(order.next_transition_at) <= at:
        due = utc(order.next_transition_at)
        record(db, order, STEPS[order.status][0], due, factor)


def view(db: Session, order: Order) -> Tracking:
    rows = db.scalars(
        select(OrderEvent)
        .where(OrderEvent.order_id == order.id)
        .order_by(OrderEvent.occurred_at, OrderEvent.status == "CANCELLED")
    )
    return Tracking(
        order_id=order.id,
        status=order.status,
        eta_minutes=order.eta_minutes,
        next_transition_at=utc(order.next_transition_at)
        if order.next_transition_at
        else None,
        events=[Event(status=e.status, occurred_at=utc(e.occurred_at)) for e in rows],
    )


def owned(db: Session, uid: str, order_id: str, *, cancel: bool = False) -> Tracking:
    factor = speed()
    with db.begin():
        begin_write(db)
        order = db.scalar(
            select(Order)
            .where(Order.id == order_id, Order.user_id == uid)
            .with_for_update()
        )
        if not order:
            raise HTTPException(404, "Order not found")
        at = now()
        reconcile(db, order, at, factor)
        if cancel and order.status in ("PLACED", "ACCEPTED"):
            record(db, order, "CANCELLED", at, factor)
        result = view(db, order)
    # Raise only after committing any overdue events. Repeat cancellation is idempotent.
    if cancel and result.status != "CANCELLED":
        raise HTTPException(409, "Cancellation window closed")
    return result


BATCH_SIZE = 50


def tick(engine: Engine, *, batch_size: int = BATCH_SIZE) -> int:
    """Claim due rows in a stable order. Only order rows are locked before event inserts."""
    if batch_size < 1:
        raise ValueError("Positive batch size required")
    factor = speed()
    with Session(engine) as db, db.begin():
        begin_write(db)
        at = now()
        orders = db.scalars(
            select(Order)
            .where(
                Order.status.in_(STEPS.keys()),
                or_(Order.next_transition_at <= at, Order.next_transition_at.is_(None)),
            )
            .order_by(Order.id)
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        ).all()
        for order in orders:
            reconcile(db, order, at, factor)
        return len(orders)
