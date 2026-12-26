import hashlib
import json
import os
import secrets
from datetime import timedelta
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

import webauthn as wa
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    UserVerificationRequirement,
)

from twiggy.auth.routes import DB, Who
from twiggy.auth.schemas import Credentials
from twiggy.auth.service import authenticate
from twiggy.auth.tokens import digest
from twiggy.commerce.simulator import notify_placement
from twiggy.database.models import (
    AccessToken,
    Address,
    Authenticator,
    AuthorizationChallenge,
    AuthorizationEvent,
    CartItem,
    Dish,
    DishAllergen,
    HumanSession,
    Order,
    OrderConfirmation,
    OrderItem,
    Restaurant,
)
from twiggy.ingestion.validate import Record

from . import lifecycle as life
from .cart import active
from .confirmation import SECOND_APPROVAL_THRESHOLD, snapshot
from .schemas import RestaurantView
from .state import invalidate, lock_user

router = APIRouter()
COOKIE = "__Host-twiggy"


class Place(Record):
    confirmation_id: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


class Review(Record):
    review_id: str = Field(pattern=r"^[A-Za-z0-9_-]{32}$")


class Begin(Review):
    purpose: Literal["CHECKOUT", "HIGH_VALUE", "ENROLL"]


class Finish(Begin):
    challenge: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    credential: dict


def check(ok, code=403):
    if not ok:
        raise HTTPException(
            code, "Authorization denied" if code == 403 else "Stale confirmation"
        )


def origin():
    value = os.getenv("TWIGGY_REVIEW_ORIGIN", "https://localhost:8000")
    u = urlsplit(value)
    check(
        u.scheme == "https"
        and u.hostname
        and not u.username
        and value == "https://" + u.netloc
    )
    return value, u.hostname


def browser(request, response):
    check(
        request.headers.getlist("origin") == [origin()[0]]
        and "authorization" not in request.headers
    )
    response.headers["Cache-Control"] = "no-store"


@router.post("/review/login")
def login(data: Credentials, request: Request, response: Response, db: DB):
    browser(request, response)
    with db.begin():
        user = authenticate(db, data)
        raw, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        at = life.now()
        db.add(
            HumanSession(
                session_hash=digest(raw),
                csrf_hash=digest(csrf),
                user_id=user.id,
                created_at=at,
                expires_at=at + timedelta(minutes=10),
            )
        )
    response.set_cookie(
        COOKIE, raw, secure=True, httponly=True, samesite="strict", max_age=600
    )
    return {"csrf": csrf}


def trusted(db, request, response):
    browser(request, response)
    raw = request.cookies.get(COOKIE, "")
    csrf = request.headers.get("x-csrf-token", "")
    check(raw.isascii() and csrf.isascii())
    uid = db.scalar(
        select(HumanSession.user_id).where(HumanSession.session_hash == digest(raw))
    )
    check(uid)
    profile = lock_user(db, uid)
    s = db.get(HumanSession, digest(raw), with_for_update=True)
    check(
        s
        and not s.revoked_at
        and life.utc(s.expires_at) > life.now()
        and secrets.compare_digest(s.csrf_hash, digest(csrf))
    )
    return s, profile


@router.post("/review/logout")
def logout(request: Request, response: Response, db: DB):
    with db.begin():
        s, _ = trusted(db, request, response)
        s.revoked_at = life.now()
    response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")


