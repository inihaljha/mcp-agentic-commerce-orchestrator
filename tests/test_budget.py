"""Set POSTGRES_TEST_DATABASE_URL to an empty disposable *_test database for PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, make_url, text
from twiggy.auth.tokens import digest
from twiggy.commerce import cart, proposals
from twiggy.database.session import engine_for
from twiggy.ingestion.seed import seed
from twiggy.main import create_app

C = "/api/cart"
B = C + "/budget"
P = B + "/proposals"
I = C + "/items"
V = "/api/orders/preview"
PROFILE = {"diet": "veg", "budget": 4000, "allergens": [], "city": "Bengaluru"}
ITEM = {"dish_id": "D0001", "quantity": 1}
REQUEST = {
    "proposed_items": [ITEM],
    "requested_scope": "PROFILE_LIMIT",
    "requested_limit": 343,
    "expected_cart_version": 0,
}


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    url = os.getenv("POSTGRES_TEST_DATABASE_URL")
    if url:
        parsed = make_url(url)
        assert parsed.get_backend_name() == "postgresql" and parsed.database.endswith(
            "_test"
        )
    else:
        url = (
            "sqlite:///"
            + (tmp_path_factory.mktemp("budget") / "budget.sqlite").as_posix()
        )
    e = engine_for(url)
    assert not inspect(e).get_table_names()
    cfg = Config("alembic.ini")
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", url)
        command.upgrade(cfg, "0001")
        with e.begin() as db:
            db.execute(
                text(
                    "INSERT INTO users(id,account_type,created_at) VALUES ('old','evaluator',CURRENT_TIMESTAMP)"
                )
            )
            db.execute(
                text(
                    "INSERT INTO carts(id,user_id,version,active,updated_at) VALUES ('old','old',3,true,CURRENT_TIMESTAMP)"
                )
            )
        command.upgrade(cfg, "head")
        command.check(cfg)
        command.downgrade(cfg, "0001")
        command.upgrade(cfg, "head")
        with e.begin() as db:
            assert db.execute(
                text("SELECT version,request_budget FROM carts WHERE id='old'")
            ).one() == (3, None)
            db.execute(text("UPDATE carts SET request_budget=0 WHERE id='old'"))
        with pytest.raises(RuntimeError, match="budget data"):
            command.downgrade(cfg, "0001")
        command.check(cfg)
    seed(e)
    yield e
    e.dispose()


@pytest.fixture
def api(engine):
    with TestClient(create_app(engine)) as client:
        yield client


def account(api, **options):
    return {
        "Authorization": "Bearer "
        + api.post("/api/eval/token", json={**PROFILE, **options}).json()["token"]
    }


def cap(amount, comparison="LTE"):
    return {"amount": amount, "comparison": comparison}


def limit(api, h, n, v=0, comparison="LTE"):
    return api.put(
        B,
        headers=h,
        json={"expected_cart_version": v, "request_budget": cap(n, comparison)},
    )


def view(api, h):
    return api.get(C, headers=h).json()


def propose(api, h, **options):
    r = api.post(P, headers=h, json={**REQUEST, **options})
    assert r.status_code == 200, r.text
    return P + "/" + r.json()["proposal_id"]


@pytest.mark.parametrize("amount", [True, -1, 2.5, "500", None, 2147483648])
def test_strict_amount(api, amount):
    h = account(api)
    assert limit(api, h, amount).status_code == 422
    assert view(api, h)["version"] == 0


def test_precedence(api):
    h = account(api, budget=343)
    row = limit(api, h, 500).json()
    assert (row["default_budget"], row["request_budget"], row["effective_budget"]) == (
        343,
        500,
        343,
    )
    assert api.post(I, headers=h, json=ITEM).status_code == 200
    assert api.put(I + "/D0001", headers=h, json={"quantity": 2}).status_code == 409
    assert limit(api, h, 343, 2, "LT").json()["budget"] == 342
    assert limit(api, h, 342, 3).json()["version"] == 3
    assert limit(api, h, 343, 3).status_code == 409
    assert api.post(V, headers=h).status_code == 409
    assert api.delete(I + "/D0001", headers=h).json()["request_budget"] == 342


def test_zero(api):
    h = account(api)
    assert limit(api, h, 0, comparison="LT").status_code == 422
    assert limit(api, h, 0).json()["budget"] == 0
    assert api.get("/api/restaurants", headers=h).json() == []
    assert (
        api.get("/api/dishes/D0001", headers=h).json()["blocked_reason"]
        == "Budget exceeded"
    )
    assert api.post(I, json=ITEM, headers=h).status_code == 409


@pytest.mark.parametrize("path", [I, V])
def test_rejected_operation_keeps_limit(api, path, engine):
    h = account(api)
    api.post(I, headers=h, json=ITEM)
    raw = api.post(V, headers=h).json()["confirmation_id"]
    payload = ITEM.copy() if path == I else {}
    payload.update(request_budget=cap(300), expected_cart_version=1)
    assert api.post(path, headers=h, json=payload).status_code == 409
    row = view(api, h)
    assert (row["version"], row["total"], row["budget"]) == (2, 343, 300)
    with engine.connect() as db:
        assert db.scalar(
            text("SELECT invalidated_at FROM order_confirmations WHERE token_hash=:t"),
            {"t": digest(raw)},
        )


def test_proposal_is_not_authorization(api):
    h = account(api, budget=0)
    original = view(api, h)
    path = propose(api, h)
    row = api.get(path, headers=h).json()
    assert row["status"] == "PENDING" and row["proposed_total"] == 343
    assert api.get(path).status_code == 401
    other = account(api)
    assert api.get(path, headers=other).status_code == 404
    assert (
        api.post(I, headers=h, json={**ITEM, "review_id": row["review_id"]}).status_code
        == 422
    )
    assert api.post(I, headers=h, json=ITEM).status_code == 409
    assert view(api, h) == original
    assert api.post(V, headers=h).status_code == 409


def test_current_items_and_reductions(api):
    h = account(api)
    r = api.post(
        I,
        headers=h,
        json={
            **ITEM,
            "quantity": 3,
            "request_budget": cap(1100),
            "expected_cart_version": 0,
        },
    )
    assert r.json()["version"] == 2
    assert limit(api, h, 400, 2).status_code == 200
    path = propose(
        api,
        h,
        expected_cart_version=3,
        proposed_items=None,
        requested_scope="REQUEST_LIMIT",
        requested_limit=1029,
    )
    assert api.get(path, headers=h).json()["proposed_items"] == [
        {**ITEM, "quantity": 3}
    ]
    assert (
        api.put(I + "/D0001", headers=h, json={"quantity": 2}).json()["blocked_reason"]
        == "Budget exceeded"
    )
    assert api.get(path, headers=h).json()["status"] == "INVALIDATED"
    assert (
        api.put(I + "/D0001", headers=h, json={"quantity": 1}).json()["blocked_reason"]
        is None
    )


@pytest.mark.parametrize("change", ["price=344", "declared_allergen_count=NULL"])
def test_catalogue_invalidation(api, engine, change):
    h = account(api, budget=100)
    path = propose(api, h)
    try:
        with engine.begin() as db:
            db.execute(text("UPDATE dishes SET " + change + " WHERE id='D0001'"))
        assert api.get(path, headers=h).json()["status"] == "INVALIDATED"
        assert api.post(P, headers=h, json=REQUEST).status_code == 409
    finally:
        with engine.begin() as db:
            db.execute(
                text(
                    "UPDATE dishes SET price=343,declared_allergen_count=0 WHERE id='D0001'"
                )
            )
    assert api.get(path, headers=h).json()["status"] == "INVALIDATED"


def test_invalid_proposal_preserves_pending(api):
    h = account(api, budget=100)
    path = propose(api, h)
    for extra, code in [
        ({"requested_scope": "BOTH_LIMITS"}, 409),
        ({"requested_limit": 342}, 409),
        ({"expected_cart_version": 1}, 409),
        ({"proposed_items": [ITEM, ITEM]}, 422),
        ({"approved": True}, 422),
    ]:
        assert api.post(P, headers=h, json={**REQUEST, **extra}).status_code == code
    assert api.get(path, headers=h).json()["status"] == "PENDING"
    assert api.post("/api/auth/logout", headers=h).status_code == 204
    assert api.get(path, headers=h).status_code == 401


def test_expiry(api, monkeypatch):
    h = account(api, budget=100)
    path = propose(api, h)
    expiry = datetime.fromisoformat(api.get(path, headers=h).json()["expires_at"])
    monkeypatch.setattr(proposals, "now", lambda: expiry)
    assert api.get(path, headers=h).json()["status"] == "EXPIRED"


@pytest.mark.parametrize(
    "dish,reason",
    [
        ("D0002", "Diet conflict"),
        ("D0010", "Allergen conflict"),
        ("D0301", "Restaurant closed"),
        ("D0026", "Outside delivery city"),
    ],
)
def test_no_safety_override(api, dish, reason):
    h = account(api, budget=1, allergens=["peanut"] if dish == "D0010" else [])
    r = api.post(
        P, headers=h, json={**REQUEST, "proposed_items": [{**ITEM, "dish_id": dish}]}
    )
    assert r.status_code == 409 and r.json()["detail"] == reason


def test_scope_and_replacement(api):
    h = account(api, budget=200)
    limit(api, h, 100)
    data = {**REQUEST, "expected_cart_version": 1}
    for extra in [
        {"requested_scope": "REQUEST_LIMIT"},
        {},
        {"requested_limit": 344, "requested_scope": "BOTH_LIMITS"},
    ]:
        assert api.post(P, headers=h, json={**data, **extra}).status_code == 409
    data["requested_scope"] = "BOTH_LIMITS"
    old = propose(api, h, **data)
    new = propose(api, h, **data)
    assert api.get(old, headers=h).json()["status"] == "INVALIDATED"
    assert limit(api, h, 50, 1).status_code == 200
    assert api.get(new, headers=h).json()["status"] == "INVALIDATED"


def test_profile_and_token_binding(api):
    creds = {"email": "budget@example.org", "password": "long testing passphrase"}

    def auth(path, data):
        return {
            "Authorization": "Bearer "
            + api.post("/api/auth/" + path, json=data).json()["token"]
        }

    h = auth("signup", {**creds, **PROFILE, "budget": 100})
    addr = {
        "city": "Bengaluru",
        "lat": 13.04221,
        "lng": 77.61355,
        "address_text": "Test destination",
    }
    aid = api.post("/api/addresses", headers=h, json=addr).json()["id"]
    path = propose(api, h)
    assert api.get(path, headers=auth("login", creds)).status_code == 404
    assert (
        api.put(
            "/api/addresses/" + aid, headers=h, json={**addr, "lat": 13.04}
        ).status_code
        == 200
    )
    assert api.get(path, headers=h).json()["status"] == "INVALIDATED"
    path = propose(api, h)
    assert (
        api.put("/api/profile", headers=h, json={**PROFILE, "budget": 50}).status_code
        == 200
    )
    assert api.get(path, headers=h).json()["status"] == "INVALIDATED"


@pytest.mark.parametrize("race", ["limits", "item", "proposals"])
def test_concurrent_writers(api, engine, monkeypatch, race):
    h = account(api, budget=400)
    view(api, h)
    barrier = Barrier(2)
    connections = set()
    original = cart.lock_user

    def sync(db, uid):
        conn = db.connection()
        connections.add(
            conn.scalar(text("select pg_backend_pid()"))
            if engine.dialect.name == "postgresql"
            else id(conn.connection.driver_connection)
        )
        barrier.wait(timeout=10)
        return original(db, uid)

    def write(n):
        if race == "proposals":
            return api.post(
                P,
                headers=h,
                json={
                    **REQUEST,
                    "proposed_items": [{**ITEM, "quantity": 2}],
                    "requested_limit": 686,
                },
            )
        if race == "item" and n:
            return api.post(I, headers=h, json={**ITEM, "expected_cart_version": 0})
        return limit(api, h, 100 + n)

    with monkeypatch.context() as mp:
        mp.setattr(proposals if race == "proposals" else cart, "lock_user", sync)
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(write, [0, 1]))
    assert len(connections) == 2
    if race == "proposals":
        paths = [P + "/" + r.json()["proposal_id"] for r in results]
        assert sorted(api.get(p, headers=h).json()["status"] for p in paths) == [
            "INVALIDATED",
            "PENDING",
        ]
    else:
        assert sorted(r.status_code for r in results) == [200, 409]
        assert view(api, h)["version"] == 1
