import logging
from decimal import Decimal
from uuid import uuid4
from fastapi.concurrency import run_in_threadpool as run
from app.core.exceptions import Problem
from app.clients.stripe_client import minor_units
from app.schemas.checkout import CheckoutPayment, Item, OrderView
from app.schemas.khqr import Order
from app.schemas.payment import ByMD5, Status
from app.services.khqr_service import encoded, now
from app.services.payment_service import verify, verify_pending

log = logging.getLogger(__name__)


class Checkout:
    """Payments for platform orders. Amounts always come from order-service, never from the website."""

    def __init__(self, settings, store, tokens, stripe, orders):
        self.settings, self.store, self.tokens = settings, store, tokens
        self.stripe, self.orders = stripe, orders

    # Orders

    async def place(self, customer, body):
        created = await self.orders.create({
            "customerId": str(customer), "businessId": str(self.settings.shop_business_id),
            "deliveryAddress": {"street": body.street, "postalCode": body.postal_code, "city": body.city},
            # order-service replaces this placeholder with the price from product-service.
            "items": [{"productId": str(i.product_id), "name": i.name, "price": 0.01, "quantity": i.quantity}
                      for i in body.items]})
        return await self.order(customer, created.orderId)

    async def owned(self, customer, order_id):
        order = await self.orders.get(order_id)
        if order.customerId != customer:
            raise Problem(404, "Unknown order")
        return order

    async def view(self, order):
        paid = next((r for r in await run(self.store.for_order, order.orderId) if r["state"] == Status.PAID), None)
        return OrderView(order_id=order.orderId, tracking_id=order.trackingId, status=order.status,
            total=order.totalAmount, paid_with=paid["method"] if paid else None,
            transaction_reference=paid["tx"] if paid else None,
            items=[Item(name=i.name, quantity=i.quantity, price=i.price, subtotal=i.subTotal) for i in order.items])

    async def order(self, customer, order_id):
        return await self.view(await self.owned(customer, order_id))

    async def list_orders(self, customer):
        return [await self.view(order) for order in await self.orders.for_customer(customer)]

    # Starting a payment

    async def payable(self, customer, order_id):
        order = await self.owned(customer, order_id)
        rows = await run(self.store.for_order, order_id)
        if order.status != "PENDING" or any(r["state"] == Status.PAID for r in rows):
            raise Problem(409, "This order is already paid or closed")
        # A completed Stripe session whose webhook has not arrived yet must block a second payment.
        still_open = []
        for r in rows:
            if r["method"] == "stripe" and r["state"] == Status.PENDING and r["session_id"]:
                session = await self.stripe.retrieve(r["session_id"])
                if session.status == "complete":
                    raise Problem(409, "Your payment is being confirmed")
                if session.status == "open":
                    still_open.append((r, session))
                else:
                    await run(self.store.finish_stripe, r["id"], Status.EXPIRED)
        return order, rows, still_open

    async def start_bakong(self, customer, order_id):
        order, rows, still_open = await self.payable(customer, order_id)
        for row, _ in still_open:
            await self.close_stripe(row)
        previous = [r for r in rows if r["method"] == "bakong"]
        for r in previous:
            payment, _ = await run(self.store.read, r["id"])
            if payment.status in (Status.PENDING, Status.VERIFYING):
                return self.bakong_view(payment, await run(self.store.row, r["id"]), image=True)
        # The number of earlier QR codes makes the key: two clicks at once share one QR.
        request = Order(currency="USD", shop_order=order.orderId, bill=order.orderId.hex[:24])
        payment = await run(self.store.create, f"order-{order.orderId}-{len(previous)}", request,
                            order.totalAmount.quantize(Decimal("0.01")), customer)
        # Nobody can have paid yet, so do not spend a request on an immediate check.
        await run(self.store.postpone, payment.payment_id)
        payment, _ = await run(self.store.read, payment.payment_id)
        return self.bakong_view(payment, await run(self.store.row, payment.payment_id), image=True)

    async def start_stripe(self, customer, order_id, ui_mode):
        order, rows, still_open = await self.payable(customer, order_id)
        for row in rows:
            # The customer may have just paid the QR and then chosen a card.
            if row["method"] == "bakong" and row["state"] == Status.PENDING:
                if (await self.status(customer, row["id"])).status == Status.PAID:
                    raise Problem(409, "This order is already paid or closed")
        for row, session in still_open:
            if row["ui_mode"] == ui_mode:
                return self.stripe_view(row, session)
            await self.close_stripe(row)
        payment_id = uuid4()
        # Saved first, so the webhook always finds the payment.
        await run(self.store.add_stripe, payment_id, order.orderId, customer, order.totalAmount, "USD",
                  ui_mode, self.stripe.live)
        try:
            session = await self.stripe.create(payment_id, order, ui_mode)
        except Problem:
            await run(self.store.finish_stripe, payment_id, Status.FAILED)
            raise
        await run(self.store.attach_session, payment_id, session.id)
        return self.stripe_view(await run(self.store.row, payment_id), session)

    async def close_stripe(self, row):
        """Make an open Stripe page unpayable, so one order has one way to pay at a time."""
        await self.stripe.expire(row["session_id"])
        await run(self.store.finish_stripe, row["id"], Status.CANCELLED)

    # Watching a payment

    async def status(self, customer, payment_id):
        row = await run(self.store.row, payment_id)
        if not row or row["customer_id"] != str(customer):
            raise Problem(404, "Unknown payment")
        if row["method"] == "stripe":
            return self.stripe_view(row)
        payment, _ = await run(self.store.read, payment_id)
        try:
            # Contacts NBC only when the waiting time is over. The page may poll as often as it likes.
            payment = await verify(self.store, self.tokens, ByMD5(payment_id=payment_id, md5=payment.md5))
        except Problem as error:
            log.warning("Bakong check postponed: %s", error.message)
            payment, _ = await run(self.store.read, payment_id)
        if payment.status == Status.PAID:
            await self.notify()
        return self.bakong_view(payment, row)

    @staticmethod
    def base(row, status, **extra):
        return CheckoutPayment(payment_id=row["id"], order_id=row["order_id"], method=row["method"],
            ui_mode=row["ui_mode"], amount=Decimal(row["amount"]), currency=row["currency"], status=status, **extra)

    def bakong_view(self, payment, row, image=False):
        moment = now()
        return self.base(row, payment.status, transaction_reference=payment.transaction_hash, qr=payment.qr,
            image_base64=encoded(payment.qr) if image else None,
            expires_in_ms=max(0, payment.expires_ms - moment),
            next_check_in_ms=max(0, payment.next_check_ms - moment) if payment.next_check_ms else None)

    def stripe_view(self, row, session=None):
        return self.base(row, row["state"], transaction_reference=row["tx"],
            client_secret=getattr(session, "client_secret", None), url=getattr(session, "url", None))

    # Confirmations

    async def stripe_event(self, event):
        kind = event.get("type", "")
        if not kind.startswith("checkout.session."):
            return
        session = event["data"]["object"]
        payment_id = (session.get("metadata") or {}).get("payment_id")
        row = await run(self.store.row, payment_id) if payment_id else None
        if not row or row["method"] != "stripe" or row["session_id"] not in (None, session["id"]):
            log.warning("Ignored webhook for unknown session %s", session.get("id"))
            return
        if kind in ("checkout.session.completed", "checkout.session.async_payment_succeeded"):
            # Delayed methods complete the session first and pay later.
            if session.get("payment_status") != "paid":
                return
            if session.get("amount_total") != minor_units(Decimal(row["amount"])) or session.get("currency") != "usd":
                log.error("Payment %s has a different amount or currency", row["id"])
                await run(self.store.flag_review, row["id"])
                return
            await run(self.store.finish_stripe, row["id"], Status.PAID, session.get("payment_intent") or session["id"])
            await self.notify()
        elif kind == "checkout.session.async_payment_failed":
            await run(self.store.finish_stripe, row["id"], Status.FAILED)
        elif kind == "checkout.session.expired":
            await run(self.store.finish_stripe, row["id"], Status.EXPIRED)

    async def notify(self):
        """Tell order-service about paid orders. Anything that fails here is retried in the background."""
        for row in await run(self.store.unnotified):
            others = [r for r in await run(self.store.for_order, row["order_id"])
                      if r["id"] != row["id"] and r["state"] == Status.PAID and r["notified"]]
            if others:
                log.error("Order %s was paid twice. Refund payment %s", row["order_id"], row["id"])
                await run(self.store.flag_review, row["id"])
                continue
            try:
                await self.orders.mark_paid(row["order_id"])
                await run(self.store.mark_notified, row["id"])
                await self.close_others(row)
            except Problem as error:
                log.error("Order %s not updated: %s", row["order_id"], error.message)
                if error.status == 409:  # The order was cancelled. Retrying cannot help.
                    await run(self.store.flag_review, row["id"])

    async def close_others(self, paid):
        for row in await run(self.store.for_order, paid["order_id"]):
            if row["method"] == "stripe" and row["state"] == Status.PENDING and row["session_id"]:
                try:
                    await self.close_stripe(row)
                except Problem as error:  # Already completed: the webhook flags the double payment.
                    log.warning("Session of paid order %s not closed: %s", paid["order_id"], error.message)

    async def background(self):
        try:
            await self.notify()
            if self.tokens.current and (await verify_pending(self.store, self.tokens)).paid:
                await self.notify()
        except Problem as error:
            log.warning("Background check failed: %s", error.message)