def current(db, profile, condition):
    uid = profile.user_id
    cart = active(db, uid)
    ids = list(
        db.scalars(
            select(CartItem.dish_id)
            .where(CartItem.cart_id == cart.id)
            .order_by(CartItem.dish_id)
            .with_for_update()
        )
    )
    for model, predicate in [
        (Address, Address.user_id == uid),
        (Restaurant, Restaurant.id == cart.restaurant_id),
        (Dish, Dish.id.in_(ids)),
        (DishAllergen, DishAllergen.dish_id.in_(ids)),
    ]:
        list(
            db.scalars(
                select(model)
                .where(predicate)
                .order_by(*model.__table__.primary_key.columns)
                .with_for_update()
            )
        )
    c = db.scalar(
        select(OrderConfirmation)
        .where(condition, OrderConfirmation.user_id == uid)
        .with_for_update()
    )
    check(
        c
        and c.originating_token_hash
        and not c.invalidated_at
        and not c.consumed_at
        and not c.proposal_id
        and life.utc(c.expires_at) > life.now(),
        409,
    )
    token = db.get(AccessToken, c.originating_token_hash, with_for_update=True)
    check(
        token
        and token.user_id == uid
        and not token.revoked_at
        and life.utc(token.expires_at) > life.now()
    )
    basket, address, eta, fp = snapshot(db, profile)
    check(
        (cart.id, cart.version, fp) == (c.cart_id, c.cart_version, c.snapshot_hash), 409
    )
    events = list(
        db.scalars(
            select(AuthorizationEvent)
            .where(AuthorizationEvent.confirmation_token_hash == c.token_hash)
            .order_by(AuthorizationEvent.purpose)
            .with_for_update()
        )
    )
    purposes = ["CHECKOUT"] + (
        ["HIGH_VALUE"] if basket.total > SECOND_APPROVAL_THRESHOLD else []
    )
    check([e.purpose for e in events] == purposes[: len(events)])
    for e in events:
        ch = db.get(AuthorizationChallenge, e.challenge_hash)
        s = db.get(HumanSession, ch.session_hash)
        key = db.get(Authenticator, e.credential_id)
        check(
            ch.consumed_at
            and not ch.invalidated_at
            and not s.revoked_at
            and not key.revoked_at
            and not e.revoked_at
            and not e.consumed_at
            and life.utc(e.expires_at) > life.now()
            and e.snapshot_hash == fp
        )
    return (
        c,
        cart,
        basket,
        address,
        eta,
        events,
        (purposes[len(events)] if len(events) < len(purposes) else None),
    )


def review(db, request, response, data):
    s, profile = trusted(db, request, response)
    c, _, basket, address, eta, _, stage = current(
        db, profile, OrderConfirmation.review_id == data.review_id
    )
    keys = list(
        db.scalars(
            select(Authenticator).where(
                Authenticator.user_id == s.user_id, Authenticator.revoked_at.is_(None)
            )
        )
    )
    return (
        s,
        c,
        keys,
        {
            "cart": basket,
            "destination": address,
            "eta_minutes": eta,
            "restaurant": db.get(Restaurant, basket.restaurant_id).name,
            "stage": stage if keys else "ENROLL",
        },
    )


@router.post("/review/details")
def details(data: Review, request: Request, response: Response, db: DB):
    with db.begin():
        return review(db, request, response, data)[3]


@router.post("/review/challenge")
def begin(data: Begin, request: Request, response: Response, db: DB):
    with db.begin():
        s, c, keys, info = review(db, request, response, data)
        check(info["stage"] == data.purpose)
        value, rp = origin()
        enroll = data.purpose == "ENROLL"
        uv = UserVerificationRequirement.REQUIRED
        if enroll:
            options = wa.generate_registration_options(
                challenge=secrets.token_bytes(32),
                rp_id=rp,
                rp_name="Twiggy Genie",
                user_name=s.user_id,
                user_id=s.user_id.encode(),
                authenticator_selection=AuthenticatorSelectionCriteria(
                    user_verification=uv
                ),
            )
        else:
            options = wa.generate_authentication_options(
                challenge=secrets.token_bytes(32),
                rp_id=rp,
                user_verification=uv,
                allow_credentials=[
                    PublicKeyCredentialDescriptor(
                        id=wa.base64url_to_bytes(k.credential_id)
                    )
                    for k in keys
                ],
            )
        result = json.loads(wa.options_to_json(options))
        at = life.now()
        db.add(
            AuthorizationChallenge(
                challenge_hash=digest(result["challenge"]),
                session_hash=s.session_hash,
                user_id=s.user_id,
                purpose=data.purpose,
                target_id=None if enroll else c.token_hash,
                snapshot_hash=None if enroll else c.snapshot_hash,
                origin=value,
                rp_id=rp,
                created_at=at,
                expires_at=at + timedelta(seconds=90),
            )
        )
        return result


