import hashlib
import json
import re
import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.auth.schemas import AddressView
from twiggy.auth.service import read_preferences
from twiggy.auth.tokens import digest
from twiggy.database.models import OrderConfirmation, UserProfile

from . import budget
from .cart import active, summarize
from .catalogue import destination, eta, restaurant_for
from .schemas import Preview, PreviewRequest
from .state import invalidate_confirmations, lock_user

LIFETIME = timedelta(minutes=5)
SECOND_APPROVAL_THRESHOLD = 2000


def snapshot(db: Session, profile: UserProfile):
    uid = profile.user_id
    cart = summarize(db, active(db, uid))
    if not cart.items or cart.blocked_reason:
        raise HTTPException(409, cart.blocked_reason or "Cart empty")
    address = destination(db, uid)
    if not address:
        raise HTTPException(409, "Delivery address required")
    dest = AddressView.model_validate(address, from_attributes=True)
    restaurant = restaurant_for(db, cart.restaurant_id)
    minutes = eta(
        restaurant, address, max(line.dish.prep_minutes for line in cart.items)
    )
    state = {
        "user": uid,
        "profile_version": profile.version,
        "preferences": read_preferences(db, uid).model_dump(),
        "cart": cart.model_dump(),
        "destination": dest.model_dump(),
        "eta": minutes,
        "restaurant": restaurant.name,
    }
    canonical = json.dumps(state, sort_keys=True, separators=(",", ":")).encode()
    return cart, dest, minutes, hashlib.sha256(canonical).hexdigest()


def preview(db: Session, uid: str, data: PreviewRequest | None, bearer: str) -> Preview:
    with db.begin():
        profile = lock_user(db, uid)
        data = data or PreviewRequest()
        basket = active(db, uid, create=data.request_budget is not None)
        budget.check_version(basket, data.expected_cart_version)
        tightened = budget.tighten(db, basket, data.request_budget)
        try:
            cart, dest, minutes, fingerprint = snapshot(db, profile)
        except HTTPException as exc:
            if not tightened:
                raise
            failure = exc
        else:
            return _issue(db, uid, cart, dest, minutes, fingerprint, bearer)
    raise failure


def _issue(db, uid, cart, dest, minutes, fingerprint, bearer) -> Preview:
    invalidate_confirmations(db, uid)
    review = secrets.token_urlsafe(24)
    raw = secrets.token_urlsafe(32)
    expires = datetime.now(UTC) + LIFETIME
    db.add(
        OrderConfirmation(
            token_hash=digest(raw),
            review_id=review,
            originating_token_hash=bearer,
            created_at=datetime.now(UTC),
            user_id=uid,
            cart_id=cart.id,
            cart_version=cart.version,
            snapshot_hash=fingerprint,
            expires_at=expires,
            approval_stage=1,
        )
    )
    return Preview(
        cart=cart,
        destination=dest,
        eta_minutes=minutes,
        confirmation_id=raw,
        review_id=review,
        expires_at=expires,
        requires_second_confirmation=cart.total > SECOND_APPROVAL_THRESHOLD,
    )


def validate_confirmation(db: Session, uid: str, raw: str) -> OrderConfirmation:
    """Check under the caller's transaction. No approval, consumption or order creation."""

    profile = lock_user(db, uid)
    invalid = HTTPException(409, "Invalid or expired confirmation")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", raw):
        raise invalid
    record = db.scalar(
        select(OrderConfirmation)
        .where(
            OrderConfirmation.token_hash == digest(raw),
            OrderConfirmation.user_id == uid,
            OrderConfirmation.invalidated_at.is_(None),
            OrderConfirmation.consumed_at.is_(None),
            OrderConfirmation.expires_at > datetime.now(UTC),
            OrderConfirmation.approval_stage == 1,
        )
        .with_for_update()
    )
    if not record:
        raise invalid
    cart, _, _, fingerprint = snapshot(db, profile)
    if (
        record.cart_id != cart.id
        or record.cart_version != cart.version
        or record.snapshot_hash != fingerprint
    ):
        raise invalid
    return record
