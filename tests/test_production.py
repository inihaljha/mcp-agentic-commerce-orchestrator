from sqlalchemy.exc import OperationalError
from twiggy.commerce import simulator
from twiggy.database.session import engine_for


def test_health_only_get(client, monkeypatch):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.post("/healthz").status_code == 401
    assert client.get("/api/profile").status_code == 401

    def offline():
        raise OperationalError("private", {}, RuntimeError())

    monkeypatch.setattr(client.app.state.engine, "connect", offline)
    response = client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}


def test_provider_database_url():
    for scheme in ("postgres", "postgresql", "postgresql+psycopg"):
        engine = engine_for(f"{scheme}://localhost/test?sslmode=verify-full")
        assert engine.url.drivername == "postgresql+psycopg"
        assert engine.url.query["sslmode"] == "verify-full"
        engine.dispose()


def test_worker_recovers(monkeypatch):
    delays = []

    def tick(engine):
        if len(delays) < 6:
            raise OperationalError("private", {}, RuntimeError())
        if len(delays) == 6:
            return 0
        raise KeyboardInterrupt

    monkeypatch.setenv("DATABASE_URL", "sqlite://")
    monkeypatch.setattr(simulator, "tick", tick)
    monkeypatch.setattr(simulator.time, "sleep", delays.append)
    simulator.main()
    assert delays == [2, 4, 8, 16, 30, 30, 1]