@router.post("/review/verify")
def verify(data: Finish, request: Request, response: Response, db: DB):
    with db.begin():
        s, c, keys, info = review(db, request, response, data)
        ch = db.get(
            AuthorizationChallenge, digest(data.challenge), with_for_update=True
        )
        check(
            ch
            and not ch.consumed_at
            and not ch.invalidated_at
            and ch.session_hash == s.session_hash
            and ch.purpose == data.purpose == info["stage"]
            and (ch.origin, ch.rp_id) == origin()
            and life.utc(ch.expires_at) > life.now()
        )
        enroll = ch.purpose == "ENROLL"
        check(
            enroll
            or (ch.target_id, ch.snapshot_hash) == (c.token_hash, c.snapshot_hash)
        )
        key = next(
            (k for k in keys if k.credential_id == data.credential.get("id")), None
        )
        check(enroll or key)
        try:
            client = json.loads(
                wa.base64url_to_bytes(data.credential["response"]["clientDataJSON"])
            )
            if client.get("crossOrigin", False) or "topOrigin" in client:
                raise ValueError
            args = {
                "credential": data.credential,
                "expected_challenge": wa.base64url_to_bytes(data.challenge),
                "expected_origin": ch.origin,
                "expected_rp_id": ch.rp_id,
                "require_user_verification": True,
            }
            if enroll:
                reg = wa.verify_registration_response(**args)
            else:
                auth = wa.verify_authentication_response(
                    **args,
                    credential_public_key=key.public_key,
                    credential_current_sign_count=key.sign_count,
                )
        except Exception:  # noqa: BLE001 - fail closed on malformed authenticator input
            raise HTTPException(403, "Invalid authenticator response") from None
        at = life.now()
        check(at < min(map(life.utc, [s.expires_at, c.expires_at, ch.expires_at])))
        ch.consumed_at = at
        if enroll:
            db.add(
                Authenticator(
                    credential_id=data.credential["id"],
                    user_id=s.user_id,
                    public_key=reg.credential_public_key,
                    sign_count=reg.sign_count,
                    created_at=at,
                )
            )
        else:
            key.sign_count = auth.new_sign_count
            db.add(
                AuthorizationEvent(
                    id=str(uuid4()),
                    challenge_hash=ch.challenge_hash,
                    user_id=s.user_id,
                    credential_id=key.credential_id,
                    assertion_hash=hashlib.sha256(
                        wa.base64url_to_bytes(data.credential["response"]["signature"])
                    ).hexdigest(),
                    purpose=ch.purpose,
                    target_id=c.token_hash,
                    confirmation_token_hash=c.token_hash,
                    snapshot_hash=c.snapshot_hash,
                    created_at=at,
                    expires_at=min(at + timedelta(minutes=3), life.utc(c.expires_at)),
                )
            )
        try:
            db.flush()
        except IntegrityError:
            raise HTTPException(409, "Already used") from None
    return {"recorded": data.purpose}


