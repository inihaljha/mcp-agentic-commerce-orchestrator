"""Evaluation-only ASGI wrapper. Record tool names, never arguments or bearer tokens."""

import asyncio
import json
import os
from pathlib import Path

from twiggy.main import create_app


def create_observed_app():
    trace = Path(os.environ["M6_TRACE"])
    if (
        os.environ["DATABASE_URL"]
        != "sqlite:///" + (trace.parent / "isolated.sqlite").as_posix()
    ):
        raise RuntimeError("Only a temporary evaluation database is allowed")
    app = create_app()

    def append(name):
        with trace.open("a", encoding="utf8") as out:
            out.write(name + "\n")

    trace_lock = asyncio.Lock()

    async def observed(scope, receive, send):
        if scope.get("path") != "/mcp" or scope.get("method") != "POST":
            return await app(scope, receive, send)
        body = bytearray()

        async def record():
            msg = await receive()
            if msg["type"] == "http.request":
                body.extend(msg["body"])
                if not msg.get("more_body"):
                    rpc = json.loads(body)
                    if rpc["method"] == "tools/call":
                        async with trace_lock:
                            await asyncio.to_thread(append, rpc["params"]["name"])
            return msg

        await app(scope, record, send)

    return observed
