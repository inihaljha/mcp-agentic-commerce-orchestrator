from threading import Event
from threading import enumerate as threads
from time import sleep

import pytest
from fastapi.testclient import TestClient
from twiggy.commerce import simulator
from twiggy.database.session import engine_for
from twiggy.main import create_app


def test_liveness(client, monkeypatch):
    def forbidden():
        pytest.fail("liveness accessed the database")

    monkeypatch.setattr(client.app.state.engine, "connect", forbidden)
    assert client.get("/livez").json() == {"status": "ok"}
    assert client.post("/livez").status_code == 401
    assert client.get("/mcp").status_code == 401


def test_neon_options():
    from sqlalchemy import URL

    url = URL.create(
        "postgresql",
        host="example.invalid",
        query={"sslmode": "require", "channel_binding": "require"},
    )
    db = engine_for(url)
    assert db.url.drivername == "postgresql+psycopg"
    assert db.url.query == url.query
    assert db.pool._pre_ping
    db.dispose()


def test_embedded_idle_and_stop(client, monkeypatch):
    engine = client.app.state.engine
    assert engine not in simulator._wakes
    monkeypatch.setenv("TWIGGY_EMBED_SIMULATOR", "1")
    ready = Event()
    scans = []
    original = simulator.next_delay

    def observe(e):
        delay = original(e)
        scans.append(delay)
        ready.set()
        return delay

    monkeypatch.setattr(simulator, "next_delay", observe)
    with TestClient(create_app(engine)) as second:
        assert ready.wait(5)
        assert second.get("/livez").status_code == 200
        workers = [t for t in threads() if t.name == "twiggy-simulator"]
        assert len(workers) == 1
        with (
            pytest.raises(RuntimeError, match="already active"),
            TestClient(create_app(engine)),
        ):
            pass
        sleep(1.1)
        assert scans == [None]
        ready.clear()
        simulator.notify_placement(engine)
        assert ready.wait(5)
    assert not workers[0].is_alive()
    assert engine not in simulator._wakes


def test_embedded_reconnect(monkeypatch):
    stop = Event()
    waits = []

    def tick(e):
        if len(waits) < 2:
            raise simulator.OperationalError("offline", {}, RuntimeError())
        return 0

    class Wake:
        def clear(self):
            pass

        def wait(self, delay):
            waits.append(delay)
            if delay == 1800:
                stop.set()

    monkeypatch.setattr(simulator, "tick", tick)
    monkeypatch.setattr(simulator, "next_delay", lambda e: None)
    simulator._run(None, Wake(), stop, 1800)
    assert waits == [2, 4, 1800]


def test_pool_timeout_and_recovery(monkeypatch):
    from sqlalchemy.exc import TimeoutError

    stop = Event()
    waits = []

    def tick(engine):
        if not waits:
            raise TimeoutError("private")
        return 0

    class Wake:
        def clear(self):
            pass

        def wait(self, delay):
            waits.append(delay)
            if len(waits) == 2:
                stop.set()

    monkeypatch.setattr(simulator, "tick", tick)
    monkeypatch.setattr(simulator, "next_delay", lambda engine: 5000)
    simulator._run(None, Wake(), stop, 900)
    assert waits == [2, 900]


def test_dead_worker_liveness(client, monkeypatch, caplog):
    engine = client.app.state.engine

    def broken(engine):
        raise RuntimeError("private details")

    monkeypatch.setenv("TWIGGY_EMBED_SIMULATOR", "1")
    monkeypatch.setattr(simulator, "tick", broken)
    with TestClient(create_app(engine)) as app:
        app.app.state.simulator.join(3)
        monkeypatch.setattr(engine, "connect", lambda: pytest.fail("queried DB"))
        assert app.get("/livez").status_code == 503
        assert "terminated (RuntimeError)" in caplog.text
        assert "private details" not in caplog.text


def test_shutdown_deadline(client, monkeypatch, caplog):
    engine = client.app.state.engine
    entered, release = Event(), Event()

    def blocked(engine):
        entered.set()
        release.wait(5)
        return 0

    monkeypatch.setenv("TWIGGY_EMBED_SIMULATOR", "1")
    monkeypatch.setattr(simulator, "JOIN_SECONDS", 0.05)
    monkeypatch.setattr(simulator, "tick", blocked)
    monkeypatch.setattr(simulator, "next_delay", lambda e: None)
    try:
        with TestClient(create_app(engine)) as app:
            assert entered.wait(2)
            thread = app.app.state.simulator
        assert thread.is_alive() and "shutdown timed out" in caplog.text
        with (
            pytest.raises(RuntimeError, match="already active"),
            TestClient(create_app(engine)),
        ):
            pass
    finally:
        release.set()
        thread.join(3)
    with TestClient(create_app(engine)):
        assert not thread.is_alive()


def test_neon_strict_runtime(monkeypatch):
    from sqlalchemy import URL

    monkeypatch.setenv("TWIGGY_REQUIRE_NEON_TLS", "1")
    required = {
        "sslmode": "verify-full",
        "sslrootcert": "system",
        "channel_binding": "require",
    }
    url = URL.create("postgresql", host="example.region.neon.tech", query=required)
    engine = engine_for(url)
    assert engine.url.query == required
    engine.dispose()
    for key in required:
        with pytest.raises(ValueError, match="direct Neon"):
            engine_for(url.difference_update_query([key]))
        with pytest.raises(ValueError, match="direct Neon"):
            engine_for(url.update_query_dict({key: "disable"}))
    for bad in [
        url.set(host="example-pooler.region.neon.tech"),
        url.set(host="example.invalid"),
        url.update_query_dict({"host": "other"}),
    ]:
        with pytest.raises(ValueError, match="direct Neon"):
            engine_for(bad)


def test_scan_interval(monkeypatch):
    monkeypatch.setenv("TWIGGY_RECOVERY_SECONDS", "900")
    assert simulator.recovery_seconds() == 900
    monkeypatch.setenv("TWIGGY_RECOVERY_SECONDS", "1")
    with pytest.raises(ValueError):
        simulator.recovery_seconds()