@router.post("/api/orders")
def place(data: Place, db: DB, who: Who) -> life.Tracking:
    with db.begin():
        profile = lock_user(db, who.user_id)
        c, cart, b, address, eta, events, stage = current(
            db, profile, OrderConfirmation.token_hash == digest(data.confirmation_id)
        )
        check(
            who.account_type == "regular"
            and c.originating_token_hash == who.token_hash
            and not stage
        )
        at = life.now()
        check(
            at < life.utc(c.expires_at)
            and all(at < life.utc(e.expires_at) for e in events)
        )
        c.consumed_at = at
        for e in events:
            e.consumed_at = at
        cart.active = False
        cart.updated_at = at
        restaurant = RestaurantView.model_validate(
            db.get(Restaurant, b.restaurant_id), from_attributes=True
        )
        order = Order(
            id=str(uuid4()),
            user_id=who.user_id,
            cart_id=b.id,
            restaurant_id=b.restaurant_id,
            status="PLACED",
            total=b.total,
            address_snapshot=address.model_dump(),
            eta_minutes=eta,
            created_at=at,
            confirmation_token_hash=c.token_hash,
            snapshot_hash=c.snapshot_hash,
            restaurant_snapshot=restaurant.model_dump(),
            budget_snapshot=b.model_dump(
                include={"default_budget", "request_budget", "effective_budget"}
            ),
        )
        db.add(order)
        db.flush()
        for line in b.items:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=line.dish.id,
                    dish_name=line.dish.name,
                    quantity=line.quantity,
                    unit_price=line.dish.price,
                    dish_snapshot=line.dish.model_dump(),
                )
            )
        life.record(db, order, "PLACED", at, life.speed())
        invalidate(db, who.user_id)
        result = life.view(db, order)
    # A rollback must never wake a scheduler for a nonexistent order.
    notify_placement(db.get_bind())
    return result


@router.get("/review", response_class=HTMLResponse)
def page():
    nonce = secrets.token_urlsafe(24)
    return HTMLResponse(
        PAGE.replace("NONCE", nonce),
        headers={
            "Cache-Control": "no-store",
            "Referrer-Policy": "no-referrer",
            "Content-Security-Policy": f"default-src 'none'; script-src 'nonce-{nonce}'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
        },
    )


PAGE = r"""<!doctype html><meta charset=utf-8><title>Twiggy Genie review</title>
<h1>Review your order</h1>
<form id=login><input id=email type=email placeholder=Email required><input id=pw type=password placeholder=Password required><button>Sign in</button></form>
<pre id=summary></pre><button id=approve hidden></button><button id=revoke hidden>Revoke approvals</button><p id=message></p>
<script nonce="NONCE">
const el=id=>document.getElementById(id), button=el('approve'), review_id=new URLSearchParams(location.search).get('review_id');
let csrf='',purpose;
async function post(path,data){
 const res=await fetch('/review/'+path,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(data)});
 if(!res.ok)throw Error('Request declined. Check login, preview and expiration.');
 return res.json()
}
function error(e){el('message').textContent=e.message}
async function refresh(){
 button.hidden=true;
 const d=await post('details',{review_id});
 purpose=d.stage;
 el('summary').textContent=[d.restaurant,...d.cart.items.map(x=>x.quantity+' × '+x.dish.name+' ₹'+x.subtotal),
 'Delivery: '+d.destination.address_text+', '+d.destination.city,'ETA: '+d.eta_minutes+' min',
 'Budget: '+(d.cart.effective_budget??'unset'),'Total: ₹'+d.cart.total,
 d.cart.total>2000?'Two separate approvals required':'One approval required'].join('\n');
 button.textContent=({ENROLL:'Register a passkey',CHECKOUT:'Approve order ₹'+d.cart.total,HIGH_VALUE:'Confirm again — high value ₹'+d.cart.total})[purpose]||'';
 button.hidden=!purpose;
 el('message').textContent=purpose?'':'Approved. Return to your ordering assistant to place the order.';
}
el('login').onsubmit=async e=>{e.preventDefault();try{
 csrf=(await post('login',{email:el('email').value,password:el('pw').value})).csrf;
 el('pw').value='';el('login').hidden=true;el('revoke').hidden=false;await refresh()
}catch(e){error(e)}};
el('revoke').onclick=async()=>{await post('logout',{});location.reload()};
button.onclick=async e=>{if(!e.isTrusted||button.disabled)return;button.disabled=true;
try{
 const options=await post('challenge',{review_id,purpose});
 const credential=purpose==='ENROLL'?await navigator.credentials.create({publicKey:PublicKeyCredential.parseCreationOptionsFromJSON(options)}):await navigator.credentials.get({publicKey:PublicKeyCredential.parseRequestOptionsFromJSON(options)});
 await post('verify',{review_id,purpose,challenge:options.challenge,credential:credential.toJSON()});
 await refresh()
}catch(e){error(e)}finally{button.disabled=false}};
</script>"""
