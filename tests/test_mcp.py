"""MCP protocol, isolation and checkout integration tests."""

import asyncio
import socket
import time
from datetime import timedelta
from threading import Thread

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import update
from sqlalchemy.orm import Session
from test_checkout import ORIGIN, Flow
from twiggy.commerce.lifecycle import now
from twiggy.database.models import OrderConfirmation
from twiggy.main import create_app

TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}
ITEM = {"dish_id": "D0001"}


def account(client, **extra):
    r = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "budget": 4000,
            **extra,
        },
    )
    return {"Authorization": "Bearer " + r.json()["token"]}


def rpc(client, h, method="tools/list", **params):
    return client.post(
        "http://localhost:8000/mcp",
        headers={"Accept": "application/json, text/event-stream", **h},
        json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
    )


def call(client, h, name, args=None, *, error=False):
    r = rpc(client, h, "tools/call", name=name, arguments=args or {})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert result["isError"] == error, result
    return result["content"][0]["text"] if error else result["structuredContent"]


def test_transport(client):
    assert rpc(client, {}).status_code == 401
    assert rpc(client, {"Authorization": "Bearer bogus"}).status_code == 401
    h = account(client)
    assert rpc(client, {**h, "Origin": "https://untrusted.invalid"}).status_code == 403
    tools = rpc(client, h).json()["result"]["tools"]
    assert len(tools) == 8 and {t["name"] for t in tools} == TOOLS
    assert all(
        t["inputSchema"]["additionalProperties"] is False
        and t["outputSchema"]
        and t["description"]
        for t in tools
    )
    client.post("/api/auth/logout", headers=h)
    assert rpc(client, h).status_code == 401


@pytest.mark.parametrize(
    "name,args",
    [
        ("search_restaurants", {"city": "Delhi"}),
        ("search_restaurants", {"price_band": 4}),
        ("view_cart", {"user_id": "other"}),
        ("add_to_cart", {**ITEM, "price": 1}),
        ("add_to_cart", {**ITEM, "quantity": True}),
        ("add_to_cart", {**ITEM, "quantity": 0}),
        ("place_order", {"confirmation_id": "yes"}),
        ("place_order", {"approved": True}),
        ("get_menu", {"restaurant_id": "invalid"}),
        ("add_to_cart", {**ITEM, "expected_cart_version": 99}),
    ],
)
def test_bad_input(client, name, args):
    h = account(client)
    call(client, h, name, args, error=True)
    assert call(client, h, "view_cart")["items"] == []


@pytest.mark.parametrize(
    "profile,dish,reason",
    [
        ({}, "D0002", "Diet conflict"),
        ({"allergens": ["peanut"]}, "D0010", "Allergen conflict"),
        ({"budget": 342}, "D0001", "Budget exceeded"),
        ({}, "D0301", "Restaurant closed"),
        ({}, "D0026", "Outside delivery city"),
    ],
)
def test_guardrails(client, profile, dish, reason):
    h = account(client, **profile)
    assert reason in call(client, h, "add_to_cart", {"dish_id": dish}, error=True)


def test_budget_and_isolation(client):
    h = account(client)
    other = account(client)
    call(
        client,
        h,
        "add_to_cart",
        {**ITEM, "request_budget": {"amount": 343, "comparison": "LT"}},
        error=True,
    )
    assert call(client, h, "view_cart")["budget"] == 342
    proposal = {
        "proposed_items": [{**ITEM, "quantity": 1}],
        "requested_scope": "REQUEST_LIMIT",
        "requested_limit": 343,
        "expected_cart_version": 1,
    }
    assert (
        call(client, h, "preview_order", {"proposal": proposal})["status"] == "PENDING"
    )
    assert call(client, other, "add_to_cart", ITEM)["total"] == 343
    assert not call(client, h, "view_cart")["items"]
    assert (
        call(client, other, "add_to_cart", {**ITEM, "operation": "set", "quantity": 2})[
            "total"
        ]
        == 686
    )
    assert not call(client, other, "add_to_cart", {**ITEM, "operation": "remove"})[
        "items"
    ]


