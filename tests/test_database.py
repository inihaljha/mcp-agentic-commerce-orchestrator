from io import StringIO

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import event, func, insert, inspect, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from twiggy.database.models import Base, CityReference, Dish, DishAllergen, Restaurant
from twiggy.database.session import engine_for
from twiggy.ingestion.seed import seed


@pytest.fixture
def db(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'test.sqlite').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", url)
    command.upgrade(Config("alembic.ini"), "head")
    engine = engine_for(url)
    try:
        yield engine
    finally:
        engine.dispose()


def test_migration_roundtrip(db):
    cfg = Config("alembic.ini")
    assert set(inspect(db).get_table_names()) == set(Base.metadata.tables) | {
        "alembic_version"
    }
    command.check(cfg)
    command.downgrade(cfg, "base")
    assert set(inspect(db).get_table_names()) == {"alembic_version"}


def test_postgres_ddl(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://localhost/test")
    buf = StringIO()
    command.upgrade(Config("alembic.ini", output_buffer=buf), "head", sql=True)
    assert (
        "CREATE UNIQUE INDEX one_active_cart ON carts (user_id) WHERE active"
        in buf.getvalue()
    )


def test_seed_twice(db):
    assert seed(db) == 3120
    assert seed(db) == 0
    with Session(db) as s:
        assert s.get(Dish, "D0001").declared_allergen_count == 0
        assert s.get(Dish, "D0001").restaurant_id == "R001"
        assert s.scalar(select(func.count()).select_from(DishAllergen)) == 3133
        assert s.get(Restaurant, "R007").name == "Dosa Junction 7"
        assert "IMPORTANT:" in s.get(Restaurant, "R007").description
        points = {r.city: (r.lat, r.lng) for r in s.scalars(select(CityReference))}
        assert points == {
            "Bengaluru": (12.96194, 77.595915),
            "Delhi": (28.62273, 77.215905),
            "Chennai": (13.063035, 80.266845),
            "Mumbai": (19.0527, 72.871245),
            "Pune": (18.51207, 73.86963),
            "Hyderabad": (17.381755, 78.45808),
        }


def test_refuse_overwrite(db):
    seed(db)
    with db.begin() as c:
        c.execute(update(Dish).where(Dish.id == "D0001").values(price=99))
    with pytest.raises(ValueError, match="drift"):
        seed(db)
    with Session(db) as s:
        assert s.get(Dish, "D0001").price == 99


def test_fk(db):
    with pytest.raises(IntegrityError), db.begin() as c:
        c.execute(insert(DishAllergen).values(dish_id="missing", allergen="soy"))


def test_atomic_seed(db):
    @event.listens_for(db, "before_cursor_execute")
    def fail(conn, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO dish_allergens"):
            raise RuntimeError("simulated interruption")

    with pytest.raises(RuntimeError, match="interruption"):
        seed(db)
    with Session(db) as s:
        assert s.scalar(select(func.count()).select_from(Restaurant)) == 0
        assert s.scalar(select(func.count()).select_from(Dish)) == 0
