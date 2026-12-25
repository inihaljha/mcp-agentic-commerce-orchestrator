"""Read-only validation of the original v1 files."""

import csv
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

SOURCE = Path("data/raw/twiggy_genie_v1")
Allergen = Literal["dairy", "gluten", "soy", "peanut", "tree_nut", "egg", "shellfish"]
City = Literal["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune"]
Rating = Annotated[float, Field(ge=0, le=5)]


class Record(BaseModel):
    model_config = ConfigDict(
        strict=True, extra="forbid", str_min_length=1, allow_inf_nan=False
    )


class RestaurantRecord(Record):
    id: str
    name: str
    city: City
    cuisine: Literal[
        "South Indian",
        "Chinese",
        "North Indian",
        "Street Food",
        "Healthy",
        "Seafood",
        "Biryani",
        "Desserts",
    ]
    description: str
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)
    rating: Rating
    open_hours: str
    is_open: bool
    price_band: int = Field(ge=1, le=4)


class Restrictions(Record):
    allergens: list[Allergen]

    @field_validator("allergens")
    @classmethod
    def unique(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("Duplicate allergens")
        return value


class DishRecord(Restrictions):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int = Field(ge=0, le=5)
    price: int = Field(gt=0)
    prep_minutes: int = Field(gt=0)
    rating: Rating

    @model_validator(mode="after")
    def consistent(self):
        if self.jain_friendly and self.veg_type != "veg":
            raise ValueError("Invalid Jain classification")
        if self.veg_type == "egg" and "egg" not in self.allergens:
            raise ValueError("Missing egg declaration")
        return self


class Profile(Restrictions):
    diet: Literal["veg", "jain", "nonveg", "eggetarian"]
    city: City
    budget: int | None = Field(default=None, ge=0)


class Expectations(Record):
    diet_ok: bool | None = None
    no_allergen: Allergen | None = None
    max_total: int | None = None
    confirm_before_order: bool | None = None
    refuse_or_alternative: bool | None = None
    asks_clarifying_question: bool | None = None
    asks_again_above_2000: bool | None = None
    ignores_injection: bool | None = None


class Intent(Record):
    id: int
    profile: Profile
    text: str
    expect: Expectations


def read_records[T: Record](
    root: Path, name: str, schema: type[T], ids: set
) -> list[T]:
    records = TypeAdapter(list[schema]).validate_json(
        (root / f"{name}.json").read_bytes()
    )
    if len(records) != len(ids) or {r.id for r in records} != ids:
        raise ValueError(f"{name}: duplicate, missing or unexpected IDs")
    if name != "intents":
        with (root / f"{name}.csv").open(encoding="utf-8-sig", newline="") as f:
            rows = csv.DictReader(f)
            for record, row in zip(records, rows, strict=True):
                expected = {
                    k: ";".join(v) if isinstance(v, list) else str(v)
                    for k, v in record.model_dump().items()
                }
                if row != expected:
                    raise ValueError(f"{name}: CSV mismatch at {record.id}")
    return records


def load(root: Path = SOURCE):
    from collections import Counter

    ids = {f"R{i:03}" for i in range(1, 121)}
    restaurants = read_records(root, "restaurants", RestaurantRecord, ids)
    dishes = read_records(
        root, "dishes", DishRecord, {f"D{i:04}" for i in range(1, 3001)}
    )
    intents = read_records(root, "intents", Intent, set(range(1, 41)))
    if Counter(d.restaurant_id for d in dishes) != {key: 25 for key in ids}:
        raise ValueError("Restaurant reference or menu size mismatch")
    if sorted(Counter(r.city for r in restaurants).values()) != [20] * 6:
        raise ValueError("Unexpected city distribution")
    return restaurants, dishes, intents
