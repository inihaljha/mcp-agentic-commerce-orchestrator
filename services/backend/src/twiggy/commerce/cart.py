from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.auth.service import read_preferences
from twiggy.database.models import Cart, CartItem

from . import budget
from .catalogue import destination, dish_for, dishes, restaurant_for
from .schemas import Basket, BudgetConstraint, Line, SetBudget
from .state import lock_user


def active(db: Session, uid: str, *, create: bool = False) -> Cart:
    cart = db.scalars(
        select(Cart).where(Cart.user_id == uid, Cart.active.is_(True)).with_for_update()
    ).one_or_none()
    if cart is None:
        if not create:
            raise HTTPException(409, "Cart empty")
        cart = Cart(
            id=str(uuid4()),
            user_id=uid,
            active=True,
            version=0,
            updated_at=datetime.now(UTC),
        )
        db.add(cart)
        db.flush()
    return cart


def summarize(db: Session, cart: Cart) -> Basket:
    p = read_preferences(db, cart.user_id)
    rows = list(
        db.scalars(
            select(CartItem)
            .where(CartItem.cart_id == cart.id)
            .order_by(CartItem.dish_id)
        )
    )
    cap = budget.effective(p.budget, cart.request_budget)
    lines = []
    reason = None
    if rows:
        r = restaurant_for(db, cart.restaurant_id)
        menu = dishes(
            db,
            {r.id: r},
            p.model_copy(update={"budget": cap}),
            [item.dish_id for item in rows],
        )
        for item in rows:
            d = menu.get(item.dish_id)
            if d is None:
                raise HTTPException(409, "Cart and restaurant mismatch")
            reason = reason or d.blocked_reason
            lines.append(
                Line(dish=d, quantity=item.quantity, subtotal=d.price * item.quantity)
            )
        address = destination(db, cart.user_id)
        if address and address.city != r.city:
            reason = reason or "Delivery city mismatch"
    total = sum(line.subtotal for line in lines)
    if total > 2147483647 or (cap is not None and total > cap):
        reason = reason or "Budget exceeded"
    return Basket(
        id=cart.id,
        version=cart.version,
        restaurant_id=cart.restaurant_id,
        items=lines,
        total=total,
        budget=cap,
        default_budget=p.budget,
        request_budget=cart.request_budget,
        effective_budget=cap,
        blocked_reason=reason,
    )


def view(db: Session, uid: str) -> Basket:
    with db.begin():
        lock_user(db, uid)
        return summarize(db, active(db, uid, create=True))


def set_budget(db: Session, uid: str, data: SetBudget) -> Basket:
    with db.begin():
        lock_user(db, uid)
        cart = active(db, uid, create=True)
        budget.check_version(cart, data.expected_cart_version)
        budget.tighten(db, cart, data.request_budget)
        return summarize(db, cart)


def mutate(
    db: Session,
    uid: str,
    operation: Literal["add", "set", "remove"],
    did: str,
    quantity: int = 1,
    *,
    expected: int | None = None,
    constraint: BudgetConstraint | None = None,
) -> Basket:
    if type(quantity) is not int or not 1 <= quantity <= 2147483647:
        raise HTTPException(422, "Invalid quantity")
    with db.begin():
        lock_user(db, uid)
        cart = active(db, uid, create=True)
        budget.check_version(cart, expected)
        tightened = budget.tighten(db, cart, constraint)
        try:
            with db.begin_nested():
                return _edit(db, cart, operation, did, quantity)
        except HTTPException as exc:
            if not tightened:
                raise
            # Commit only the stricter cap, then report the rejected edit.
            failure = exc
    raise failure


def _edit(db: Session, cart: Cart, operation: str, did: str, quantity: int) -> Basket:
    item = db.get(CartItem, (cart.id, did), with_for_update=True)
    reducing = operation == "set" and item is not None and quantity < item.quantity
    if operation == "remove":
        if not item:
            raise HTTPException(404, "Cart item not found")
        db.delete(item)
        db.flush()
        if not db.scalar(
            select(CartItem.dish_id).where(CartItem.cart_id == cart.id).limit(1)
        ):
            cart.restaurant_id = None
    else:
        if operation == "set" and not item:
            raise HTTPException(404, "Cart item not found")
        dish = dish_for(db, did)
        if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
            raise HTTPException(
                409, "Remove existing items before switching restaurants"
            )
        cart.restaurant_id = dish.restaurant_id
        if not item:
            item = CartItem(cart_id=cart.id, dish_id=did, quantity=0)
            db.add(item)
        new_quantity = item.quantity + quantity if operation == "add" else quantity
        if new_quantity > 2147483647:
            raise HTTPException(422, "Invalid quantity")
        item.quantity = new_quantity
    budget.changed(db, cart)
    result = summarize(db, cart)
    # A stale or unsafe cart must still be possible to empty.
    if (
        result.blocked_reason
        and operation != "remove"
        and not (
            reducing
            and result.blocked_reason == "Budget exceeded"
            and all(
                line.dish.blocked_reason in (None, "Budget exceeded")
                for line in result.items
            )
        )
    ):
        raise HTTPException(409, result.blocked_reason)
    return result
