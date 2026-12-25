from datetime import UTC, datetime
from uuid import uuid4

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from twiggy.database.models import (
    Address,
    CityReference,
    ProfileAllergen,
    User,
    UserProfile,
)

from .schemas import Credentials, Preferences, Signup, Token
from .tokens import issue

hasher = PasswordHasher(type=Type.ID)
# Keep unknown-email verification on the same Argon2 path.
dummy_hash = hasher.hash(str(uuid4()))


def authenticate(db: Session, credentials: Credentials) -> User:
    user = db.scalar(
        select(User).where(
            User.email == credentials.email.lower(), User.account_type == "regular"
        )
    )
    stored = user.password_hash if user else dummy_hash
    try:
        verified = hasher.verify(stored, credentials.password.get_secret_value())
    except (VerificationError, InvalidHashError):
        verified = False
    if not user or not verified:
        raise HTTPException(401, "Invalid email or password")
    return user


def login(db: Session, credentials: Credentials) -> Token:
    user = authenticate(db, credentials)
    token = issue(db, user.id)
    db.commit()
    return token


def set_preferences(db: Session, profile: UserProfile, data: Preferences):
    profile.city = data.city
    profile.diet = data.diet
    profile.default_budget = data.budget
    profile.declared_allergen_count = len(data.allergens)
    profile.version += 1
    db.flush()
    db.execute(
        delete(ProfileAllergen).where(ProfileAllergen.user_id == profile.user_id)
    )
    db.add_all(
        ProfileAllergen(user_id=profile.user_id, allergen=a) for a in data.allergens
    )


def read_preferences(db: Session, user_id: str) -> Preferences:
    profile = db.get(UserProfile, user_id)
    allergens = list(
        db.scalars(
            select(ProfileAllergen.allergen)
            .where(ProfileAllergen.user_id == user_id)
            .order_by(ProfileAllergen.allergen)
        )
    )
    if not profile or profile.declared_allergen_count != len(allergens):
        raise HTTPException(409, "Incomplete profile or allergen information")
    return Preferences(
        city=profile.city,
        diet=profile.diet,
        budget=profile.default_budget,
        allergens=allergens,
    )


def register(db: Session, data: Preferences) -> Token:
    uid = str(uuid4())
    user = User(id=uid, created_at=datetime.now(UTC))
    if isinstance(data, Signup):
        user.account_type = "regular"
        user.email = data.email.lower()
        user.password_hash = hasher.hash(data.password.get_secret_value())
    else:
        user.account_type = "evaluator"
        point = db.get(CityReference, data.city)
        if point is None:
            raise HTTPException(503, "City references unavailable")
    db.add(user)
    db.flush()
    profile = UserProfile(user_id=uid, version=0)
    db.add(profile)
    set_preferences(db, profile, data)
    if user.account_type == "evaluator":
        db.add(
            Address(
                id=str(uuid4()),
                user_id=uid,
                city=data.city,
                lat=point.lat,
                lng=point.lng,
                simulated=True,
                address_text=None,
                is_default=True,
                version=1,
            )
        )
    token = issue(db, uid)
    db.commit()
    return token
