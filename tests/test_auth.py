from datetime import UTC, datetime, timedelta
from hashlib import sha256

import pytest
from argon2 import PasswordHasher
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session
from twiggy.database.models import (
    AccessToken,
    Address,
    CityReference,
    ProfileAllergen,
    User,
)

P = {"city": "Delhi", "budget": 500, "diet": "veg", "allergens": ["peanut"]}
C = {"email": "user@example.com", "password": "example secret passphrase"}
A = {"address_text": "Test destination", "city": "Delhi", "lat": 28.61, "lng": 77.21}
E = "/api/eval/token"


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def signup(client, email=C["email"]):
    r = client.post("/api/auth/signup", json={**P, **C, "email": email})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def test_password_and_token_storage(client):
    raw = signup(client)
    with Session(client.app.state.engine) as db:
        user = db.scalar(select(User))
        assert user.password_hash.startswith("$argon2id$")
        assert PasswordHasher().verify(user.password_hash, C["password"])
        assert db.get(AccessToken, raw) is None
        assert db.get(AccessToken, sha256(raw.encode()).hexdigest()).user_id == user.id
    assert (
        client.post(
            "/api/auth/signup", json={**P, **C, "email": C["email"].upper()}
        ).status_code
        == 409
    )
    assert (
        client.post(
            "/api/auth/login", json={**C, "password": "wrong password"}
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/api/auth/login", json={**C, "email": "unknown@example.org"}
        ).status_code
        == 401
    )
    r = client.post("/api/auth/login", json=C)
    assert r.status_code == 200 and r.json()["token"] != raw
    assert r.headers["cache-control"] == "no-store"
    assert client.post("/api/auth/logout", headers=auth(raw)).status_code == 204
    assert client.get("/api/profile", headers=auth(raw)).status_code == 401
    assert client.get("/api/profile", headers=auth(r.json()["token"])).json() == P


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_evaluator(client, diet):
    data = {**P, "diet": diet}
    r = client.post(E, json=data)
    assert r.status_code == 200 and set(r.json()) == {"token"}
    h = auth(r.json()["token"])
    assert client.get("/api/profile", headers=h).json() == data
    (addr,) = client.get("/api/addresses", headers=h).json()
    assert addr["simulated"] and addr["is_default"] and addr["address_text"] is None
    assert (addr["lat"], addr["lng"]) == (28.62273, 77.215905)
    assert client.post("/api/addresses", headers=h, json=A).status_code == 403
    assert client.put("/api/profile", headers=h, json=P).status_code == 403


def test_fresh_users_and_expiry(client):
    tokens = [client.post(E, json=P).json()["token"] for _ in range(2)]
    assert tokens[0] != tokens[1]
    with Session(client.app.state.engine) as db:
        assert len(set(db.scalars(select(AccessToken.user_id)))) == 2
        assert len(set(db.scalars(select(Address.user_id)))) == 2
        db.execute(
            update(AccessToken)
            .where(AccessToken.token_hash == sha256(tokens[0].encode()).hexdigest())
            .values(expires_at=datetime.now(UTC) - timedelta(seconds=1))
        )
        db.commit()
    assert client.get("/api/profile", headers=auth(tokens[0])).status_code == 401
    assert client.get("/api/profile", headers=auth(tokens[1])).status_code == 200


def test_invalid_bearer(client):
    for h in [
        {},
        auth("a" * 43),
        {"Authorization": "Basic abc"},
        [("Authorization", "Bearer abc")] * 2,
    ]:
        r = client.get("/api/profile", headers=h)
        assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize(
    "bad",
    [
        {"diet": "egg"},
        {"diet": "Jain"},
        {"city": "Atlantis"},
        {"budget": -1},
        {"budget": True},
        {"budget": 2**31},
        {"budget": "500"},
        {"budget": None},
        {"allergens": ["fish"]},
        {"allergens": ["soy", "soy"]},
        {"allergens": ["peanut", "unknown"]},
        {"allergens": None},
        {"user_id": "other"},
    ],
)
def test_invalid_eval(client, bad):
    assert client.post(E, json={**P, **bad}).status_code == 422
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 0


def test_incomplete(client):
    for field in P:
        assert (
            client.post(E, json={k: v for k, v in P.items() if k != field}).status_code
            == 422
        )
    r = client.post("/api/auth/signup", json={**C, **P, "password": "hidden"})
    assert r.status_code == 422 and "hidden" not in r.text
    assert (
        client.post("/api/auth/signup", json={**C, **P, "email": "invalid"}).status_code
        == 422
    )
    with client.app.state.engine.begin() as db:
        db.execute(delete(CityReference))
    assert client.post(E, json=P).status_code == 503


