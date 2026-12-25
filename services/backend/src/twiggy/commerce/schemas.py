from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from twiggy.auth.schemas import AddressView, Money
from twiggy.ingestion.validate import Allergen, City, Record


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    city: City | None = None
    cuisine: str | None = Field(None, min_length=1, max_length=100)
    vegetarian: bool = False
    price_band: int | None = Field(None, ge=1, le=3)
    max_price: int | None = Field(None, ge=0)
    min_rating: float = Field(0, ge=0, le=5)
    max_eta_minutes: int | None = Field(None, ge=0)


class RestaurantView(Record):
    id: str
    name: str
    city: City
    cuisine: str
    price_band: int
    rating: float
    is_open: bool
    open_hours: str


class Match(RestaurantView):
    min_price: int
    eta_minutes: int | None


class DishView(Record):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[Allergen] | None
    price: int
    prep_minutes: int
    rating: float
    blocked_reason: str | None


class Menu(Record):
    restaurant: RestaurantView
    dishes: list[DishView]


Version = Annotated[int, Field(ge=0, le=2147483647)]
Scope = Literal["PROFILE_LIMIT", "REQUEST_LIMIT", "BOTH_LIMITS"]


class BudgetConstraint(Record):
    amount: Money
    comparison: Literal["LT", "LTE"]

    @model_validator(mode="after")
    def possible(self):
        if self.comparison == "LT" and self.amount == 0:
            raise ValueError("No valid total under zero")
        return self

    @property
    def maximum(self) -> int:
        return self.amount - int(self.comparison == "LT")


class SetBudget(Record):
    request_budget: BudgetConstraint
    expected_cart_version: Version


class ProposedItem(Record):
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")
    quantity: int = Field(gt=0, le=2147483647)


class ProposalRequest(Record):
    proposed_items: list[ProposedItem] | None = Field(
        default=None, min_length=1, max_length=25
    )
    requested_limit: Money
    requested_scope: Scope
    expected_cart_version: Version

    @model_validator(mode="after")
    def unique(self):
        if self.proposed_items and len({i.dish_id for i in self.proposed_items}) != len(
            self.proposed_items
        ):
            raise ValueError("Duplicate dish")
        return self


class ProposalView(Record):
    proposal_id: str
    review_id: str
    base_cart_version: Version
    proposed_items: list[ProposedItem]
    proposed_total: Money
    proposed_limit: Money
    requested_scope: Scope
    status: Literal["PENDING", "EXPIRED", "INVALIDATED"]
    expires_at: datetime


class Quantity(Record):
    expected_cart_version: Version | None = None
    quantity: int = Field(gt=0, le=2147483647)


class Addition(Quantity):
    request_budget: BudgetConstraint | None = None
    dish_id: str = Field(pattern=r"^D[0-9]{4}$")


class Line(Record):
    dish: DishView
    quantity: int
    subtotal: int


class Basket(Record):
    id: str
    version: int
    restaurant_id: str | None
    items: list[Line]
    total: int
    budget: int | None
    default_budget: Money | None
    request_budget: Money | None
    effective_budget: Money | None
    blocked_reason: str | None


class Preview(Record):
    cart: Basket
    destination: AddressView
    eta_minutes: int
    review_id: str
    confirmation_id: str
    expires_at: datetime
    requires_second_confirmation: bool


class PreviewRequest(Record):
    request_budget: BudgetConstraint | None = None
    expected_cart_version: Version | None = None
