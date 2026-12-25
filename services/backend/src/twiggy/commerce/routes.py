from typing import Annotated

from fastapi import APIRouter, Query

from twiggy.auth.routes import DB, Who

from . import cart, catalogue, confirmation, lifecycle, proposals
from .schemas import (
    Addition,
    Basket,
    DishView,
    Match,
    Menu,
    Preview,
    PreviewRequest,
    ProposalRequest,
    ProposalView,
    Quantity,
    Search,
    SetBudget,
)

router = APIRouter(prefix="/api", tags=["Commerce"])


@router.get("/restaurants")
def search(filters: Annotated[Search, Query()], db: DB, who: Who) -> list[Match]:
    return catalogue.search(db, who.user_id, filters)


@router.get("/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, db: DB, who: Who) -> Menu:
    return catalogue.menu(db, who.user_id, restaurant_id)


@router.get("/dishes/{dish_id}")
def detail(dish_id: str, db: DB, who: Who) -> DishView:
    return catalogue.detail(db, who.user_id, dish_id)


@router.get("/cart")
def view(db: DB, who: Who) -> Basket:
    return cart.view(db, who.user_id)


@router.post("/cart/items")
def add(data: Addition, db: DB, who: Who) -> Basket:
    return cart.mutate(
        db,
        who.user_id,
        "add",
        data.dish_id,
        data.quantity,
        expected=data.expected_cart_version,
        constraint=data.request_budget,
    )


@router.put("/cart/items/{dish_id}")
def replace_quantity(dish_id: str, data: Quantity, db: DB, who: Who) -> Basket:
    return cart.mutate(
        db,
        who.user_id,
        "set",
        dish_id,
        data.quantity,
        expected=data.expected_cart_version,
    )


@router.delete("/cart/items/{dish_id}")
def remove(dish_id: str, db: DB, who: Who) -> Basket:
    return cart.mutate(db, who.user_id, "remove", dish_id)


@router.post("/orders/preview")
def preview(db: DB, who: Who, data: PreviewRequest | None = None) -> Preview:
    return confirmation.preview(db, who.user_id, data, who.token_hash)


@router.put("/cart/budget")
def set_budget(data: SetBudget, db: DB, who: Who) -> Basket:
    return cart.set_budget(db, who.user_id, data)


@router.post("/cart/budget/proposals")
def propose(data: ProposalRequest, db: DB, who: Who) -> ProposalView:
    return proposals.create(db, who, data)


@router.get("/cart/budget/proposals/{proposal_id}")
def proposal(proposal_id: str, db: DB, who: Who) -> ProposalView:
    return proposals.get(db, who, proposal_id)


@router.get("/orders/{order_id}")
def track_order(order_id: str, db: DB, who: Who) -> lifecycle.Tracking:
    return lifecycle.owned(db, who.user_id, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: str, db: DB, who: Who) -> lifecycle.Tracking:
    return lifecycle.owned(db, who.user_id, order_id, cancel=True)
