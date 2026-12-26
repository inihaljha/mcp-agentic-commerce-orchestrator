"""Standalone or opt-in embedded order simulator."""

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from threading import Event, Lock, Thread

from sqlalchemy import select
from sqlalchemy.exc import InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

from twiggy.database.models import Order
from twiggy.database.session import engine_for

from . import lifecycle
from .lifecycle import tick

# Each API instance has its own engine. The database owns all durable deadlines.
_wakes = {}
_workers = {}
JOIN_SECONDS = 10
logger = logging.getLogger(__name__)


def recovery_seconds():
    interval = int(os.getenv("TWIGGY_RECOVERY_SECONDS", "1800"))
    if not 900 <= interval <= 3600:
        raise ValueError("TWIGGY_RECOVERY_SECONDS must be 900 to 3600")
    return interval


_lock = Lock()


def notify_placement(engine):
    with _lock:
        wake = _wakes.get(engine)
        if wake is not None:
            wake.set()


def next_delay(engine):
    with Session(engine) as db:
        row = db.execute(
            select(Order.next_transition_at)
            .where(Order.status.in_(lifecycle.STEPS))
            .order_by(Order.next_transition_at.asc().nulls_first())
            .limit(1)
        ).first()
    if row is None:
        return None
    if row[0] is None:
        return 1
    # An already due row may briefly be locked by another worker.
    return max(0.2, (lifecycle.utc(row[0]) - lifecycle.now()).total_seconds())


def _run(engine, wake, stop, recovery):
    failures = 0
    while not stop.is_set():
        # Clear before scanning so commits during the scan remain signalled.
        wake.clear()
        if stop.is_set():
            return
        try:
            count = tick(engine)
            if stop.is_set():
                return
            delay = 0 if count == lifecycle.BATCH_SIZE else next_delay(engine)
            # Another process may commit an earlier order without signalling us.
            delay = recovery if delay is None else min(delay, recovery)
            failures = 0
        except (OperationalError, PoolTimeout, InterfaceError) as exc:
            if isinstance(exc, InterfaceError) and not exc.connection_invalidated:
                raise
            failures += 1
            delay = min(30, 2 ** min(failures, 5))
            logging.getLogger(__name__).warning(
                "Simulator connection unavailable. Retrying in %s seconds.", delay
            )
        wake.wait(delay)


def _supervise(engine, wake, stop, recovery):
    try:
        _run(engine, wake, stop, recovery)
    except Exception as exc:  # noqa: BLE001 - redact errors at thread boundary, never retry here
        # Never log connection strings, SQL parameters or request data.
        logger.error("Embedded simulator terminated (%s)", type(exc).__name__)
    else:
        if not stop.is_set():
            logger.error("Embedded simulator exited unexpectedly")


@asynccontextmanager
async def embedded(engine):
    if os.getenv("TWIGGY_EMBED_SIMULATOR") != "1":
        yield
        return
    lifecycle.speed()
    wake, stop = Event(), Event()
    worker = Thread(
        target=_supervise,
        args=(engine, wake, stop, recovery_seconds()),
        name="twiggy-simulator",
        daemon=True,
    )
    with _lock:
        if engine in _workers and _workers[engine].is_alive():
            raise RuntimeError("Simulator already active for this engine")
        worker.start()
        _wakes[engine] = wake
        _workers[engine] = worker
    try:
        yield worker
    finally:
        stop.set()
        wake.set()
        await asyncio.to_thread(worker.join, JOIN_SECONDS)
        with _lock:
            if worker.is_alive():
                logger.error("Embedded simulator shutdown timed out")
            elif _workers.get(engine) is worker:
                del _workers[engine]
                del _wakes[engine]


def main():
    engine = engine_for()
    failures = 0
    try:
        while True:
            try:
                count = tick(engine)
                failures = 0
                if count < lifecycle.BATCH_SIZE:
                    time.sleep(1)
            except OperationalError:
                failures += 1
                # A managed database may take minutes to restart.
                delay = min(30, 2 ** min(failures, 5))
                engine.dispose()
                logging.getLogger(__name__).warning(
                    "Simulator database unavailable. Retrying in %s seconds.", delay
                )
                time.sleep(delay)
    except KeyboardInterrupt:
        pass
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
