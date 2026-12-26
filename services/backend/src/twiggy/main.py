from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError
from starlette.routing import Route

from twiggy.auth.routes import router
from twiggy.auth.tokens import BearerMiddleware
from twiggy.commerce.routes import router as commerce_router
from twiggy.commerce.simulator import embedded
from twiggy.database.session import engine_for
from twiggy.mcp_server import Transport


def create_app(engine: Engine | None = None) -> FastAPI:
    engine = engine or engine_for()
    transport = Transport(engine)

    @asynccontextmanager
    async def lifespan(app):
        async with embedded(engine) as worker, transport.lifespan(app):
            app.state.simulator = worker
            yield

    app = FastAPI(title="Twiggy Genie", redirect_slashes=False, lifespan=lifespan)
    app.state.engine = engine
    app.router.routes.append(
        Route("/mcp", transport, methods=["GET", "POST", "DELETE"])
    )
    app.add_middleware(BearerMiddleware, engine=app.state.engine)
    from twiggy.commerce.checkout import router as payments

    app.include_router(payments)
    app.include_router(router)
    app.include_router(commerce_router)

    @app.get("/livez", include_in_schema=False)
    async def live():
        worker = app.state.simulator
        if worker is not None and not worker.is_alive():
            return JSONResponse(
                {"status": "unavailable"}, 503, headers={"Cache-Control": "no-store"}
            )
        return JSONResponse({"status": "ok"}, headers={"Cache-Control": "no-store"})

    @app.get("/healthz", include_in_schema=False)
    def health():
        headers = {"Cache-Control": "no-store"}
        try:
            with engine.connect() as connection:
                connection.execute(text("SELECT 1"))
        except SQLAlchemyError:
            return JSONResponse({"status": "unavailable"}, 503, headers=headers)
        return JSONResponse({"status": "ok"}, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # Never echo credentials, tokens or full request bodies on errors.
        return JSONResponse(
            {"detail": [{"loc": e["loc"], "type": e["type"]} for e in exc.errors()]},
            422,
        )

    return app
