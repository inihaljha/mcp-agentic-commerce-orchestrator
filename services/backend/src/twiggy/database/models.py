from datetime import datetime
from typing import Annotated, ClassVar

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    ForeignKeyConstraint,
    Index,
    UniqueConstraint,
    text,
)
from sqlalchemy import CheckConstraint as Check
from sqlalchemy import ForeignKey as FK
from sqlalchemy.orm import DeclarativeBase, Mapped
from sqlalchemy.orm import mapped_column as col


class Base(DeclarativeBase):
    type_annotation_map: ClassVar = {datetime: DateTime(timezone=True)}


Key = Annotated[str, col(primary_key=True)]
ALLERGEN = "allergen IN ('dairy','gluten','soy','peanut','tree_nut','egg','shellfish')"
COORDS = "lat BETWEEN -90 AND 90 AND lng BETWEEN -180 AND 180"


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[Key]
    name: Mapped[str]
    city: Mapped[str] = col(index=True)
    cuisine: Mapped[str] = col(index=True)
    description: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    rating: Mapped[float]
    open_hours: Mapped[str]
    is_open: Mapped[bool]
    price_band: Mapped[int]
    __table_args__ = (
        Check(COORDS),
        Check("rating BETWEEN 0 AND 5"),
        Check("price_band BETWEEN 1 AND 4"),
    )


class CityReference(Base):
    __tablename__ = "city_references"
    city: Mapped[Key]
    lat: Mapped[float]
    lng: Mapped[float]
    dataset: Mapped[str]
    __table_args__ = (Check(COORDS),)


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[Key]
    restaurant_id: Mapped[str] = col(FK("restaurants.id"), index=True)
    name: Mapped[str]
    veg_type: Mapped[str]
    jain_friendly: Mapped[bool]
    spice_level: Mapped[int]
    price: Mapped[int]
    prep_minutes: Mapped[int]
    rating: Mapped[float]
    # NULL means unknown. Zero is an explicitly declared empty array.
    declared_allergen_count: Mapped[int | None]
    __table_args__ = (
        Check("veg_type IN ('veg','egg','nonveg')"),
        Check("NOT jain_friendly OR veg_type='veg'"),
        Check("price>0 AND prep_minutes>0"),
        Check("rating BETWEEN 0 AND 5"),
        Check("spice_level BETWEEN 0 AND 5"),
        Check("declared_allergen_count BETWEEN 0 AND 7"),
    )


class DishAllergen(Base):
    __tablename__ = "dish_allergens"
    dish_id: Mapped[str] = col(FK("dishes.id"), primary_key=True)
    allergen: Mapped[Key]
    __table_args__ = (Check(ALLERGEN),)


class User(Base):
    __tablename__ = "users"
    id: Mapped[Key]
    email: Mapped[str | None] = col(unique=True)
    password_hash: Mapped[str | None]
    account_type: Mapped[str]
    created_at: Mapped[datetime]
    __table_args__ = (
        Check("account_type IN ('regular','evaluator')"),
        Check(
            "account_type='evaluator' OR (email IS NOT NULL AND password_hash IS NOT NULL)"
        ),
    )


class UserProfile(Base):
    __tablename__ = "user_profiles"
    user_id: Mapped[str] = col(FK("users.id"), primary_key=True)
    diet: Mapped[str]
    city: Mapped[str]
    default_budget: Mapped[int | None]
    declared_allergen_count: Mapped[int | None]
    version: Mapped[int]
    __table_args__ = (
        Check("diet IN ('veg','jain','eggetarian','nonveg')"),
        Check("default_budget>=0"),
        Check("declared_allergen_count BETWEEN 0 AND 7"),
    )


class ProfileAllergen(Base):
    __tablename__ = "profile_allergens"
    user_id: Mapped[str] = col(FK("user_profiles.user_id"), primary_key=True)
    allergen: Mapped[Key]
    __table_args__ = (Check(ALLERGEN),)


class Address(Base):
    __tablename__ = "addresses"
    id: Mapped[Key]
    user_id: Mapped[str] = col(FK("users.id"), index=True)
    address_text: Mapped[str | None]
    city: Mapped[str]
    lat: Mapped[float]
    lng: Mapped[float]
    simulated: Mapped[bool]
    is_default: Mapped[bool]
    version: Mapped[int]
    __table_args__ = (
        Check(COORDS),
        Check("simulated = (address_text IS NULL)"),
    )


class AccessToken(Base):
    __tablename__ = "access_tokens"
    token_hash: Mapped[Key]
    user_id: Mapped[str] = col(FK("users.id"))
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]


class Cart(Base):
    __tablename__ = "carts"
    id: Mapped[Key]
    user_id: Mapped[str] = col(FK("users.id"))
    restaurant_id: Mapped[str | None] = col(FK("restaurants.id"))
    version: Mapped[int]
    request_budget: Mapped[int | None] = col(
        Check("request_budget >= 0", name="ck_cart_request_budget")
    )
    active: Mapped[bool]
    updated_at: Mapped[datetime]
    __table_args__ = (
        Index(
            "one_active_cart",
            "user_id",
            unique=True,
            postgresql_where=text("active"),
            sqlite_where=text("active"),
        ),
        Check("version>=0"),
    )


