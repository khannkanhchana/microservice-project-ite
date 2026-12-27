import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from uuid import uuid4
import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.clients.stripe_client import StripeGateway
from app.core.customer import TokenVerifier
from app.main import create_app
from .helpers import database_url, KEY, TX, reply, settings

SHOP, CHECKOUT, HOOK = "/api/v1/shop/orders", "/api/v1/checkout", "/api/v1/webhooks/stripe"
ALICE, BOB = uuid4(), uuid4()
SECRET = "whsec_test"
PRIVATE = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(customer=ALICE, key=PRIVATE, **change):
    claims = dict(sub=str(customer), iss="http://localhost:9000", aud="shop-web", exp=time.time()+60) | change
    return {"Authorization": "Bearer " + jwt.encode(claims, key, algorithm="RS256")}


class Orders:
    """In-memory order-service, customer-service and iam-service."""

    def __init__(self):
        self.orders, self.down, self.paid_calls = {}, False, 0
        self.profiles, self.user = {}, ALICE

    def add(self, customer=ALICE, total="25.50", status="PENDING"):
        uid = str(uuid4())
        self.orders[uid] = dict(orderId=uid, trackingId=str(uuid4()), customerId=str(customer), status=status,
            totalAmount=float(total), items=[dict(name="Phone", quantity=1, price=float(total), subTotal=float(total))])
        return uid

    def __call__(self, request):
        if self.down:
            raise httpx.ConnectError("down")
        path = request.url.path
        if path == "/userinfo":
            assert request.headers["host"] == "localhost:9000" and "x-internal-key" not in request.headers
            return httpx.Response(200, json=dict(sub=str(self.user), preferred_username="alice", email="alice@example.com"))
        if request.headers.get("x-internal-key") != "k"*32:
            return httpx.Response(401)
        if path.startswith("/internal/customers/"):
            uid = path.rsplit("/", 1)[1]
            if request.method == "POST":
                self.profiles.setdefault(uid, dict(customerId=uid) | json.loads(request.content))
            return httpx.Response(200, json=self.profiles[uid]) if uid in self.profiles else httpx.Response(404)
        if path == "/internal/orders" and request.method == "POST":
            body = json.loads(request.content)
            return httpx.Response(201, json=dict(orderId=self.add(body["customerId"])))
        if path == "/internal/orders":
            wanted = request.url.params["customerId"]
            return httpx.Response(200, json=[o for o in self.orders.values() if o["customerId"] == wanted])
        order = self.orders.get(path.split("/")[3])
        if not order:
            return httpx.Response(400)
        if path.endswith("/paid"):
            self.paid_calls += 1
            if order["status"] == "CANCELLED":
                return httpx.Response(400)
            order["status"] = "PAID"
        return httpx.Response(200, json=order)


class Sessions:
    """Stand-in for Stripe's Checkout Sessions API."""

    def __init__(self):
        self.created, self.sessions = [], {}

    async def create_async(self, params, options):
        self.created.append((params, options))
        uid = f"cs_test_{len(self.created)}"
        hosted = params["ui_mode"] == "hosted_page"
        self.sessions[uid] = SimpleNamespace(id=uid, status="open", url="https://checkout.stripe.com/x" if hosted else None,
                                             client_secret=None if hosted else uid+"_secret")
        return self.sessions[uid]

    async def retrieve_async(self, uid):
        return self.sessions[uid]

    async def expire_async(self, uid):
        self.sessions[uid].status = "expired"


@pytest.fixture
def shop(tmp_path):
    cfg = settings(database_url=database_url(tmp_path/'shop.db'), order_internal_key="k"*32,
                   stripe_secret_key="sk_test_x", stripe_publishable_key="pk_test_x", stripe_webhook_secret=SECRET)
    orders, sessions, nbc = Orders(), Sessions(), []
    fake = SimpleNamespace(v1=SimpleNamespace(checkout=SimpleNamespace(sessions=sessions)))
    keys = SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=PRIVATE.public_key()))
    app = create_app(cfg, httpx.MockTransport(lambda _: nbc.pop(0)), httpx.MockTransport(orders),
                     StripeGateway(cfg, fake), TokenVerifier(cfg, keys))
    with TestClient(app, headers=token()) as client:
        client.orders, client.sessions, client.nbc = orders, sessions, nbc
        yield client


