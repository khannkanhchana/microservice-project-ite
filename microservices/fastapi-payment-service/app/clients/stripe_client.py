import json
import logging
import stripe
from app.core.exceptions import Problem

log = logging.getLogger(__name__)
API_VERSION = "2026-12-16.endive"


def minor_units(amount):
    """Convert a USD amount to cents."""
    cents = amount * 100
    if cents != int(cents):
        raise Problem(500, "Amount has too many decimal places")
    return int(cents)


class StripeGateway:
    """Only this module talks to Stripe. Card data never reaches this service."""

    def __init__(self, settings, client=None):
        self.settings = settings
        key = settings.stripe_secret_key
        self.client = client or (stripe.StripeClient(key.get_secret_value(), stripe_version=API_VERSION,
            http_client=stripe.HTTPXClient(timeout=15), max_network_retries=2) if key else None)

    @property
    def live(self):
        key = self.settings.stripe_secret_key
        return bool(key) and key.get_secret_value()[3:].startswith("live_")

    async def _call(self, method, *args, **kwargs):
        try:
            return await method(*args, **kwargs)
        except stripe.APIConnectionError:
            raise Problem(503, "Stripe unavailable") from None
        except stripe.RateLimitError:
            raise Problem(503, "Stripe is busy") from None
        except stripe.StripeError as error:
            log.warning("Stripe error type=%s code=%s request=%s", type(error).__name__,
                        getattr(error, "code", None), getattr(error, "request_id", None))
            raise Problem(502, "Stripe rejected the request") from None

    def _sessions(self):
        if not self.client:
            raise Problem(503, "Stripe is not configured")
        return self.client.v1.checkout.sessions

    async def create(self, payment_id, order, ui_mode):
        site = self.settings.frontend_url.rstrip("/")
        result = f"{site}/orders/{order.orderId}/result?payment={payment_id}"
        reference = {"payment_id": str(payment_id), "order_id": str(order.orderId)}
        params = {
            "mode": "payment",
            # Charge exactly the order total in USD instead of a converted local amount.
            "adaptive_pricing": {"enabled": False},
            "ui_mode": ui_mode,
            "client_reference_id": str(order.orderId),
            "metadata": reference,
            "payment_intent_data": {"metadata": reference},
            "line_items": [{"quantity": item.quantity, "price_data": {"currency": "usd",
                "unit_amount": minor_units(item.price), "product_data": {"name": item.name}}}
                for item in order.items],
        }
        # hosted_page leaves the website. The other modes stay on it and only need a return address.
        if ui_mode == "hosted_page":
            params |= {"success_url": result, "cancel_url": f"{site}/checkout/{order.orderId}"}
        else:
            params["return_url"] = result
        return await self._call(self._sessions().create_async, params,
                                {"idempotency_key": f"checkout-{payment_id}"})

    async def retrieve(self, session_id):
        return await self._call(self._sessions().retrieve_async, session_id)

    async def expire(self, session_id):
        return await self._call(self._sessions().expire_async, session_id)

    def event(self, payload, signature):
        """Return the event only if Stripe signed exactly these bytes."""
        secret = self.settings.stripe_webhook_secret
        if not secret:
            raise Problem(503, "STRIPE_WEBHOOK_SECRET is not configured")
        try:
            stripe.WebhookSignature.verify_header(payload.decode("utf-8"), signature or "",
                                                  secret.get_secret_value(), tolerance=300)
            return json.loads(payload)
        except (ValueError, stripe.SignatureVerificationError):
            raise Problem(400, "Invalid webhook signature or payload") from None
