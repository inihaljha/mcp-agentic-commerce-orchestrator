import os

from sqlalchemy import create_engine, event


def engine_for(url: str | None = None):
    engine = create_engine(url or os.environ["DATABASE_URL"])
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine
