from fastapi import APIRouter
from fastapi.concurrency import run_in_threadpool
from app.core.security import protect
from fastapi import Header, Response
from app.clients.bakong_client import Link
from app.core.exceptions import Problem, errors
from app.schemas.khqr import DeepLink, Order, Reference
from app.schemas.payment import Payment, Status
from app.services.khqr_service import encoded, png


def build_router(app):
    api = APIRouter(prefix="/api/v1", dependencies=[protect()], tags=["khqr"])

    @api.post("/khqr/generate", summary="Generate a KHQR", response_model_exclude_none=True,
              responses=errors(401, 409, 422, 503))
    def generate_order_qr(body: Order, include_base64: bool = False,
                          idempotency_key: str = Header(pattern=r"^[A-Za-z0-9_.-]{8,128}$")) -> Payment:
        """Return the KHQR string, MD5 and payment details, plus a base64 PNG on request.

        Select a catalog product for dynamic payments. Reuse the key for retries.
        """
        if body.shop_order:
            raise Problem(422, "Use the checkout API for shop orders")
        payment = app.state.store.create(idempotency_key, body)
        if include_base64:
            payment.image_base64 = encoded(payment.qr)
        return payment

    def active(uid):
        payment = app.state.store.read(uid)[0]
        if payment.status != Status.PENDING:
            raise Problem(409, "Payment no longer available")
        return payment

    @api.post("/khqr/generate-image", summary="Generate a QR image", response_class=Response,
              responses={200: {"content": {"image/png": {"schema": {"type": "string", "format": "binary"}}}},
                         **errors(401, 404, 409, 422, 503)})
    def render_stored_qr(body: Reference):
        """Return a PNG of the exact stored KHQR string while the payment is pending."""
        return Response(png(active(body.payment_id).qr), media_type="image/png")

    @api.post("/khqr/deeplink", summary="Generate a Bakong deeplink",
              responses=errors(401, 404, 409, 422, 429, 502, 503, 504))
    async def create_deeplink(body: DeepLink) -> Link:
        """Ask NBC for a link that opens the stored KHQR in the Bakong app."""
        payment = await run_in_threadpool(active, body.payment_id)
        return await app.state.tokens.client.deeplink(payment.qr, body.sourceInfo)

    return api
