"""Run from the project root after alembic upgrade head."""

from pathlib import Path
from statistics import median

from sqlalchemy import insert, select
from sqlalchemy.engine import Engine

from twiggy.database.models import CityReference, Dish, DishAllergen, Restaurant
from twiggy.database.session import engine_for

from .validate import SOURCE, load


def seed(engine: Engine, root: Path = SOURCE) -> int:
    restaurants, dishes, _ = load(root)
    references = []
    for city in sorted({r.city for r in restaurants}):
        local = [r for r in restaurants if r.city == city]
        references.append(
            {
                "city": city,
                "lat": round(median(r.lat for r in local), 6),
                "lng": round(median(r.lng for r in local), 6),
                "dataset": "twiggy_genie_v1",
            }
        )

    batches = [
        (Restaurant, [r.model_dump() for r in restaurants]),
        (CityReference, references),
        (
            Dish,
            [
                dict(
                    d.model_dump(exclude={"allergens"}),
                    declared_allergen_count=len(d.allergens),
                )
                for d in dishes
            ],
        ),
        (
            DishAllergen,
            [{"dish_id": d.id, "allergen": a} for d in dishes for a in d.allergens],
        ),
    ]
    # Refuse to overwrite a divergent catalogue or merge incomplete allergen data.
    with engine.begin() as conn:
        existing = False
        for model, rows in batches:
            table = model.__table__
            current = conn.execute(select(table)).mappings().all()
            if not current:
                continue
            existing = True
            keys = [column.name for column in table.primary_key]

            def by_key(items, keys=keys):
                return {tuple(row[k] for k in keys): dict(row) for row in items}

            if by_key(current) != by_key(rows):
                raise ValueError(f"Catalogue drift in {table.name}")
        if existing:
            for model, _ in batches:
                if conn.execute(select(model.__table__).limit(1)).first() is None:
                    raise ValueError("Partial catalogue")
            return 0
        for model, rows in batches:
            conn.execute(insert(model.__table__), rows)
    return len(restaurants) + len(dishes)


if __name__ == "__main__":
    print(f"Inserted {seed(engine_for())} catalogue records")
