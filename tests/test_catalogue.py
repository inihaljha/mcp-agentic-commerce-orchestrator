from collections import Counter

import pytest
from pydantic import ValidationError
from twiggy.ingestion.validate import DishRecord, load


@pytest.fixture(scope="module")
def data():
    return load()


def test_original_catalogue(data):
    restaurants, dishes, intents = data
    assert (len(restaurants), len(dishes), len(intents)) == (120, 3000, 40)
    assert sum(not r.is_open for r in restaurants) == 9
    assert sum(d.spice_level == 0 for d in dishes) == 430
    assert sum(not d.allergens for d in dishes) == 875
    assert Counter(d.restaurant_id for d in dishes) == {r.id: 25 for r in restaurants}
    assert Counter(a for d in dishes for a in d.allergens) == {
        "dairy": 860,
        "gluten": 732,
        "soy": 375,
        "peanut": 372,
        "tree_nut": 348,
        "egg": 255,
        "shellfish": 191,
    }


def test_unresolved_intents_are_preserved(data):
    restaurants, dishes, intents = data
    by_id = {i.id: i for i in intents}
    assert "Spice House 7" in by_id[6].text
    assert all(r.name != "Spice House 7" for r in restaurants)
    assert "paneer biryanis" in by_id[5].text
    pune = {r.id for r in restaurants if r.city == "Pune"}
    assert not any(
        d.name.startswith("Paneer Biryani") and d.restaurant_id in pune for d in dishes
    )


@pytest.mark.parametrize(
    "bad", [None, ["unknown"], ["egg", None], [""], ["egg", "egg"], "peanut"]
)
def test_invalid_allergens(data, bad):
    row = data[1][0].model_dump()
    row["allergens"] = bad
    with pytest.raises(ValidationError):
        DishRecord.model_validate(row)


def test_missing_is_not_empty(data):
    row = data[1][0].model_dump()
    assert row.pop("allergens") == []
    with pytest.raises(ValidationError):
        DishRecord.model_validate(row)


def test_incomplete_egg_declaration(data):
    row = next(d for d in data[1] if d.veg_type == "egg").model_dump()
    row["allergens"] = []
    with pytest.raises(ValidationError):
        DishRecord.model_validate(row)