class CartItem(Base):
    __tablename__ = "cart_items"
    cart_id: Mapped[str] = col(FK("carts.id"), primary_key=True)
    dish_id: Mapped[str] = col(FK("dishes.id"), primary_key=True)
    quantity: Mapped[int]
    __table_args__ = (Check("quantity>0"),)


class BudgetProposal(Base):
    __tablename__ = "budget_proposals"
    id: Mapped[Key]
    review_id: Mapped[str] = col(unique=True)
    user_id: Mapped[str] = col(FK("users.id"), index=True)
    originating_token_hash: Mapped[str] = col(FK("access_tokens.token_hash"))
    cart_id: Mapped[str] = col(FK("carts.id"))
    base_cart_version: Mapped[int]
    profile_version: Mapped[int]
    proposed_items: Mapped[list] = col(JSON)
    proposed_total: Mapped[int]
    original_default_budget: Mapped[int | None]
    original_request_budget: Mapped[int | None]
    requested_limit: Mapped[int]
    override_scope: Mapped[str]
    snapshot_hash: Mapped[str]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    applied_at: Mapped[datetime | None]
    applied_cart_version: Mapped[int | None]
    applied_snapshot_hash: Mapped[str | None]
    override_expires_at: Mapped[datetime | None]
    invalidated_at: Mapped[datetime | None]
    consumed_at: Mapped[datetime | None]
    declined_at: Mapped[datetime | None]
    __table_args__ = (
        Check("override_scope IN ('PROFILE_LIMIT','REQUEST_LIMIT','BOTH_LIMITS')"),
        Index(
            "uq_budget_proposals_binding", "id", "user_id", "snapshot_hash", unique=True
        ),
        Check("proposed_total>0 AND proposed_total=requested_limit"),
        Check("base_cart_version>=0 AND expires_at>created_at"),
        Index(
            "one_open_budget_proposal",
            "cart_id",
            unique=True,
            sqlite_where=text(
                "invalidated_at IS NULL AND consumed_at IS NULL AND declined_at IS NULL AND applied_at IS NULL"
            ),
            postgresql_where=text(
                "invalidated_at IS NULL AND consumed_at IS NULL AND declined_at IS NULL AND applied_at IS NULL"
            ),
        ),
    )


class HumanSession(Base):
    __tablename__ = "human_sessions"
    session_hash: Mapped[Key]
    user_id: Mapped[str] = col(FK("users.id"), index=True)
    csrf_hash: Mapped[str]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("session_hash", "user_id"),
        Check("expires_at > created_at"),
    )


class Authenticator(Base):
    __tablename__ = "authenticators"
    credential_id: Mapped[Key]
    user_id: Mapped[str] = col(FK("users.id"), index=True)
    public_key: Mapped[bytes]
    sign_count: Mapped[int] = col(BigInteger)
    created_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    __table_args__ = (
        UniqueConstraint("credential_id", "user_id"),
        Check("sign_count BETWEEN 0 AND 4294967295"),
    )


class AuthorizationChallenge(Base):
    __tablename__ = "authorization_challenges"
    challenge_hash: Mapped[Key]
    session_hash: Mapped[str]
    user_id: Mapped[str]
    purpose: Mapped[str]
    target_id: Mapped[str | None]
    snapshot_hash: Mapped[str | None]
    origin: Mapped[str]
    rp_id: Mapped[str]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    invalidated_at: Mapped[datetime | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_hash", "user_id"],
            ["human_sessions.session_hash", "human_sessions.user_id"],
        ),
        UniqueConstraint(
            "challenge_hash", "user_id", "purpose", "target_id", "snapshot_hash"
        ),
        Check("expires_at > created_at"),
        Check(
            "(purpose='ENROLL' AND target_id IS NULL AND snapshot_hash IS NULL) OR "
            "(purpose IN ('BUDGET_OVERRIDE','CHECKOUT','HIGH_VALUE') AND target_id IS NOT NULL AND snapshot_hash IS NOT NULL)"
        ),
    )