def test_profile_isolation_and_budget(client):
    a = auth(signup(client))
    b = auth(signup(client, "second@example.org"))
    changed = {**P, "budget": 3000, "allergens": ["soy"], "diet": "eggetarian"}
    assert client.put("/api/profile", headers=a, json=changed).json() == changed
    assert (
        client.put(
            "/api/profile", headers=a, json={**P, "user_id": "foreign"}
        ).status_code
        == 422
    )
    assert (
        client.put(
            "/api/profile", headers=a, json={**P, "allergens": ["unrecognized"]}
        ).status_code
        == 422
    )
    assert client.get("/api/profile", headers=b).json() == P
    assert client.get("/api/profile", headers=a).json() == changed
    assert (
        client.put("/api/profile", headers=a, json={**changed, "budget": 0}).json()[
            "budget"
        ]
        == 0
    )
    assert (
        client.put("/api/profile", headers=a, json={**changed, "budget": None}).json()[
            "budget"
        ]
        is None
    )
    with client.app.state.engine.begin() as db:
        db.execute(delete(ProfileAllergen))
    assert client.get("/api/profile", headers=a).status_code == 409


def test_owned_addresses(client):
    a = auth(signup(client))
    b = auth(signup(client, "other@example.org"))
    url = "/api/addresses"
    one = client.post(url, json=A, headers=a).json()
    assert one["is_default"] and not one["simulated"]
    path = url + "/" + one["id"]
    assert client.get(url, headers=b).json() == []
    assert client.put(path, json=A, headers=b).status_code == 404
    assert client.delete(path, headers=b).status_code == 404
    assert (
        client.put(path, json={**A, "address_text": "Edited"}, headers=a).json()[
            "version"
        ]
        == 2
    )
    two = client.post(url, json={**A, "is_default": True}, headers=a).json()
    assert [x["id"] for x in client.get(url, headers=a).json() if x["is_default"]] == [
        two["id"]
    ]
    assert client.delete(url + "/" + two["id"], headers=a).status_code == 204
    assert client.get(url, headers=a).json()[0]["is_default"]
    for bad in [
        {"address_text": " "},
        {"lat": 91},
        {"lng": -181},
        {"simulated": True},
        {"user_id": "foreign"},
    ]:
        assert client.post(url, json={**A, **bad}, headers=a).status_code == 422


def test_identity_on_mounted_transport(client):
    # Exercise middleware across a mount without implementing an MCP server.
    from starlette.responses import JSONResponse

    async def probe(scope, receive, send):
        who = scope["state"]["identity"]
        await JSONResponse({"subject": who.user_id})(scope, receive, send)

    client.app.mount("/probe", probe)
    token = client.post(E, json={**P, "allergens": [], "budget": 0}).json()["token"]
    with Session(client.app.state.engine) as db:
        subject = db.scalar(select(User.id))
    assert client.post("/probe/", headers=auth(token)).json() == {"subject": subject}
    assert client.post("/api/auth/logout", headers=auth(token)).status_code == 204
    assert client.post("/probe/", headers=auth(token)).status_code == 401


@pytest.mark.parametrize("path", ["/docs", "/openapi.json", "/redoc"])
def test_documentation_access(client, monkeypatch, path):
    monkeypatch.delenv("TWIGGY_ENV", raising=False)
    assert client.get(path).status_code == 401
    monkeypatch.setenv("TWIGGY_ENV", "production")
    assert client.get(path).status_code == 401
    monkeypatch.setenv("TWIGGY_ENV", "development")
    response = client.get(path)
    assert response.status_code == 200
    if path == "/openapi.json":
        assert "/api/profile" in response.json()["paths"]
    else:
        assert "/openapi.json" in response.text
    assert client.post(path).status_code == 401


@pytest.mark.parametrize("headers", [{}, auth("x" * 43)])
def test_development_keeps_protected_routes_private(client, monkeypatch, headers):
    monkeypatch.setenv("TWIGGY_ENV", "development")
    for path in ["/api/profile", "/api/addresses", "/docs/private", E]:
        assert client.get(path, headers=headers).status_code == 401
    assert client.post("/api/auth/logout", headers=headers).status_code == 401
    assert client.post(E, json={}).status_code == 422
    assert client.post(E, json=P).status_code == 200
