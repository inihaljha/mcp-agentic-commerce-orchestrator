from datetime import UTC, datetime
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from twiggy.commerce.state import invalidate, lock_user
from twiggy.database.models import AccessToken, Address, User, UserProfile

from . import service
from .schemas import (
    AddressView,
    Credentials,
    Destination,
    Evaluator,
    Preferences,
    Signup,
    Token,
)
from .tokens import Identity


def session(request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db


def identity(request: Request) -> Identity:
    return request.state.identity


DB = Annotated[Session, Depends(session)]
Who = Annotated[Identity, Depends(identity)]
router = APIRouter(prefix="/api")


@router.post("/auth/signup", status_code=201)
def signup(data: Signup, db: DB) -> Token:
    try:
        return service.register(db, data)
    except IntegrityError:
        db.rollback()
        if db.scalar(select(User.id).where(User.email == data.email.lower())):
            raise HTTPException(409, "Email already registered") from None
        raise


@router.post("/auth/login")
def login(data: Credentials, db: DB) -> Token:
    return service.login(db, data)


@router.post("/eval/token")
def evaluator(data: Evaluator, db: DB) -> Token:
    return service.register(db, data)


@router.post("/auth/logout", status_code=204)
def logout(db: DB, who: Who):
    db.execute(
        update(AccessToken)
        .where(AccessToken.token_hash == who.token_hash)
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()


@router.get("/profile")
def profile(db: DB, who: Who) -> Preferences:
    return service.read_preferences(db, who.user_id)


def lock_profile(db: Session, who: Identity) -> UserProfile:
    if who.account_type != "regular":
        raise HTTPException(403, "Evaluator preferences and destination are fixed")
    row = lock_user(db, who.user_id)
    invalidate(db, who.user_id)
    return row


@router.put("/profile")
def replace_profile(data: Preferences, db: DB, who: Who) -> Preferences:
    row = lock_profile(db, who)
    if "budget" not in data.model_fields_set:
        data.budget = row.default_budget
    service.set_preferences(db, row, data)
    db.commit()
    return service.read_preferences(db, who.user_id)


def owned(db: Session, who: Identity):
    return list(
        db.scalars(
            select(Address).where(Address.user_id == who.user_id).order_by(Address.id)
        )
    )


@router.get("/addresses")
def addresses(db: DB, who: Who) -> list[AddressView]:
    return [AddressView.model_validate(a, from_attributes=True) for a in owned(db, who)]


def find(items: list[Address], address_id: str) -> Address:
    for item in items:
        if item.id == address_id:
            return item
    raise HTTPException(404, "Address not found")


def save_address(
    db: Session, who: Identity, data: Destination, address_id: str | None = None
) -> AddressView:
    lock_profile(db, who)
    items = owned(db, who)
    if address_id is None:
        row = Address(id=str(uuid4()), user_id=who.user_id, simulated=False, version=0)
        db.add(row)
    else:
        row = find(items, address_id)
    if data.is_default:
        for other in items:
            if other.is_default and other != row:
                other.is_default = False
                other.version += 1
    row.is_default = data.is_default or not items or bool(row.is_default)
    row.address_text = data.address_text
    row.city = data.city
    row.lat = data.lat
    row.lng = data.lng
    row.version += 1
    db.commit()
    return AddressView.model_validate(row, from_attributes=True)


@router.post("/addresses", status_code=201)
def create_address(data: Destination, db: DB, who: Who) -> AddressView:
    return save_address(db, who, data)


@router.put("/addresses/{address_id}")
def update_address(address_id: str, data: Destination, db: DB, who: Who) -> AddressView:
    return save_address(db, who, data, address_id)


@router.delete("/addresses/{address_id}", status_code=204)
def delete_address(address_id: str, db: DB, who: Who):
    lock_profile(db, who)
    items = owned(db, who)
    row = find(items, address_id)
    items.remove(row)
    if row.is_default and items:
        items[0].is_default = True
        items[0].version += 1
    db.delete(row)
    db.commit()