def start(shop, order, mode="elements"):
    return shop.post(f"{CHECKOUT}/orders/{order}/stripe", json=dict(ui_mode=mode))


def hook(shop, payment, kind="completed", secret=SECRET, age=0, **change):
    row = shop.app.state.store.row(payment["payment_id"])
    session = dict(id=row["session_id"], metadata=dict(payment_id=payment["payment_id"]), payment_status="paid",
                   amount_total=2550, currency="usd", payment_intent="pi_1") | change
    body = json.dumps(dict(type="checkout.session."+kind, data=dict(object=session))).encode()
    stamp = int(time.time()) - age
    signature = hmac.new(secret.encode(), f"{stamp}.".encode()+body, hashlib.sha256).hexdigest()
    return shop.post(HOOK, content=body, headers={"Stripe-Signature": f"t={stamp},v1={signature}"})


def watch(shop, payment, **kwargs):
    return shop.get(f"{CHECKOUT}/payments/{payment['payment_id']}", **kwargs)


@pytest.mark.parametrize("change", [dict(exp=1), dict(aud="other"), dict(iss="http://evil"), dict(key=OTHER)])
def test_rejects_bad_tokens(shop, change):
    assert shop.get(SHOP, headers=token(**change)).status_code == 401


def test_login_required(shop):
    shop.headers.pop("Authorization")
    assert shop.get(SHOP).status_code == 401


def test_place_order_uses_token_customer(shop):
    body = dict(street="1 St", postal_code="12000", city="Phnom Penh",
                items=[dict(product_id=str(uuid4()), name="Phone", quantity=1)])
    placed = shop.post(SHOP, json=body)
    assert placed.status_code == 201 and placed.json()["status"] == "PENDING"
    assert shop.orders.orders[placed.json()["order_id"]]["customerId"] == str(ALICE)
    assert shop.post(SHOP, json=body | {"customer_id": str(BOB)}).status_code == 422
    assert len(shop.get(SHOP).json()) == 1


def test_other_customers_are_isolated(shop):
    order = shop.orders.add()
    payment = start(shop, order).json()
    bob = token(BOB)
    assert shop.get(f"{SHOP}/{order}", headers=bob).status_code == 404
    assert shop.post(f"{CHECKOUT}/orders/{order}/bakong", headers=bob).status_code == 404
    assert start(shop, shop.orders.add(BOB)).status_code == 404
    assert watch(shop, payment, headers=bob).status_code == 404
    assert shop.get(SHOP, headers=bob).json()[0]["order_id"] != order


@pytest.mark.parametrize("mode", ["hosted_page", "embedded_page", "form", "elements"])
def test_ui_modes(shop, mode):
    order = shop.orders.add()
    payment = start(shop, order, mode).json()
    params, options = shop.sessions.created[0]
    assert params["ui_mode"] == mode and params["line_items"][0]["price_data"]["unit_amount"] == 2550
    assert params["adaptive_pricing"] == {"enabled": False}
    assert options["idempotency_key"].endswith(payment["payment_id"])
    if mode == "hosted_page":
        assert payment["url"] and "success_url" in params and "return_url" not in params
    else:
        assert payment["client_secret"] and "return_url" in params and "success_url" not in params
    # A reload reuses the open session; another mode replaces it.
    assert start(shop, order, mode).json()["payment_id"] == payment["payment_id"]
    other = "form" if mode != "form" else "elements"
    assert start(shop, order, other).json()["payment_id"] != payment["payment_id"]
    assert shop.sessions.sessions["cs_test_1"].status == "expired"


