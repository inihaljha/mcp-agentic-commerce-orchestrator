import os
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, make_url
from sqlalchemy.schema import CreateSchema, DropSchema
from twiggy.database.session import engine_for
from twiggy.ingestion.seed import seed
from twiggy.main import create_app


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    path = tmp_path_factory.mktemp("auth") / "seed.sqlite"
    url = "sqlite:///" + path.as_posix()
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("DATABASE_URL", url)
        command.upgrade(Config("alembic.ini"), "head")
    engine = engine_for(url)
    seed(engine)
    engine.dispose()
    return path


@pytest.fixture
def client(template, tmp_path):
    import shutil

    path = shutil.copyfile(template, tmp_path / "auth.sqlite")
    engine = engine_for("sqlite:///" + path.as_posix())
    with TestClient(create_app(engine)) as c:
        yield c
    engine.dispose()


@pytest.fixture
def db(tmp_path, monkeypatch):
    url = os.getenv("POSTGRES_TEST_DATABASE_URL")
    admin = None
    if url:
        parsed = make_url(url)
        assert parsed.get_backend_name() == "postgresql" and parsed.database.endswith(
            "_test"
        )
        schema = "foundation_" + uuid4().hex
        admin = engine_for(url)
        with admin.begin() as c:
            c.execute(CreateSchema(schema))
        url = parsed.update_query_dict(
            {"options": "-csearch_path=" + schema}
        ).render_as_string(hide_password=False)
    else:
        url = "sqlite:///" + (tmp_path / "db.sqlite").as_posix()
    monkeypatch.setenv("DATABASE_URL", url)
    engine = engine_for(url)
    try:
        assert not inspect(engine).get_table_names()
        yield engine
    finally:
        engine.dispose()
        if admin:
            with admin.begin() as c:
                c.execute(DropSchema(schema, cascade=True))
            admin.dispose()
