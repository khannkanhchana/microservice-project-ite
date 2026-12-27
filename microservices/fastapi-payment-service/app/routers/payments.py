from fastapi import APIRouter
from app.core.security import protect
from uuid import UUID
from app.core.exceptions import Problem, errors
from app.schemas.payment import BatchResult, ByHash, ByMD5, ByShortHash, Payment, State, Status
from app.services.payment_service import verify, verify_pending


def build_router(app):
    api = APIRouter(prefix="/api/v1", dependencies=[protect()], tags=["payments"])

    @api.post("/payments/verify-md5", summary="Verify a payment by QR MD5",
              responses=errors(401, 404, 409, 422, 429, 502, 503, 504))
    async def verify_by_qr_md5(body: ByMD5) -> Payment:
        """Mark PAID only if NBC confirms the amount, currency and receiver."""
        return await verify(app.state.store, app.state.tokens, body)

    @api.post("/payments/verify-hash", summary="Verify a payment by transaction hash",
              responses=errors(401, 404, 409, 422, 429, 502, 503, 504))
    async def verify_by_full_hash(body: ByHash) -> Payment:
        """Require the 64-digit hash to match the transaction NBC holds for this QR."""
        return await verify(app.state.store, app.state.tokens, body)

    @api.post("/payments/verify-short-hash", summary="Verify a payment by short hash",
              responses=errors(401, 404, 409, 422, 429, 502, 503, 504))
    async def verify_by_short_hash(body: ByShortHash) -> Payment:
        """Require the 8-digit hash to match the transaction NBC holds for this QR."""
        return await verify(app.state.store, app.state.tokens, body)

    @api.post("/payments/verify-pending", summary="Verify all due payments with one NBC request",
              responses=errors(401, 429, 502, 503, 504))
    async def verify_due_payments() -> BatchResult:
        """Check up to 50 unpaid orders through the MD5 list operation."""
        return await verify_pending(app.state.store, app.state.tokens)

    @api.get("/payments/{payment_id}", summary="Get payment information", responses=errors(401, 404, 409, 422, 503))
    def get_payment(payment_id: UUID) -> Payment:
        """Return the stored payment without contacting NBC."""
        return app.state.store.read(payment_id)[0]

    @api.get("/payments/{payment_id}/status", summary="Get payment status", responses=errors(401, 404, 409, 422, 503))
    def get_local_status(payment_id: UUID) -> State:
        """Return local state only. EXPIRED can still become PAID after a verify call."""
        return State.model_validate(get_payment(payment_id), from_attributes=True)

    @api.post("/payments/{payment_id}/cancel", summary="Cancel a pending payment", responses=errors(401, 404, 409, 422, 503))
    def cancel_pending_order(payment_id: UUID) -> Payment:
        """Local cancellation only. Reconcile any subsequent bank transfer manually."""
        payment, version = app.state.store.read(payment_id)
        if payment.status != Status.PENDING:
            raise Problem(409, "Only pending orders can be cancelled")
        return app.state.store.transition(payment, version, Status.CANCELLED)

    return api
