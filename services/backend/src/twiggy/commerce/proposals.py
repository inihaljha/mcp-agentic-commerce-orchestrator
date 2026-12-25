"""Non-authorizing proposals, with no approval or application path."""

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.auth.schemas import AddressView
from twiggy.auth.service import read_preferences
from twiggy.auth.tokens import Identity
from twiggy.database.models import BudgetProposal, Cart, CartItem, UserProfile

from . import budget, catalogue
from .cart import active
from .schemas import ProposalRequest, ProposalView, ProposedItem
from .state import invalidate_proposals, lock_user

LIFETIME = timedelta(minutes=5)


def now():
    return datetime.now(UTC)


def snapshot(
    db: Session,
    cart: Cart,
    profile: UserProfile,
    items: list[ProposedItem],
    scope: str,
    limit: int,
) -> tuple[int, str]:
    p = read_preferences(db, cart.user_id)
    address = catalogue.destination(db, cart.user_id)
    if not address or address.city != p.city:
        raise HTTPException(409, "Matching delivery destination required")
    first = catalogue.dish_for(db, items[0].dish_id)
    restaurant = catalogue.restaurant_for(db, first.restaurant_id)
    if cart.restaurant_id and restaurant.id != cart.restaurant_id:
        raise HTTPException(409, "Remove existing items before switching restaurants")
    # Only the budget is evaluated separately. Eligibility still uses every safety rule.
    menu = catalogue.dishes(
        db,
        {restaurant.id: restaurant},
        p.model_copy(update={"budget": None}),
        [x.dish_id for x in items],
    )
    lines = []
    total = 0
    for item in items:
        dish = menu.get(item.dish_id)
        if dish is None:
            raise HTTPException(409, "Unknown dish or multiple restaurants")
        if dish.blocked_reason:
            raise HTTPException(409, dish.blocked_reason)
        total += dish.price * item.quantity
        lines.append({"dish": dish.model_dump(), "quantity": item.quantity})
    cap = budget.effective(p.budget, cart.request_budget)
    if cap is None or total <= cap:
        raise HTTPException(409, "No budget exception required")
    if limit != total:
        raise HTTPException(409, "Requested limit must equal authoritative total")
    if scope == "BOTH_LIMITS" and any(
        v is None or v >= total for v in (p.budget, cart.request_budget)
    ):
        raise HTTPException(409, "Request only the limits exceeded")
    if budget.projected_limit(p.budget, cart.request_budget, scope, limit) != total:
        raise HTTPException(409, "Override scope leaves a conflicting limit")
    state = {
        "user": cart.user_id,
        "cart": cart.id,
        "version": cart.version,
        "profile": p.model_dump(),
        "profile_version": profile.version,
        "request_budget": cart.request_budget,
        "destination": AddressView.model_validate(
            address, from_attributes=True
        ).model_dump(),
        "items": lines,
        "scope": scope,
        "total": total,
    }
    return total, hashlib.sha256(
        json.dumps(state, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def present(row: BudgetProposal) -> ProposalView:
    expiry = (
        row.expires_at.astimezone(UTC)
        if row.expires_at.tzinfo
        else row.expires_at.replace(tzinfo=UTC)
    )
    status = "PENDING"
    if row.invalidated_at or row.applied_at or row.consumed_at or row.declined_at:
        status = "INVALIDATED"
    elif expiry <= now():
        status = "EXPIRED"
    return ProposalView(
        proposal_id=row.id,
        review_id=row.review_id,
        base_cart_version=row.base_cart_version,
        proposed_items=row.proposed_items,
        proposed_total=row.proposed_total,
        proposed_limit=row.requested_limit,
        requested_scope=row.override_scope,
        status=status,
        expires_at=expiry,
    )


def create(db: Session, who: Identity, data: ProposalRequest) -> ProposalView:
    with db.begin():
        profile = lock_user(db, who.user_id)
        cart = active(db, who.user_id, create=True)
        budget.check_version(cart, data.expected_cart_version)
        items = data.proposed_items or [
            ProposedItem.model_validate(x, from_attributes=True)
            for x in db.scalars(
                select(CartItem)
                .where(CartItem.cart_id == cart.id)
                .order_by(CartItem.dish_id)
            )
        ]
        if not items:
            raise HTTPException(409, "No proposed items")
        items = sorted(items, key=lambda x: x.dish_id)
        invalidate_proposals(db, who.user_id)
        total, fingerprint = snapshot(
            db, cart, profile, items, data.requested_scope, data.requested_limit
        )
        created = now()
        row = BudgetProposal(
            id=str(uuid4()),
            review_id=secrets.token_urlsafe(24),
            user_id=who.user_id,
            originating_token_hash=who.token_hash,
            cart_id=cart.id,
            base_cart_version=cart.version,
            profile_version=profile.version,
            proposed_items=[i.model_dump() for i in items],
            proposed_total=total,
            original_default_budget=profile.default_budget,
            original_request_budget=cart.request_budget,
            requested_limit=data.requested_limit,
            override_scope=data.requested_scope,
            snapshot_hash=fingerprint,
            created_at=created,
            expires_at=created + LIFETIME,
        )
        db.add(row)
        db.flush()
        return present(row)


def get(db: Session, who: Identity, proposal_id: str) -> ProposalView:
    with db.begin():
        profile = lock_user(db, who.user_id)
        cart = db.scalar(
            select(Cart)
            .where(Cart.user_id == who.user_id, Cart.active.is_(True))
            .with_for_update()
        )
        if cart is None:
            raise HTTPException(404, "Proposal not found")
        row = db.scalar(
            select(BudgetProposal)
            .where(
                BudgetProposal.id == proposal_id,
                BudgetProposal.user_id == who.user_id,
                BudgetProposal.originating_token_hash == who.token_hash,
                BudgetProposal.cart_id == cart.id,
            )
            .with_for_update()
        )
        if row is None:
            raise HTTPException(404, "Proposal not found")
        result = present(row)
        if result.status == "PENDING":
            try:
                _, current = snapshot(
                    db,
                    cart,
                    profile,
                    result.proposed_items,
                    row.override_scope,
                    row.requested_limit,
                )
            except HTTPException:
                current = None
            if current != row.snapshot_hash:
                row.invalidated_at = now()
        return present(row)