@pytest.mark.parametrize("quantity", [1, 6])
def test_evaluator_preview_is_not_authority(client, quantity):
    total = 343 * quantity
    h = account(client, budget=total)
    args = {**ITEM, "quantity": quantity}
    call(client, h, "add_to_cart", args)
    call(client, h, "add_to_cart", ITEM, error=True)
    preview = call(client, h, "preview_order")
    assert preview["cart"]["total"] == total
    assert preview["requires_second_confirmation"] == (total > 2000)
    ref = {"confirmation_id": preview["confirmation_id"]}
    for headers in (account(client), h, h):
        call(client, headers, "place_order", ref, error=True)
    call(client, h, "place_order", {**ref, "approved": True}, error=True)
    assert call(client, h, "view_cart")["total"] == total
    call(client, h, "add_to_cart", {**ITEM, "operation": "remove"})
    call(client, h, "place_order", ref, error=True)
    assert not call(client, h, "view_cart")["items"]


def test_approval_and_owner(client):
    h = account(client)
    call(client, h, "add_to_cart", ITEM)
    p = call(client, h, "preview_order")
    assert p["review_url"].endswith("/review?review_id=" + p["review_id"])
    args = {"confirmation_id": p["confirmation_id"]}
    call(client, h, "place_order", args, error=True)
    call(client, h, "place_order", {**args, "approved": True}, error=True)
    call(client, h, "add_to_cart", ITEM)
    call(client, h, "place_order", args, error=True)


@pytest.mark.parametrize("qty", [1, 6])
def test_checkout(client, qty, monkeypatch):
    monkeypatch.setenv("TWIGGY_REVIEW_ORIGIN", ORIGIN)
    monkeypatch.setenv("TWIGGY_SIM_SPEED", "1")
    client.base_url = ORIGIN
    f = Flow(client, qty)
    other = account(client)

    def preview():
        p = call(client, f.h, "preview_order")
        f.ref = p["review_id"]
        return {"confirmation_id": p["confirmation_id"]}

    args = preview()
    f.approve("ENROLL")
    f.approve("CHECKOUT")
    with Session(client.app.state.engine) as db, db.begin():
        db.execute(
            update(OrderConfirmation).values(expires_at=now() - timedelta(minutes=1))
        )
    call(client, f.h, "place_order", args, error=True)
    args = preview()
    f.approve("CHECKOUT")
    if qty == 6:
        call(client, f.h, "place_order", args, error=True)
        f.approve("HIGH_VALUE")
    call(client, other, "place_order", args, error=True)
    order = call(client, f.h, "place_order", args)
    call(client, f.h, "place_order", args, error=True)
    ref = {"order_id": order["order_id"]}
    for name in ["track_order", "cancel_order"]:
        call(client, other, name, ref, error=True)
    assert call(client, f.h, "track_order", ref)["status"] == "PLACED"
    assert call(client, f.h, "cancel_order", ref)["status"] == "CANCELLED"


def test_real_client(client):
    headers = account(client)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}/mcp"
        server = uvicorn.Server(
            uvicorn.Config(
                create_app(client.app.state.engine), log_level="error", ws="none"
            )
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()

        async def connect():
            async with (
                httpx.AsyncClient(headers=headers, trust_env=False) as http,
                streamable_http_client(url, http_client=http) as (reader, writer, _),
                ClientSession(reader, writer) as session,
            ):
                await session.initialize()
                assert {t.name for t in (await session.list_tools()).tools} == TOOLS
                result = await session.call_tool(
                    "search_restaurants", {"vegetarian": True}
                )
                rows = result.structuredContent["restaurants"]
                assert rows and all(
                    r["city"] == "Bengaluru" and r["is_open"] for r in rows
                )
                menu = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                assert menu.structuredContent["dishes"][0]["price"] == 343

        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            asyncio.run(connect())
        finally:
            server.should_exit = True
            thread.join(5)