def test_webhook_confirms_payment(shop):
    order = shop.orders.add()
    payment = start(shop, order).json()
    assert watch(shop, payment).json()["status"] == "PENDING"
    assert hook(shop, payment).status_code == 200 and hook(shop, payment).status_code == 200
    seen = watch(shop, payment).json()
    assert seen["status"] == "PAID" and seen["transaction_reference"] == "pi_1"
    view = shop.get(f"{SHOP}/{order}").json()
    assert view["status"] == "PAID" and view["paid_with"] == "stripe" and shop.orders.paid_calls == 1
    assert start(shop, order).status_code == 409


def test_webhook_signature(shop):
    payment = start(shop, shop.orders.add()).json()
    assert hook(shop, payment, secret="whsec_wrong").status_code == 400
    assert hook(shop, payment, age=600).status_code == 400
    assert shop.post(HOOK, json={}).status_code == 400
    assert watch(shop, payment).json()["status"] == "PENDING"


@pytest.mark.parametrize("change", [dict(amount_total=1), dict(currency="eur"), dict(payment_status="unpaid"),
                                    dict(id="cs_other")])
def test_webhook_mismatch_does_not_pay(shop, change):
    payment = start(shop, shop.orders.add()).json()
    assert hook(shop, payment, **change).status_code == 200
    assert watch(shop, payment).json()["status"] == "PENDING" and shop.orders.paid_calls == 0


def test_delayed_and_expired_events(shop):
    payment = start(shop, shop.orders.add()).json()
    hook(shop, payment, payment_status="unpaid")
    hook(shop, payment, "async_payment_succeeded")
    hook(shop, payment, "expired")
    assert watch(shop, payment).json()["status"] == "PAID"
    late = start(shop, shop.orders.add()).json()
    hook(shop, late, "expired")
    assert watch(shop, late).json()["status"] == "EXPIRED"


def test_completed_session_blocks_second_payment(shop):
    order = shop.orders.add()
    start(shop, order)
    shop.sessions.sessions["cs_test_1"].status = "complete"
    assert shop.post(f"{CHECKOUT}/orders/{order}/bakong").status_code == 409


def test_bakong_payment(shop):
    order = shop.orders.add()
    path = f"{CHECKOUT}/orders/{order}/bakong"
    payment = shop.post(path).json()
    assert payment["image_base64"] and "540525.50" in payment["qr"] and payment["expires_in_ms"] > 290_000
    assert shop.post(path).json()["payment_id"] == payment["payment_id"]
    shop.nbc.append(reply(TX | {"amount": 25.5}))
    seen = watch(shop, payment).json()
    assert seen["status"] == "PAID" and seen["transaction_reference"] == TX["hash"]
    assert shop.orders.orders[order]["status"] == "PAID"


def test_wrong_bakong_amount_and_nbc_outage_stay_pending(shop):
    payment = shop.post(f"{CHECKOUT}/orders/{shop.orders.add()}/bakong").json()
    shop.nbc.extend([reply(TX | {"amount": 1}), httpx.Response(503)])
    for _ in range(2):
        assert watch(shop, payment).json()["status"] == "PENDING"
    assert shop.orders.paid_calls == 0


def test_new_qr_after_expiry(shop, monkeypatch):
    path = f"{CHECKOUT}/orders/{shop.orders.add()}/bakong"
    first = shop.post(path).json()
    later = time.time_ns()//1_000_000 + 301_000
    for module in ("repositories.payment_repository", "services.khqr_service", "services.checkout_service"):
        monkeypatch.setattr(f"app.{module}.now", lambda: later)
    shop.nbc.append(reply(code=1))
    assert watch(shop, first).json()["status"] == "EXPIRED"
    second = shop.post(path).json()
    assert second["payment_id"] != first["payment_id"] and second["qr"] != first["qr"]


