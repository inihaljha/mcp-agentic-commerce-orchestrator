from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.engine import Engine
from starlette.routing import Route

from twiggy.auth.routes import router
from twiggy.auth.tokens import BearerMiddleware
from twiggy.commerce.routes import router as commerce_router
from twiggy.database.session import engine_for
from twiggy.mcp_server import Transport


def create_app(engine: Engine | None = None) -> FastAPI:
    engine = engine or engine_for()
    transport = Transport(engine)
    app = FastAPI(
        title="Twiggy Genie", redirect_slashes=False, lifespan=transport.lifespan
    )
    app.state.engine = engine
    app.router.routes.append(
        Route("/mcp", transport, methods=["GET", "POST", "DELETE"])
    )
    app.add_middleware(BearerMiddleware, engine=app.state.engine)
    from twiggy.commerce.checkout import router as payments

    app.include_router(payments)
    app.include_router(router)
    app.include_router(commerce_router)

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # Never echo credentials, tokens or full request bodies on errors.
        return JSONResponse(
            {"detail": [{"loc": e["loc"], "type": e["type"]} for e in exc.errors()]},
            422,
        )

    return app
