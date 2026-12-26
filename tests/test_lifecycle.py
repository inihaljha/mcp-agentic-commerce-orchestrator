from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session
from twiggy.auth.tokens import digest
from twiggy.commerce import lifecycle as life
from twiggy.database.models import AccessToken, Cart, Order, OrderEvent
from twiggy.ingestion.seed import seed
from twiggy.main import create_app

START = datetime(2026, 12, 25, tzinfo=UTC)
URL = "/api/orders/example"
CANCEL = URL + "/cancel"
STATES = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def token(api):
    r = api.post(
        "/api/eval/token",
        json={"city": "Bengaluru", "budget": 500, "diet": "veg", "allergens": []},
    )
    return r.json()["token"]


@pytest.fixture
def order(db, monkeypatch):
    command.upgrade(Config("alembic.ini"), "head")
    seed(db)
    monkeypatch.setenv("TWIGGY_SIM_SPEED", "1")

    def advance(seconds):
        monkeypatch.setattr(life, "now", lambda: START + timedelta(seconds=seconds))

    advance(0)
    with TestClient(create_app(db)) as api:
        raw = token(api)
        with Session(db) as s, s.begin():
            uid = s.get(AccessToken, digest(raw)).user_id
            s.add(
                Cart(
                    id="fixture",
                    user_id=uid,
                    restaurant_id="R001",
                    version=1,
                    active=False,
                    updated_at=START,
                )
            )
            s.flush()
            s.add(
                Order(
                    id="example",
                    user_id=uid,
                    cart_id="fixture",
                    restaurant_id="R001",
                    status="PLACED",
                    total=343,
                    address_snapshot={},
                    eta_minutes=10,
                    created_at=START,
                    next_transition_at=START + timedelta(seconds=60),
                )
            )
            s.flush()
            s.add(
                OrderEvent(
                    id="initial", order_id="example", status="PLACED", occurred_at=START
                )
            )
        yield api, {"Authorization": "Bearer " + raw}, advance


def history(db):
    with Session(db) as s:
        row = s.get(Order, "example")
        events = list(
            s.scalars(
                select(OrderEvent.status).order_by(
                    OrderEvent.occurred_at, OrderEvent.status == "CANCELLED"
                )
            )
        )
        assert row.status == events[-1]
        if row.status in ("CANCELLED", "DELIVERED"):
            assert row.next_transition_at is None
        return events


def test_recovery(db, order):
    api, h, advance = order
    advance(59)
    assert life.tick(db) == 0
    advance(60)
    assert life.tick(db) == 1
    assert history(db) == STATES[:2]
    db.dispose()
    advance(999)
    assert life.tick(db) == 1
    assert life.tick(db) == 0
    assert history(db) == STATES
    r = api.get(URL, headers=h).json()
    assert r["status"] == "DELIVERED" and r["eta_minutes"] == 10
    assert [datetime.fromisoformat(e["occurred_at"]) for e in r["events"]] == [
        START + timedelta(seconds=t) for t in (0, 60, 120, 420, 600)
    ]
    assert api.post(CANCEL, headers=h).status_code == 409


def test_ownership(db, order):
    api, h, advance = order
    advance(120)
    other = {"Authorization": "Bearer " + token(api)}
    for method, url in [(api.get, URL), (api.post, CANCEL)]:
        assert method(url).status_code == 401
        assert method(url, headers=other).status_code == 404
        assert method(url.replace("example", "unknown"), headers=h).status_code == 404
    assert history(db) == ["PLACED"]
    assert api.get(URL, headers=h).json()["status"] == "PREPARING"


@pytest.mark.parametrize("second", [0, 60, 119])
def test_cancel_once(db, order, second):
    api, h, advance = order
    advance(second)
    r = api.post(CANCEL, headers=h)
    assert r.json()["status"] == "CANCELLED"
    advance(1000)
    assert api.post(CANCEL, headers=h).json() == r.json()
    assert life.tick(db) == 0
    assert history(db) == STATES[: 1 + (second >= 60)] + ["CANCELLED"]


def test_rejected_cancellation_commits_overdue_events(db, order):
    api, h, advance = order
    advance(120)
    assert api.post(CANCEL, headers=h).status_code == 409
    assert history(db) == STATES[:3]
    with Session(db) as s:
        assert life.utc(
            s.get(Order, "example").next_transition_at
        ) == START + timedelta(seconds=420)
    advance(420)
    assert api.post(CANCEL, headers=h).status_code == 409
    assert history(db) == STATES[:4]


def test_accelerated_and_missing_deadline(db, order, monkeypatch):
    api, h, advance = order
    with db.begin() as c:
        c.execute(text("UPDATE orders SET next_transition_at=NULL"))
    monkeypatch.setenv("TWIGGY_SIM_SPEED", "60")
    advance(1)
    assert life.tick(db) == 1
    assert history(db) == STATES[:2]
    advance(10)
    assert api.get(URL, headers=h).json()["eta_minutes"] == 10
    assert history(db) == STATES


def test_atomic_recovery(db, order, monkeypatch):
    _, _, advance = order
    advance(600)
    original = life.record

    def crash(s, o, status, at, factor):
        if status == "PREPARING":
            s.flush()
            raise RuntimeError("interrupted")
        original(s, o, status, at, factor)

    with monkeypatch.context() as mp:
        mp.setattr(life, "record", crash)
        with pytest.raises(RuntimeError, match="interrupted"):
            life.tick(db)
    assert history(db) == ["PLACED"]
    life.tick(db)
    assert history(db) == STATES


@pytest.mark.parametrize("race", ["workers", "early", "late", "cancel_twice"])
def test_race(db, order, monkeypatch, race):
    api, h, advance = order
    advance({"workers": 600, "early": 90, "late": 120, "cancel_twice": 90}[race])
    ids = set()
    barrier = Barrier(2)
    original = life.begin_write

    def sync(s):
        conn = s.connection()
        ids.add(
            conn.scalar(text("SELECT pg_backend_pid()"))
            if db.dialect.name == "postgresql"
            else id(conn.connection.driver_connection)
        )
        barrier.wait(timeout=10)
        original(s)

    monkeypatch.setattr(life, "begin_write", sync)

    def run(worker):
        if race == "workers" or (worker and race != "cancel_twice"):
            return life.tick(db)
        return api.post(CANCEL, headers=h).status_code

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(run, [False, True]))
    assert len(ids) == 2
    if race == "workers":
        assert sorted(results) == [0, 1] and history(db) == STATES
    elif race == "late":
        assert results[0] == 409 and history(db) == STATES[:3]
    else:
        assert results[0] == 200 and history(db) == STATES[:2] + ["CANCELLED"]
        if race == "cancel_twice":
            assert results == [200, 200]


def test_embedded_restart(db, order, monkeypatch):
    from threading import Event

    from twiggy.commerce import simulator

    _, _, advance = order
    monkeypatch.setenv("TWIGGY_EMBED_SIMULATOR", "1")
    observed = Event()
    delays = []
    original = simulator.next_delay

    def scan(engine):
        delays.append(original(engine))
        observed.set()
        return delays[-1]

    monkeypatch.setattr(simulator, "next_delay", scan)
    with TestClient(create_app(db)):
        assert observed.wait(5)
        assert delays == [60]
    advance(601)
    for _ in range(2):
        observed.clear()
        with TestClient(create_app(db)):
            assert observed.wait(5)
            assert history(db) == STATES
            assert delays[-1] is None
