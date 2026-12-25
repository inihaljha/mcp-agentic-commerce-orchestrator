from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session
from twiggy.auth.tokens import digest
from twiggy.commerce.confirmation import validate_confirmation
from twiggy.database.models import (
    AccessToken,
    Address,
    Dish,
    DishAllergen,
    Order,
    OrderConfirmation,
    Restaurant,
)

PROFILE = {"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 4000}
ITEMS = "/api/cart/items"
PREVIEW = "/api/orders/preview"
CART = "/api/cart"
SEARCH = "/api/restaurants"


def account(client, **overrides):
    r = client.post("/api/eval/token", json={**PROFILE, **overrides})
    return {"Authorization": "Bearer " + r.json()["token"]}


def add(client, h, did="D0001", qty=1, **extra):
    return client.post(
        ITEMS, headers=h, json={"dish_id": did, "quantity": qty, **extra}
    )


def uid(client, h):
    with Session(client.app.state.engine) as db:
        return db.get(AccessToken, digest(h["Authorization"].split()[1])).user_id


def verify(client, h, token):
    owner = uid(client, h)
    with Session(client.app.state.engine) as db, db.begin():
        return validate_confirmation(db, owner, token).cart_version


def issue(client, h):
    r = client.post(PREVIEW, headers=h)
    assert r.status_code == 200, r.text
    return r.json()["confirmation_id"]


def test_rest_price_bands(client):
    headers = account(client, diet="nonveg")
    for band in (1, 2, 3):
        result = client.get(SEARCH, headers=headers, params={"price_band": band})
        assert result.status_code == 200
        assert all(row["price_band"] == band for row in result.json())
    for invalid in (0, 4):
        result = client.get(SEARCH, headers=headers, params={"price_band": invalid})
        assert result.status_code == 422


def test_discovery(client):
    h = account(client, diet="nonveg")

    def results(**params):
        response = client.get(SEARCH, headers=h, params=params)
        assert response.status_code == 200, response.text
        return {r["id"]: r for r in response.json()}

    all_rows = results()
    assert len(all_rows) == 18 and "R013" not in all_rows and "R091" not in all_rows
    assert all(r["city"] == "Bengaluru" and r["is_open"] for r in all_rows.values())
    assert results(city="Delhi") == {}
    rows = results(
        city="Bengaluru",
        cuisine="south indian",
        vegetarian=True,
        price_band=2,
        min_rating=4.7,
        max_price=343,
        max_eta_minutes=38,
    )
    assert rows["R001"]["eta_minutes"] == 38
    assert all(
        r["price_band"] == 2 and r["cuisine"] == "South Indian" and r["rating"] >= 4.7
        for r in rows.values()
    )
    assert "R001" not in results(max_eta_minutes=37)
    assert "R001" not in results(max_price=227)
    assert "R001" not in results(max_price=228, max_eta_minutes=38)
    assert client.get(SEARCH, headers=h, params={"min_rating": 6}).status_code == 422
    assert client.get(SEARCH, headers=account(client, budget=0)).json() == []


def test_menu(client):
    h = account(client, allergens=["tree_nut"])
    menu = client.get(SEARCH + "/R001/menu", headers=h).json()
    assert len(menu["dishes"]) == 25
    first = menu["dishes"][0]
    assert first["id"] == "D0001" and first["price"] == 343 and first["allergens"] == []
    detail = client.get("/api/dishes/D0003", headers=h).json()
    assert (
        detail["allergens"] == ["gluten", "tree_nut"]
        and detail["blocked_reason"] == "Allergen conflict"
    )
    assert (
        "description"
        not in client.get(SEARCH + "/R007/menu", headers=h).json()["restaurant"]
    )
    assert client.get(SEARCH + "/R999/menu", headers=h).status_code == 404
    assert client.get("/api/dishes/D9999", headers=h).status_code == 404


def test_cart(client):
    a, b = account(client), account(client)
    empty = client.get(CART, headers=a).json()
    assert empty["version"] == 0 and empty["items"] == []
    assert add(client, a).json()["version"] == 1
    two = add(client, a).json()
    assert two["version"] == 2 and two["total"] == 686
    other = client.get(CART, headers=b).json()
    assert other["id"] != two["id"] and other["total"] == 0
    assert client.delete(ITEMS + "/D0001", headers=b).status_code == 404
    assert add(client, a, "D0151").status_code == 409
    assert client.get(CART, headers=a).json() == two
    changed = client.put(ITEMS + "/D0001", headers=a, json={"quantity": 3}).json()
    assert changed["total"] == 1029 and changed["version"] == 3
    cleared = client.delete(ITEMS + "/D0001", headers=a).json()
    assert cleared["version"] == 4 and cleared["restaurant_id"] is None
    assert add(client, a, "D0151").json()["restaurant_id"] == "R007"


@pytest.mark.parametrize(
    ("opts", "did", "reason"),
    [
        ({}, "D0002", "Diet conflict"),
        ({"diet": "jain"}, "D0001", "Diet conflict"),
        ({"diet": "eggetarian"}, "D0002", "Diet conflict"),
        ({"allergens": ["peanut"]}, "D0010", "Allergen conflict"),
        ({"budget": 342}, "D0001", "Budget exceeded"),
        ({}, "D0301", "Restaurant closed"),
        ({}, "D0026", "Outside delivery city"),
    ],
)
def test_policy(client, opts, did, reason):
    h = account(client, **opts)
    r = add(client, h, did)
    assert r.status_code == 409 and r.json()["detail"] == reason
    assert client.get(CART, headers=h).json()["version"] == 0


@pytest.mark.parametrize(
    "extra",
    [
        {"price": 1},
        {"total": 0},
        {"user_id": "foreign"},
        {"profile": PROFILE},
        {"quantity": 0},
        {"quantity": -1},
        {"quantity": True},
        {"quantity": 1.5},
    ],
)
def test_tamper(client, extra):
    h = account(client)
    assert add(client, h, **extra).status_code == 422
    assert client.post(PREVIEW, headers=h, json=extra).status_code == 422


@pytest.mark.parametrize("damage", ["missing", "partial", "unexpected"])
def test_unknown_allergens(client, damage):
    h = account(client)
    with client.app.state.engine.begin() as db:
        if damage == "missing":
            db.execute(
                update(Dish)
                .where(Dish.id == "D0003")
                .values(declared_allergen_count=None)
            )
        elif damage == "partial":
            db.execute(
                delete(DishAllergen).where(
                    DishAllergen.dish_id == "D0003", DishAllergen.allergen == "gluten"
                )
            )
        else:
            db.exec_driver_sql("PRAGMA ignore_check_constraints=ON")
            db.execute(
                update(DishAllergen)
                .where(
                    DishAllergen.dish_id == "D0003", DishAllergen.allergen == "gluten"
                )
                .values(allergen="unknown")
            )
            db.exec_driver_sql("PRAGMA ignore_check_constraints=OFF")
    assert client.get("/api/dishes/D0003", headers=h).json()["allergens"] is None
    assert add(client, h, "D0003").json()["detail"] == "Unverifiable allergens"


def test_rollback(client):
    h = account(client, budget=343)
    assert client.post(PREVIEW, headers=h).status_code == 409
    assert add(client, h).status_code == 200
    token = issue(client, h)
    assert add(client, h, "D0005").status_code == 409
    assert (
        client.put(ITEMS + "/D0001", headers=h, json={"quantity": 2}).status_code == 409
    )
    assert verify(client, h, token) == 1
    assert add(client, h, "D9999").status_code == 404


def test_preview(client):
    a, b = account(client), account(client)
    add(client, a, qty=6)
    add(client, a, "D0005")
    data = client.post(PREVIEW, headers=a).json()
    assert data["eta_minutes"] == 58 and data["cart"]["total"] == 2344
    assert data["destination"]["simulated"] and data["requires_second_confirmation"]
    assert (
        280
        < (
            datetime.fromisoformat(data["expires_at"]) - datetime.now(UTC)
        ).total_seconds()
        <= 300
    )
    raw = data["confirmation_id"]
    assert verify(client, a, raw) == 2
    with pytest.raises(HTTPException):
        verify(client, b, raw)
    with Session(client.app.state.engine) as db:
        assert db.get(OrderConfirmation, raw) is None
        assert db.get(OrderConfirmation, digest(raw)).approval_stage == 1
        assert db.scalar(select(Order)) is None
    new = issue(client, a)
    assert new != raw
    with pytest.raises(HTTPException):
        verify(client, a, raw)
    client.delete(ITEMS + "/D0005", headers=a)
    add(client, a, "D0005")
    with pytest.raises(HTTPException):
        verify(client, a, new)


@pytest.mark.parametrize(
    "change", ["price", "expiry", "consumed", "closed", "address", "allergens"]
)
def test_revalidate(client, change):
    h = account(client)
    add(client, h)
    raw = issue(client, h)
    with client.app.state.engine.begin() as db:
        db.execute(
            {
                "price": update(Dish).where(Dish.id == "D0001").values(price=344),
                "expiry": update(OrderConfirmation).values(
                    expires_at=datetime.now(UTC) - timedelta(seconds=1)
                ),
                "consumed": update(OrderConfirmation).values(
                    consumed_at=datetime.now(UTC)
                ),
                "closed": update(Restaurant)
                .where(Restaurant.id == "R001")
                .values(is_open=False),
                "address": update(Address).values(lat=12.96),
                "allergens": update(Dish)
                .where(Dish.id == "D0001")
                .values(declared_allergen_count=None),
            }[change]
        )
    with pytest.raises(HTTPException):
        verify(client, h, raw)
    if change in ("closed", "allergens"):
        assert client.post(PREVIEW, headers=h).status_code == 409
        assert client.delete(ITEMS + "/D0001", headers=h).status_code == 200


def test_regular_destination_profile(client):
    creds = {**PROFILE, "email": "test@example.org", "password": "long test passphrase"}
    h = {
        "Authorization": "Bearer "
        + client.post("/api/auth/signup", json=creds).json()["token"]
    }
    add(client, h)
    assert client.post(PREVIEW, headers=h).status_code == 409
    addr = {
        "city": "Bengaluru",
        "lat": 13.04221,
        "lng": 77.61355,
        "address_text": "Test destination",
    }
    aid = client.post("/api/addresses", headers=h, json=addr).json()["id"]
    result = client.post(PREVIEW, headers=h).json()
    assert result["eta_minutes"] == 10 and not result["requires_second_confirmation"]
    assert (
        client.put(
            "/api/addresses/" + aid, json={**addr, "lat": 13.04}, headers=h
        ).status_code
        == 200
    )
    with pytest.raises(HTTPException):
        verify(client, h, result["confirmation_id"])
    token = issue(client, h)
    assert (
        client.put(
            "/api/profile", json={**PROFILE, "diet": "jain"}, headers=h
        ).status_code
        == 200
    )
    with pytest.raises(HTTPException):
        verify(client, h, token)
    assert add(client, h, "D0005").status_code == 409
    assert client.post(PREVIEW, headers=h).status_code == 409
    assert client.delete(ITEMS + "/D0001", headers=h).status_code == 200


def test_concurrent_add(client):
    h = account(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: add(client, h), range(2)))
    assert all(r.status_code == 200 for r in results)
    assert client.get(CART, headers=h).json()["total"] == 686


