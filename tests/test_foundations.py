"""Use POSTGRES_TEST_DATABASE_URL pointing at a disposable *_test database for PostgreSQL."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import insert, inspect, text
from sqlalchemy.exc import IntegrityError
from twiggy.database.models import (
    Authenticator,
    AuthorizationChallenge,
    AuthorizationEvent,
    HumanSession,
)
from twiggy.ingestion.seed import seed


def cfg():
    return Config("alembic.ini")


def test_empty_round_trip(db):
    command.upgrade(cfg(), "head")
    command.check(cfg())
    command.downgrade(cfg(), "base")
    assert inspect(db).get_table_names() == ["alembic_version"]


@pytest.fixture
def legacy(db):
    command.upgrade(cfg(), "0002")
    seed(db)
    with db.begin() as c:
        for sql in [
            "INSERT INTO users(id,email,password_hash,account_type,created_at) VALUES ('u','example@example.org','hash','regular',CURRENT_TIMESTAMP)",
            "INSERT INTO carts(id,user_id,version,active,updated_at,request_budget) VALUES ('c','u',2,false,CURRENT_TIMESTAMP,400)",
            "INSERT INTO order_confirmations(token_hash,user_id,cart_id,cart_version,snapshot_hash,expires_at,approval_stage) VALUES ('token','u','c',2,'fp','2030-01-01',1)",
            """INSERT INTO orders(id,user_id,cart_id,restaurant_id,status,total,address_snapshot,eta_minutes,created_at,next_transition_at)
            VALUES ('o','u','c','R001','PLACED',343,'{}',10,CURRENT_TIMESTAMP,'2030-01-01')""",
            "INSERT INTO order_items(order_id,dish_id,dish_name,unit_price,quantity) SELECT 'o',id,name,price,1 FROM dishes WHERE id='D0001'",
            "INSERT INTO order_events VALUES ('e','o','PLACED',CURRENT_TIMESTAMP)",
        ]:
            c.execute(text(sql))
    return db


def original(db):
    with db.connect() as c:
        return [
            c.execute(text(sql)).one()
            for sql in [
                "SELECT id,next_transition_at,total FROM orders",
                "SELECT token_hash,snapshot_hash,approval_stage FROM order_confirmations",
                "SELECT order_id,dish_id,unit_price,dish_name FROM order_items",
                "SELECT id,request_budget FROM carts",
                "SELECT id,status FROM order_events",
            ]
        ]


DUP = "INSERT INTO order_events VALUES ('dup','o','PLACED',CURRENT_TIMESTAMP)"


def test_populated_round_trip(legacy):
    before = original(legacy)
    command.upgrade(cfg(), "head")
    assert original(legacy) == before
    with legacy.connect() as c:
        assert (
            c.execute(
                text(
                    "SELECT confirmation_token_hash,snapshot_hash,restaurant_snapshot,budget_snapshot FROM orders"
                )
            ).one()
            == (None,) * 4
        )
        assert not c.scalar(text("SELECT count(*) FROM authorization_events"))
    with pytest.raises(IntegrityError), legacy.begin() as c:
        c.execute(text(DUP))
    with pytest.raises(IntegrityError), legacy.begin() as c:
        c.execute(text("UPDATE orders SET confirmation_token_hash='missing'"))
    command.downgrade(cfg(), "0002")
    assert original(legacy) == before


def test_duplicate_history_aborts_entire_upgrade(legacy):
    with legacy.begin() as c:
        c.execute(text(DUP))
    with pytest.raises(RuntimeError, match="Duplicate lifecycle"):
        command.upgrade(cfg(), "head")
    assert not inspect(legacy).has_table("human_sessions")
    with legacy.connect() as c:
        assert c.scalar(text("SELECT version_num FROM alembic_version")) == "0002"
        assert c.scalar(text("SELECT count(*) FROM order_events")) == 2


def test_snapshot_downgrade_guard(legacy):
    command.upgrade(cfg(), "head")
    with legacy.begin() as c:
        c.execute(text("UPDATE order_items SET dish_snapshot='{}'"))
    with pytest.raises(RuntimeError, match="order_items"):
        command.downgrade(cfg(), "0002")
    command.check(cfg())
    with legacy.connect() as c:
        assert (
            c.scalar(
                text("SELECT count(*) FROM order_items WHERE dish_snapshot IS NOT NULL")
            )
            == 1
        )


def test_authorization_bindings_and_downgrade_guard(legacy):
    command.upgrade(cfg(), "head")
    now = datetime.now(UTC)
    times = {"created_at": now, "expires_at": now + timedelta(minutes=5)}
    with legacy.begin() as c:
        c.execute(
            insert(HumanSession).values(
                user_id="u", session_hash="session", csrf_hash="csrf", **times
            )
        )
        c.execute(
            insert(Authenticator).values(
                user_id="u",
                credential_id="cred",
                public_key=b"fixture",
                sign_count=0,
                created_at=now,
            )
        )
        for ch, purpose, fp in [
            ("one", "CHECKOUT", "fp"),
            ("two", "HIGH_VALUE", "fp"),
            ("again", "CHECKOUT", "fp"),
            ("wrong", "HIGH_VALUE", "altered"),
        ]:
            c.execute(
                insert(AuthorizationChallenge).values(
                    session_hash="session",
                    user_id="u",
                    challenge_hash=ch,
                    purpose=purpose,
                    target_id="token",
                    snapshot_hash=fp,
                    origin="https://example.org",
                    rp_id="example.org",
                    **times,
                )
            )

    def record(ch, purpose, assertion, fp="fp"):
        with legacy.begin() as c:
            c.execute(
                insert(AuthorizationEvent).values(
                    id=uuid4().hex,
                    user_id="u",
                    credential_id="cred",
                    challenge_hash=ch,
                    purpose=purpose,
                    target_id="token",
                    confirmation_token_hash="token",
                    assertion_hash=assertion,
                    snapshot_hash=fp,
                    **times,
                )
            )

    record("one", "CHECKOUT", "a")
    for args in [
        ("one", "HIGH_VALUE", "b"),
        ("again", "CHECKOUT", "b"),
        ("two", "HIGH_VALUE", "a"),
        ("wrong", "HIGH_VALUE", "b", "altered"),
    ]:
        with pytest.raises(IntegrityError):
            record(*args)
    record("two", "HIGH_VALUE", "b")
    with pytest.raises(RuntimeError, match="authorization data"):
        command.downgrade(cfg(), "0002")
    command.check(cfg())
    with legacy.connect() as c:
        assert c.scalar(text("SELECT count(*) FROM authorization_events")) == 2
        assert c.scalar(text("SELECT version_num FROM alembic_version")) == "0004"
