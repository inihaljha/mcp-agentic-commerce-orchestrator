import hashlib
import os
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse

from twiggy.database.models import AccessToken, User

from .schemas import Token

PUBLIC = {"/api/auth/signup", "/api/auth/login", "/api/eval/token"}
DOCS = {"/docs", "/openapi.json", "/redoc"}
TTL = timedelta(hours=24)


@dataclass(frozen=True)
class Identity:
    user_id: str
    account_type: str
    token_hash: str


def digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("ascii")).hexdigest()


def issue(db: Session, user_id: str) -> Token:
    raw = secrets.token_urlsafe(32)
    db.add(
        AccessToken(
            token_hash=digest(raw), user_id=user_id, expires_at=datetime.now(UTC) + TTL
        )
    )
    return Token(token=raw)


def resolve(engine, raw: str) -> Identity | None:
    key = digest(raw)
    with Session(engine) as db:
        row = db.execute(
            select(User.id, User.account_type)
            .join(AccessToken)
            .where(
                AccessToken.token_hash == key,
                AccessToken.revoked_at.is_(None),
                AccessToken.expires_at > datetime.now(UTC),
            )
        ).one_or_none()
        return Identity(row.id, row.account_type, key) if row else None


class BearerMiddleware:
    """Authenticate each HTTP request, including future mounted MCP transports."""

    def __init__(self, app, engine):
        self.app = app
        self.engine = engine

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or (
            scope["method"] == "POST" and scope["path"] in PUBLIC
        ):
            return await self.app(scope, receive, send)
        if (
            scope["method"] == "GET"
            and scope["path"] in DOCS
            and os.getenv("TWIGGY_ENV") == "development"
        ):
            return await self.app(scope, receive, send)
        if (scope["method"], scope["path"]) in {
            ("GET", "/livez"),
            ("GET", "/healthz"),
            ("GET", "/review"),
            *(
                ("POST", "/review/" + x)
                for x in ("login", "details", "challenge", "verify", "logout")
            ),
        }:
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope).getlist("authorization")
        match = (
            re.fullmatch(
                r"Bearer ([A-Za-z0-9_-]{43})", headers[0], re.IGNORECASE | re.ASCII
            )
            if len(headers) == 1
            else None
        )
        identity = (
            await run_in_threadpool(resolve, self.engine, match[1]) if match else None
        )
        if not identity:
            response = JSONResponse(
                {"detail": "Invalid or missing bearer token"},
                401,
                headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
            )
            return await response(scope, receive, send)
        scope.setdefault("state", {})["identity"] = identity
        await self.app(scope, receive, send)
