from uuid import UUID
from fastapi import APIRouter, Request
from app.core.customer import Customer, Token
from app.core.exceptions import Problem, errors
from app.schemas.checkout import (CheckoutConfig, CheckoutPayment, CompleteProfile, OrderView, PlaceOrder, Profile,
                                  StartStripe, WebhookResult)

MAX_WEBHOOK_BYTES = 256 * 1024


def build_router(app):
    api = APIRouter(prefix="/api/v1")

    @api.get("/checkout/config", tags=["checkout"], summary="Public website settings")
    def config() -> CheckoutConfig:
        """Return the publishable key. The secret key never leaves this service."""
        cfg = app.state.config
        return CheckoutConfig(stripe_publishable_key=cfg.stripe_publishable_key,
                              stripe_enabled=bool(cfg.stripe_secret_key and cfg.stripe_publishable_key),
                              bakong_merchant_name=cfg.merchant_name)

    @api.get("/shop/profile", tags=["shop profile"], summary="Get my profile", responses=errors(401, 502, 503, 504))
    async def my_profile(customer: UUID = Customer, token: str = Token) -> Profile:
        return await app.state.profiles.get(customer, token)

    @api.post("/shop/profile", tags=["shop profile"], summary="Complete my profile",
              responses=errors(401, 422, 502, 503, 504))
    async def complete_profile(body: CompleteProfile, customer: UUID = Customer, token: str = Token) -> Profile:
        """Save the profile in customer-service. An existing profile is returned unchanged."""
        return await app.state.profiles.register(customer, token, body.phone_number)

    @api.post("/shop/orders", tags=["shop orders"], status_code=201, summary="Place an order",
              responses=errors(401, 404, 422, 502, 503, 504))
    async def place_order(body: PlaceOrder, customer: UUID = Customer) -> OrderView:
        return await app.state.checkout.place(customer, body)

    @api.get("/shop/orders", tags=["shop orders"], summary="List my orders", responses=errors(401, 502, 503, 504))
    async def my_orders(customer: UUID = Customer) -> list[OrderView]:
        return await app.state.checkout.list_orders(customer)

    @api.get("/shop/orders/{order_id}", tags=["shop orders"], summary="Get my order",
             responses=errors(401, 404, 422, 502, 503, 504))
    async def my_order(order_id: UUID, customer: UUID = Customer) -> OrderView:
        return await app.state.checkout.order(customer, order_id)

    @api.post("/checkout/orders/{order_id}/bakong", tags=["checkout"], summary="Pay with Bakong KHQR",
              responses=errors(401, 404, 409, 422, 502, 503, 504))
    async def pay_with_bakong(order_id: UUID, customer: UUID = Customer) -> CheckoutPayment:
        """Return the active QR, or a new one if the last QR expired."""
        return await app.state.checkout.start_bakong(customer, order_id)

    @api.post("/checkout/orders/{order_id}/stripe", tags=["checkout"], summary="Pay with Stripe",
              responses=errors(401, 404, 409, 422, 502, 503, 504))
    async def pay_with_stripe(order_id: UUID, body: StartStripe, customer: UUID = Customer) -> CheckoutPayment:
        """Create a Checkout Session in one of the four UI modes, or return the open one."""
        return await app.state.checkout.start_stripe(customer, order_id, body.ui_mode)

    @api.get("/checkout/payments/{payment_id}", tags=["checkout"], summary="Watch my payment",
             responses=errors(401, 404, 422, 503))
    async def watch_payment(payment_id: UUID, customer: UUID = Customer) -> CheckoutPayment:
        return await app.state.checkout.status(customer, payment_id)

    @api.post("/webhooks/stripe", tags=["webhooks"], summary="Receive Stripe events", responses=errors(400, 503))
    async def stripe_webhook(request: Request) -> WebhookResult:
        """The only place that marks a Stripe payment as paid."""
        payload = b""
        async for chunk in request.stream():
            payload += chunk
            if len(payload) > MAX_WEBHOOK_BYTES:
                raise Problem(400, "Webhook too large")
        event = app.state.stripe.event(payload, request.headers.get("stripe-signature"))
        await app.state.checkout.stripe_event(event)
        return WebhookResult()

    return api
