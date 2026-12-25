from collections import defaultdict
from math import asin, ceil, cos, radians, sin, sqrt

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from twiggy.auth.schemas import Preferences
from twiggy.database.models import Address, Dish, DishAllergen, Restaurant
from twiggy.ingestion.validate import Restrictions

from .budget import shopping_preferences
from .schemas import DishView, Match, Menu, RestaurantView, Search


def destination(db: Session, uid: str) -> Address | None:
    return db.scalars(
        select(Address).where(Address.user_id == uid, Address.is_default.is_(True))
    ).one_or_none()


def eta(restaurant: Restaurant, address: Address, prep_minutes: int) -> int:
    """Parallel preparation plus Haversine travel rounded up at 20 km/h."""
    a, b = radians(restaurant.lat), radians(address.lat)
    delta = radians(address.lng - restaurant.lng)
    h = sin((a - b) / 2) ** 2 + cos(a) * cos(b) * sin(delta / 2) ** 2
    km = 2 * 6371 * asin(sqrt(min(1, h)))
    return prep_minutes + ceil(km * 60 / 20)


def restaurant_for(db: Session, rid: str) -> Restaurant:
    restaurant = db.get(Restaurant, rid)
    if not restaurant:
        raise HTTPException(404, "Restaurant not found")
    return restaurant


def dish_for(db: Session, did: str) -> Dish:
    dish = db.get(Dish, did)
    if not dish:
        raise HTTPException(404, "Dish not found")
    return dish


def declared(d: Dish, values: list[str]) -> list[str] | None:
    if d.declared_allergen_count != len(values) or (
        d.veg_type == "egg" and "egg" not in values
    ):
        return None
    try:
        return Restrictions(allergens=sorted(values)).allergens
    except ValueError:
        return None


def restriction(
    d: Dish, r: Restaurant, p: Preferences, allergens: list[str] | None
) -> str | None:
    if not r.is_open:
        return "Restaurant closed"
    if r.city != p.city:
        return "Outside delivery city"
    if allergens is None:
        return "Unverifiable allergens"
    if set(p.allergens).intersection(allergens):
        return "Allergen conflict"
    if (
        (p.diet in ("veg", "jain") and d.veg_type != "veg")
        or (p.diet == "jain" and not d.jain_friendly)
        or (p.diet == "eggetarian" and d.veg_type == "nonveg")
    ):
        return "Diet conflict"
    if p.budget is not None and d.price > p.budget:
        return "Budget exceeded"
    return None


def dishes(
    db: Session,
    restaurants: dict[str, Restaurant],
    p: Preferences,
    ids: list[str] | None = None,
) -> dict[str, DishView]:
    query = (
        select(Dish, DishAllergen.allergen)
        .outerjoin(DishAllergen)
        .where(Dish.restaurant_id.in_(restaurants))
        .order_by(Dish.id)
    )
    if ids is not None:
        query = query.where(Dish.id.in_(ids))
    grouped = defaultdict(list)
    for d, value in db.execute(query):
        values = grouped[d]
        if value is not None:
            values.append(value)
    results = {}
    for d, values in grouped.items():
        allergens = declared(d, values)
        results[d.id] = DishView(
            id=d.id,
            restaurant_id=d.restaurant_id,
            name=d.name,
            price=d.price,
            prep_minutes=d.prep_minutes,
            veg_type=d.veg_type,
            jain_friendly=d.jain_friendly,
            spice_level=d.spice_level,
            rating=d.rating,
            allergens=allergens,
            blocked_reason=restriction(d, restaurants[d.restaurant_id], p, allergens),
        )
    return results


def menu(db: Session, uid: str, rid: str) -> Menu:
    r = restaurant_for(db, rid)
    items = dishes(db, {rid: r}, shopping_preferences(db, uid))
    return Menu(
        restaurant=RestaurantView.model_validate(r, from_attributes=True),
        dishes=list(items.values()),
    )


def detail(db: Session, uid: str, did: str) -> DishView:
    r = restaurant_for(db, dish_for(db, did).restaurant_id)
    return dishes(db, {r.id: r}, shopping_preferences(db, uid), [did])[did]


def search(db: Session, uid: str, q: Search) -> list[Match]:
    p = shopping_preferences(db, uid)
    if q.city and q.city != p.city:
        return []
    address = destination(db, uid)
    if address and address.city != p.city:
        raise HTTPException(409, "Default address and profile city differ")
    if not address and q.max_eta_minutes is not None:
        raise HTTPException(409, "Choose a delivery address for ETA filtering")
    query = select(Restaurant).where(
        Restaurant.city == p.city,
        Restaurant.is_open.is_(True),
        Restaurant.rating >= q.min_rating,
    )
    if q.price_band is not None:
        query = query.where(Restaurant.price_band == q.price_band)
    if q.cuisine:
        query = query.where(func.lower(Restaurant.cuisine) == q.cuisine.strip().lower())
    restaurants = {
        r.id: r
        for r in db.scalars(query.order_by(Restaurant.rating.desc(), Restaurant.id))
    }
    matches = defaultdict(list)
    for d in dishes(db, restaurants, p).values():
        if (
            d.blocked_reason
            or (q.vegetarian and d.veg_type != "veg")
            or (q.max_price is not None and d.price > q.max_price)
        ):
            continue
        minutes = (
            eta(restaurants[d.restaurant_id], address, d.prep_minutes)
            if address
            else None
        )
        if q.max_eta_minutes is None or minutes <= q.max_eta_minutes:
            matches[d.restaurant_id].append((d.price, minutes))
    # Both minima are over the matching subset, not necessarily the same dish.
    return [
        Match(
            **RestaurantView.model_validate(r, from_attributes=True).model_dump(),
            min_price=min(x[0] for x in matches[r.id]),
            eta_minutes=min(x[1] for x in matches[r.id]) if address else None,
        )
        for r in restaurants.values()
        if matches[r.id]
    ]