@pytest.mark.parametrize(
    ("price", "required"), [(1999, False), (2000, False), (2001, True)]
)
def test_approval_boundary(client, price, required):
    # Simulate a price revision only in the disposable test database.
    with client.app.state.engine.begin() as db:
        db.execute(update(Dish).where(Dish.id == "D0001").values(price=price))
    h = account(client, budget=price)
    assert add(client, h).status_code == 200
    assert (
        client.post(PREVIEW, headers=h).json()["requires_second_confirmation"]
        is required
    )


def test_egg_compatibility(client):
    assert add(client, account(client), "D0159").json()["detail"] == "Diet conflict"
    h = account(client, diet="eggetarian")
    assert add(client, h, "D0159").status_code == 200
    allergic = account(client, diet="eggetarian", allergens=["egg"])
    assert add(client, allergic, "D0159").json()["detail"] == "Allergen conflict"
    with client.app.state.engine.begin() as db:
        db.execute(
            update(DishAllergen)
            .where(DishAllergen.dish_id == "D0159", DishAllergen.allergen == "egg")
            .values(allergen="soy")
        )
    assert client.post(PREVIEW, headers=h).status_code == 409


def test_vegetarian_filter_on_nonveg_profile(client):
    h = account(client, diet="nonveg")
    # Exclude all but a single nonvegetarian dish by invalidating the others' declarations.
    with client.app.state.engine.begin() as db:
        db.execute(
            update(Dish)
            .where(Dish.restaurant_id == "R001", Dish.id != "D0002")
            .values(declared_allergen_count=None)
        )
    assert "R001" in {r["id"] for r in client.get(SEARCH, headers=h).json()}
    assert "R001" not in {
        r["id"]
        for r in client.get(SEARCH, headers=h, params={"vegetarian": True}).json()
    }


def test_commerce_requires_identity(client):
    for method, path in [
        ("GET", SEARCH),
        ("GET", SEARCH + "/R001/menu"),
        ("GET", "/api/dishes/D0001"),
        ("GET", CART),
        ("POST", ITEMS),
        ("PUT", ITEMS + "/D0001"),
        ("DELETE", ITEMS + "/D0001"),
        ("POST", PREVIEW),
    ]:
        assert client.request(method, path).status_code == 401