class AuthorizationEvent(Base):
    __tablename__ = "authorization_events"
    id: Mapped[Key]
    challenge_hash: Mapped[str] = col(unique=True)
    user_id: Mapped[str]
    credential_id: Mapped[str]
    assertion_hash: Mapped[str] = col(unique=True)
    purpose: Mapped[str]
    target_id: Mapped[str]
    confirmation_token_hash: Mapped[str | None]
    proposal_id: Mapped[str | None]
    snapshot_hash: Mapped[str]
    created_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    consumed_at: Mapped[datetime | None]
    __table_args__ = (
        ForeignKeyConstraint(
            ["challenge_hash", "user_id", "purpose", "target_id", "snapshot_hash"],
            [
                "authorization_challenges." + key
                for key in (
                    "challenge_hash",
                    "user_id",
                    "purpose",
                    "target_id",
                    "snapshot_hash",
                )
            ],
        ),
        ForeignKeyConstraint(
            ["credential_id", "user_id"],
            ["authenticators.credential_id", "authenticators.user_id"],
        ),
        ForeignKeyConstraint(
            ["confirmation_token_hash", "user_id", "snapshot_hash"],
            [
                "order_confirmations.token_hash",
                "order_confirmations.user_id",
                "order_confirmations.snapshot_hash",
            ],
        ),
        ForeignKeyConstraint(
            ["proposal_id", "user_id", "snapshot_hash"],
            [
                "budget_proposals.id",
                "budget_proposals.user_id",
                "budget_proposals.snapshot_hash",
            ],
        ),
        UniqueConstraint("purpose", "target_id"),
        Check("expires_at > created_at"),
        Check(
            "(purpose='BUDGET_OVERRIDE' AND proposal_id IS NOT NULL AND target_id=proposal_id AND confirmation_token_hash IS NULL) OR "
            "(purpose IN ('CHECKOUT','HIGH_VALUE') AND confirmation_token_hash IS NOT NULL AND target_id=confirmation_token_hash AND proposal_id IS NULL)"
        ),
    )


class OrderConfirmation(Base):
    __tablename__ = "order_confirmations"
    token_hash: Mapped[Key]
    user_id: Mapped[str] = col(FK("users.id"))
    cart_id: Mapped[str] = col(FK("carts.id"), index=True)
    cart_version: Mapped[int]
    snapshot_hash: Mapped[str]
    expires_at: Mapped[datetime]
    consumed_at: Mapped[datetime | None]
    invalidated_at: Mapped[datetime | None]
    review_id: Mapped[str | None]
    originating_token_hash: Mapped[str | None] = col(FK("access_tokens.token_hash"))
    proposal_id: Mapped[str | None] = col(FK("budget_proposals.id"))
    created_at: Mapped[datetime | None]
    approval_stage: Mapped[int]
    __table_args__ = (
        Index(
            "uq_order_confirmations_binding",
            "token_hash",
            "user_id",
            "snapshot_hash",
            unique=True,
        ),
        Check("approval_stage IN (1,2)"),
        Index("uq_confirmation_review", "review_id", unique=True),
    )


STATES = "status IN ('PLACED','ACCEPTED','PREPARING','OUT_FOR_DELIVERY','DELIVERED','CANCELLED')"


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[Key]
    user_id: Mapped[str] = col(FK("users.id"), index=True)
    cart_id: Mapped[str] = col(FK("carts.id"), unique=True)
    restaurant_id: Mapped[str] = col(FK("restaurants.id"))
    status: Mapped[str]
    total: Mapped[int]
    address_snapshot: Mapped[dict] = col(JSON)
    eta_minutes: Mapped[int]
    created_at: Mapped[datetime]
    confirmation_token_hash: Mapped[str | None] = col(
        FK("order_confirmations.token_hash")
    )
    snapshot_hash: Mapped[str | None]
    restaurant_snapshot: Mapped[dict | None] = col(JSON(none_as_null=True))
    budget_snapshot: Mapped[dict | None] = col(JSON(none_as_null=True))
    next_transition_at: Mapped[datetime | None] = col(index=True)
    __table_args__ = (
        Check(STATES),
        Check("total>0 AND eta_minutes>0"),
        Index("uq_order_confirmation", "confirmation_token_hash", unique=True),
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    order_id: Mapped[str] = col(FK("orders.id"), primary_key=True)
    dish_id: Mapped[str] = col(FK("dishes.id"), primary_key=True)
    dish_snapshot: Mapped[dict | None] = col(JSON(none_as_null=True))
    dish_name: Mapped[str]
    unit_price: Mapped[int]
    quantity: Mapped[int]
    __table_args__ = (Check("quantity>0 AND unit_price>0"),)


class OrderEvent(Base):
    __tablename__ = "order_events"
    id: Mapped[Key]
    order_id: Mapped[str] = col(FK("orders.id"), index=True)
    status: Mapped[str]
    occurred_at: Mapped[datetime]
    __table_args__ = (
        Check(STATES),
        Index("uq_order_event_status", "order_id", "status", unique=True),
    )


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[Key]
    user_id: Mapped[str] = col(FK("users.id"), index=True)
    created_at: Mapped[datetime]
    updated_at: Mapped[datetime]


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[Key]
    conversation_id: Mapped[str] = col(FK("conversations.id"), index=True)
    role: Mapped[str]
    content: Mapped[str]
    created_at: Mapped[datetime]


class ToolCall(Base):
    __tablename__ = "tool_calls"
    id: Mapped[Key]
    conversation_id: Mapped[str] = col(FK("conversations.id"), index=True)
    tool_name: Mapped[str]
    redacted_input: Mapped[dict] = col(JSON)
    redacted_output: Mapped[dict] = col(JSON)
    duration_ms: Mapped[int]
    created_at: Mapped[datetime]
