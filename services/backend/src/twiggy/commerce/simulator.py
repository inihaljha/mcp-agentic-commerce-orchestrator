"""Run separately with python -m twiggy.commerce.simulator using the API's DATABASE_URL."""

import logging
import time

from sqlalchemy.exc import OperationalError

from twiggy.database.session import engine_for

from .lifecycle import tick


def main():
    engine = engine_for()
    failures = 0
    try:
        while True:
            try:
                count = tick(engine)
                failures = 0
                if count < 50:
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
