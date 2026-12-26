import os

from sqlalchemy import create_engine, event, make_url


def engine_for(url: str | None = None):
    target = make_url(url or os.environ["DATABASE_URL"])
    if target.drivername in ("postgres", "postgresql"):
        target = target.set(drivername="postgresql+psycopg")
    engine = create_engine(target, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine
