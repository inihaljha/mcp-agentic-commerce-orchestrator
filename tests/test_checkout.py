import base64
import hashlib
import json
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import cbor2
import pytest
from alembic import command
from alembic.config import Config
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from twiggy.commerce import cart, checkout, lifecycle
from twiggy.database.models import (
    AuthorizationEvent,
    HumanSession,
    Order,
    OrderConfirmation,
    OrderItem,
)
from twiggy.ingestion.seed import seed
from twiggy.main import create_app

ORIGIN = "https://localhost:8000"


def enc(x):
    return base64.urlsafe_b64encode(x).decode().rstrip("=")


@pytest.fixture
def flow(db, request, monkeypatch):
    monkeypatch.setenv("TWIGGY_REVIEW_ORIGIN", ORIGIN)
    command.upgrade(Config("alembic.ini"), "head")
    seed(db)
    with TestClient(create_app(db), base_url=ORIGIN) as api:
        f = Flow(api, getattr(request, "param", 1))
        f.approve("ENROLL")
        yield f


class Flow:
    def __init__(self, api, qty):
        self.api = api
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.cid = secrets.token_bytes(32)
        creds = {"email": "owner@example.org", "password": "very secure password"}
        token = api.post(
            "/api/auth/signup",
            json={
                **creds,
                "diet": "veg",
                "city": "Bengaluru",
                "budget": 4000,
                "allergens": [],
            },
        ).json()["token"]
        self.h = {"Authorization": "Bearer " + token}
        api.post(
            "/api/addresses",
            headers=self.h,
            json={
                "address_text": "Test fixture",
                "city": "Bengaluru",
                "lat": 13.04,
                "lng": 77.61,
            },
        )
        api.post(
            "/api/cart/items",
            headers=self.h,
            json={"dish_id": "D0001", "quantity": qty},
        )
        preview = api.post("/api/orders/preview", headers=self.h).json()
        self.ref = preview["review_id"]
        self.raw = preview["confirmation_id"]
        self.browser = {"Origin": ORIGIN}
        self.browser["X-CSRF-Token"] = api.post(
            "/review/login", headers=self.browser, json=creds
        ).json()["csrf"]

    def post(self, path, **kw):
        return self.api.post(
            "/review/" + path, headers=self.browser, json={"review_id": self.ref, **kw}
        )

    def make(self, purpose):
        ch = self.post("challenge", purpose=purpose).json()["challenge"]
        reg = purpose == "ENROLL"
        client = json.dumps(
            {
                "type": "webauthn.create" if reg else "webauthn.get",
                "challenge": ch,
                "origin": ORIGIN,
            }
        ).encode()
        auth = (
            hashlib.sha256(b"localhost").digest() + bytes([69 if reg else 5]) + bytes(4)
        )
        response = {"clientDataJSON": enc(client)}
        if reg:
            n = self.key.public_key().public_numbers()
            auth += (
                bytes(16)
                + bytes([0, 32])
                + self.cid
                + cbor2.dumps(
                    {
                        1: 2,
                        3: -7,
                        -1: 1,
                        -2: n.x.to_bytes(32, "big"),
                        -3: n.y.to_bytes(32, "big"),
                    }
                )
            )
            response["attestationObject"] = enc(
                cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth})
            )
        else:
            response.update(
                authenticatorData=enc(auth),
                signature=enc(
                    self.key.sign(
                        auth + hashlib.sha256(client).digest(),
                        ec.ECDSA(hashes.SHA256()),
                    )
                ),
            )
        return {
            "purpose": purpose,
            "challenge": ch,
            "credential": {
                "id": enc(self.cid),
                "rawId": enc(self.cid),
                "type": "public-key",
                "response": response,
            },
        }

    def approve(self, purpose):
        data = self.make(purpose)
        r = self.post("verify", **data)
        assert r.status_code == 200, r.text
        return data

    def place(self):
        return self.api.post(
            "/api/orders", headers=self.h, json={"confirmation_id": self.raw}
        )


@pytest.mark.parametrize("flow", [6], indirect=True)
def test_high(flow, db):
    assert flow.place().status_code == 403
    assert flow.post("challenge", purpose="HIGH_VALUE").status_code == 403
    first = flow.approve("CHECKOUT")
    assert flow.place().status_code == 403
    second = flow.make("HIGH_VALUE")
    second["credential"] = first["credential"]
    assert flow.post("verify", **second).status_code == 403
    flow.approve("HIGH_VALUE")
    assert flow.place().status_code == 200
    assert flow.place().status_code == 409
    with Session(db) as s:
        assert s.scalar(select(Order)).total == 2058
        assert s.scalar(select(OrderItem)).dish_snapshot["price"] == 343
        assert len(list(s.scalars(select(AuthorizationEvent)))) == 2


@pytest.mark.parametrize(
    "change",
    [
        "price",
        "closed",
        "allergen",
        "diet",
        "budget",
        "address",
        "cart",
        "logout",
        "expiry",
        "approval",
    ],
)
def test_recheck(flow, db, change):
    flow.approve("CHECKOUT")
    sql = {
        "price": "UPDATE dishes SET price=344 WHERE id='D0001'",
        "closed": "UPDATE restaurants SET is_open=false WHERE id='R001'",
        "allergen": "UPDATE dishes SET declared_allergen_count=NULL WHERE id='D0001'",
        "diet": "UPDATE dishes SET veg_type='nonveg' WHERE id='D0001'",
        "budget": "UPDATE carts SET request_budget=0",
        "address": "UPDATE addresses SET lat=12",
        "cart": "UPDATE carts SET version=version+1",
    }
    if change in sql:
        with db.begin() as c:
            c.execute(text(sql[change]))
    elif change == "logout":
        assert flow.post("logout").status_code == 200
    else:
        with Session(db) as s, s.begin():
            if change == "expiry":
                s.scalar(select(OrderConfirmation)).expires_at = (
                    lifecycle.now() - timedelta(seconds=1)
                )
            else:
                s.scalar(select(AuthorizationEvent)).revoked_at = lifecycle.now()
    assert flow.place().status_code in (403, 409)
    with Session(db) as s:
        assert not s.scalar(select(Order))


@pytest.mark.parametrize("race", ["verify", "place", "edit"])
def test_race(flow, db, monkeypatch, race):
    data = flow.make("CHECKOUT")

    def verify():
        return flow.post("verify", **data)

    if race in ("place", "edit"):
        assert verify().status_code == 200
    barrier = Barrier(2)
    ids = set()
    orig = checkout.lock_user

    def sync(s, uid):
        conn = s.connection()
        ids.add(
            conn.scalar(text("select pg_backend_pid()"))
            if db.dialect.name == "postgresql"
            else id(conn.connection.driver_connection)
        )
        barrier.wait(timeout=10)
        return orig(s, uid)

    monkeypatch.setattr(checkout, "lock_user", sync)
    monkeypatch.setattr(cart, "lock_user", sync)

    def attempt(index):
        if race == "edit" and index:
            return flow.api.post(
                "/api/cart/items",
                headers=flow.h,
                json={"dish_id": "D0001", "quantity": 1, "expected_cart_version": 1},
            ).status_code
        return (verify() if race == "verify" else flow.place()).status_code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(attempt, range(2)))
    assert len(ids) == 2 and sorted(results) == [200, 403 if race == "verify" else 409]

    if race == "edit":
        with Session(db) as s:
            totals = list(s.scalars(select(Order.total)))
            assert totals == ([343] if results[0] == 200 else [])


def test_session_and_rollback(flow, db, monkeypatch):
    assert (
        flow.api.post(
            "/review/details", headers=flow.h, json={"review_id": flow.ref}
        ).status_code
        == 403
    )
    assert (
        flow.api.post(
            "/review/details", headers={"Origin": ORIGIN}, json={"review_id": flow.ref}
        ).status_code
        == 403
    )
    flow.approve("CHECKOUT")
    with Session(db) as s, s.begin():
        row = s.scalar(select(HumanSession))
        row.created_at -= timedelta(hours=1)
        row.expires_at = lifecycle.now() - timedelta(seconds=1)
    with monkeypatch.context() as mp:
        mp.setattr(lifecycle, "record", lambda *a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            flow.place()
    assert flow.place().status_code == 200


def test_embedded_placement_wakes_idle_worker(flow, db, monkeypatch):
    from queue import Queue

    from twiggy.commerce import simulator

    delays = Queue()
    original = simulator.next_delay

    def scan(engine):
        delay = original(engine)
        delays.put(delay)
        return delay

    monkeypatch.setenv("TWIGGY_EMBED_SIMULATOR", "1")
    monkeypatch.setenv("TWIGGY_SIM_SPEED", "1")
    monkeypatch.setattr(simulator, "next_delay", scan)
    with TestClient(create_app(db)):
        assert delays.get(timeout=5) is None
        flow.approve("CHECKOUT")
        assert flow.place().status_code == 200
        assert delays.get(timeout=5) > 0
        assert flow.place().status_code == 409


def test_cross_engine_recovery(flow, db, monkeypatch):
    from queue import Queue

    from twiggy.commerce import simulator
    from twiggy.database.models import OrderEvent
    from twiggy.database.session import engine_for

    other = engine_for(db.url)
    scans = Queue()
    original = simulator.next_delay

    def scan(engine):
        delay = original(engine)
        scans.put(delay)
        return delay

    monkeypatch.setenv("TWIGGY_EMBED_SIMULATOR", "1")
    monkeypatch.setattr(simulator, "recovery_seconds", lambda: 0.1)
    monkeypatch.setattr(simulator, "next_delay", scan)
    try:
        with TestClient(create_app(other)):
            assert scans.get(timeout=5) is None
            assert db not in simulator._wakes
            flow.approve("CHECKOUT")
            assert flow.place().status_code == 200
            future = lifecycle.now() + timedelta(days=1)
            monkeypatch.setattr(lifecycle, "now", lambda: future)

            def events():
                with Session(db) as session:
                    return list(
                        session.scalars(
                            select(OrderEvent.status).order_by(OrderEvent.occurred_at)
                        )
                    )

            for _ in range(50):
                scans.get(timeout=5)
                if events()[-1] == "DELIVERED":
                    break
            assert lifecycle.tick(db) == 0
            assert events() == [
                "PLACED",
                "ACCEPTED",
                "PREPARING",
                "OUT_FOR_DELIVERY",
                "DELIVERED",
            ]
    finally:
        other.dispose()
