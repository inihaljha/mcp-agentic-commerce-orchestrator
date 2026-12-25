"""Cart spending rules. Proposals never confer authority in Phase 3.5A."""

from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.auth.schemas import Preferences
from twiggy.auth.service import read_preferences
from twiggy.database.models import Cart

from .schemas import BudgetConstraint, Scope
from .state import invalidate


def effective(default: int | None, request: int | None) -> int | None:
    return min((v for v in (default, request) if v is not None), default=None)


def projected_limit(
    default: int | None, request: int | None, scope: Scope, amount: int
) -> int | None:
    """Hypothetical only. Never used to authorize checkout or a cart mutation."""
    return effective(
        amount if scope in ("PROFILE_LIMIT", "BOTH_LIMITS") else default,
        amount if scope in ("REQUEST_LIMIT", "BOTH_LIMITS") else request,
    )


def shopping_preferences(db: Session, uid: str) -> Preferences:
    p = read_preferences(db, uid)
    cap = db.scalar(
        select(Cart.request_budget).where(Cart.user_id == uid, Cart.active.is_(True))
    )
    return p.model_copy(update={"budget": effective(p.budget, cap)})


def check_version(cart: Cart, expected: int | None):
    if expected is not None and expected != cart.version:
        raise HTTPException(409, "CART_VERSION_CONFLICT")


def changed(db: Session, cart: Cart):
    cart.version += 1
    cart.updated_at = datetime.now(UTC)
    db.flush()
    invalidate(db, cart.user_id)


def tighten(db: Session, cart: Cart, constraint: BudgetConstraint | None) -> bool:
    if constraint is None or constraint.maximum == cart.request_budget:
        return False
    if cart.request_budget is not None and constraint.maximum > cart.request_budget:
        raise HTTPException(409, "BUDGET_OVERRIDE_REQUIRED")
    cart.request_budget = constraint.maximum
    changed(db, cart)
    return True