def test_profile(shop):
    path = "/api/v1/shop/profile"
    assert shop.get(path).json() == dict(username="alice", given_name=None, family_name=None,
                                         email="alice@example.com", phone_number=None)
    assert shop.post(path, json=dict(phone_number="abc")).status_code == 422
    assert shop.post(path, json=dict(phone_number="012345678", email="evil@example.com")).status_code == 422
    saved = shop.post(path, json=dict(phone_number="012345678")).json()
    assert saved["phone_number"] == "012345678" and saved["given_name"] == saved["family_name"] == "alice"
    assert shop.get(path).json() == saved and list(shop.orders.profiles) == [str(ALICE)]
    assert shop.get(path, headers=token(BOB)).status_code == 401  # iam-service named another user
    shop.orders.down = True
    assert shop.get(path).status_code == 503
    shop.headers.pop("Authorization")
    assert shop.get(path).status_code == 401


def test_only_one_way_to_pay_stays_open(shop):
    order = shop.orders.add()
    card = start(shop, order).json()
    qr = shop.post(f"{CHECKOUT}/orders/{order}/bakong").json()
    assert shop.sessions.sessions["cs_test_1"].status == "expired"
    assert watch(shop, card).json()["status"] == "CANCELLED"
    # The QR is paid, but the customer opens the card form before the page noticed.
    shop.nbc.append(reply(TX | {"amount": 25.5}))
    assert start(shop, order).status_code == 409 and len(shop.sessions.created) == 1
    assert watch(shop, qr).json()["status"] == "PAID" and shop.orders.paid_calls == 1


def test_paid_qr_closes_open_card_page(shop):
    order = shop.orders.add()
    qr = shop.post(f"{CHECKOUT}/orders/{order}/bakong").json()
    shop.nbc.append(reply(code=1))
    card = start(shop, order).json()
    shop.nbc.append(reply(TX | {"amount": 25.5}))
    assert watch(shop, qr).json()["status"] == "PAID"
    assert shop.sessions.sessions["cs_test_1"].status == "expired"
    assert watch(shop, card).json()["status"] == "CANCELLED"


def test_order_service_outage_is_retried(shop):
    order = shop.orders.add()
    payment = start(shop, order).json()
    shop.orders.down = True
    assert hook(shop, payment).status_code == 200
    shop.orders.down = False
    assert shop.orders.orders[order]["status"] == "PENDING"
    shop.portal.call(shop.app.state.checkout.background)
    assert shop.orders.orders[order]["status"] == "PAID"


def test_double_payment_and_cancelled_order_need_review(shop):
    order = shop.orders.add()
    qr = shop.post(f"{CHECKOUT}/orders/{order}/bakong").json()
    shop.nbc.append(reply(code=1))  # Choosing a card first checks whether the QR was paid.
    hook(shop, start(shop, order).json())
    shop.nbc.append(reply(TX | {"amount": 25.5}))
    assert watch(shop, qr).json()["status"] == "PAID"
    assert shop.app.state.store.row(qr["payment_id"])["needs_review"] and shop.orders.paid_calls == 1
    order = shop.orders.add()
    card = start(shop, order).json()
    shop.orders.orders[order]["status"] = "CANCELLED"
    hook(shop, card, payment_intent="pi_2")
    assert shop.app.state.store.row(card["payment_id"])["needs_review"]


def test_secrets_and_live_keys(shop):
    assert shop.get(CHECKOUT+"/config").json()["stripe_publishable_key"] == "pk_test_x"
    assert "sk_test" not in shop.get(CHECKOUT+"/config").text
    with pytest.raises(ValidationError):
        settings(stripe_secret_key="sk_live_x")


def test_merchant_api_cannot_choose_shop_order(shop):
    response = shop.post("/api/v1/khqr/generate", json=dict(currency="USD", shop_order=str(uuid4())),
                         headers={"X-API-Key": KEY, "Idempotency-Key": "order-009"})
    assert response.status_code == 422
