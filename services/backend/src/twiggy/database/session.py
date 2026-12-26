import os

from sqlalchemy import create_engine, event, make_url


def engine_for(url: str | None = None):
    target = make_url(url or os.environ["DATABASE_URL"])
    if target.drivername in ("postgres", "postgresql"):
        target = target.set(drivername="postgresql+psycopg")
    if os.getenv("TWIGGY_REQUIRE_NEON_TLS") == "1":
        required = {
            "sslmode": "verify-full",
            "sslrootcert": "system",
            "channel_binding": "require",
        }
        if (
            target.drivername != "postgresql+psycopg"
            or not target.host
            or not target.host.endswith(".neon.tech")
            or target.host.split(".")[0].endswith("-pooler")
            or dict(target.query) != required
        ):
            raise ValueError(
                "Expected direct Neon PostgreSQL with verified system TLS and required channel binding"
            )
    engine = create_engine(target, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":

        @event.listens_for(engine, "connect")
        def foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

    return engine
