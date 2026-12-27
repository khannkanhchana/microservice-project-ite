from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from app.core.exceptions import Problem
from app.models.payment import metadata, payments, c, checks, usage
from app.schemas.payment import Payment, Status
from app.services.khqr_service import generate, now

MAX_DELAY_MS = 3_600_000
MAX_BATCH_ATTEMPTS = 10


def today():
    # NBC does not document the reset time. Assume midnight in Cambodia (UTC+7).
    return datetime.fromtimestamp(now()/1000, timezone(timedelta(hours=7))).date().isoformat()


class Store:
    def __init__(self, settings):
        self.settings = settings
        self.engine = create_engine(settings.database_url.get_secret_value(),
                                    hide_parameters=True, pool_pre_ping=True)
        metadata.create_all(self.engine)

    def create(self, key, order, amount=None, customer_id=None):
        payment = generate(self.settings, order, amount)
        try:
            with self.engine.begin() as db:
                db.execute(insert(payments).values(id=str(payment.payment_id), key=key,
                    environment=self.settings.bakong_environment,
                    dynamic_md5=payment.md5 if payment.amount else None, state=payment.status.value,
                    version=0, lease=0, record=payment.model_dump(mode="json"), method="bakong",
                    order_id=str(order.shop_order) if order.shop_order else None,
                    customer_id=str(customer_id) if customer_id else None,
                    amount=payment.amount, currency=order.currency, created_ms=payment.created_ms))
            return payment
        except IntegrityError:
            with self.engine.connect() as db:
                uid = db.scalar(select(c.id).where(c.key == key))
            if uid:
                previous = self.read(uid)[0]
                if previous.order == order:
                    return previous
            raise Problem(409, "Conflicting idempotency key or duplicate QR") from None

    def read(self, uid):
        with self.engine.connect() as db:
            row = db.execute(select(payments).where(c.id == str(uid))).mappings().first()
        if not row or row["method"] != "bakong" or row["environment"] != self.settings.bakong_environment:
            raise Problem(404, "Unknown payment")
        p = Payment.model_validate(row["record"])
        if p.receiver != self.settings.bakong_account_id:
            raise Problem(409, "Merchant changed")
        p.status, p.transaction_hash = Status(row["state"]), row["tx"]
        if p.status == Status.VERIFYING and row["lease"] <= now():
            p.status = Status.PENDING
        if p.status == Status.PENDING and p.expires_ms and now() >= p.expires_ms:
            p.status = Status.EXPIRED
        if p.status in (Status.PENDING, Status.EXPIRED):
            p.next_check_ms = self.next_check(uid)
        return p, row["version"]

    # Rows of either method, as plain mappings.

    def row(self, uid):
        with self.engine.connect() as db:
            return db.execute(select(payments).where(c.id == str(uid))).mappings().first()

    def for_order(self, order_id):
        with self.engine.connect() as db:
            return db.execute(select(payments).where(c.order_id == str(order_id))
                              .order_by(c.created_ms.desc())).mappings().all()

    def add_stripe(self, uid, order_id, customer_id, amount, currency, ui_mode, live):
        with self.engine.begin() as db:
            db.execute(insert(payments).values(id=str(uid), environment="live" if live else "test",
                key=f"stripe-{uid}", state=Status.PENDING.value, version=0, lease=0, record={},
                method="stripe", order_id=str(order_id), customer_id=str(customer_id), amount=amount,
                currency=currency, ui_mode=ui_mode, created_ms=now()))

    def attach_session(self, uid, session_id):
        with self.engine.begin() as db:
            db.execute(update(payments).where(c.id == str(uid)).values(session_id=session_id))

    def finish_stripe(self, uid, state, reference=None):
        """Apply a webhook result once. PAID is final; other results only end a pending payment."""
        allowed = c.state != Status.PAID.value if state == Status.PAID else c.state == Status.PENDING.value
        with self.engine.begin() as db:
            return db.execute(update(payments).where(c.id == str(uid), c.method == "stripe", allowed)
                              .values(state=state.value, tx=reference, version=c.version+1)).rowcount == 1

    def flag_review(self, uid):
        with self.engine.begin() as db:
            db.execute(update(payments).where(c.id == str(uid)).values(needs_review=True))

    def unnotified(self):
        with self.engine.connect() as db:
            return db.execute(select(payments).where(c.state == Status.PAID.value, c.order_id.is_not(None),
                c.notified.is_(False), c.needs_review.is_(False)).order_by(c.created_ms)).mappings().all()

    def mark_notified(self, uid):
        with self.engine.begin() as db:
            db.execute(update(payments).where(c.id == str(uid)).values(notified=True))

    def next_check(self, uid):
        with self.engine.connect() as db:
            return db.scalar(select(checks.c.next_ms).where(checks.c.payment_id == str(uid)))

    def waiting(self, payment):
        return bool(payment.next_check_ms and now() < payment.next_check_ms)

    def postpone(self, uid):
        """Double the wait before NBC may be asked about this payment again."""
        match = checks.c.payment_id == str(uid)
        with self.engine.begin() as db:
            attempts = db.scalar(select(checks.c.attempts).where(match))
            delay = min(self.settings.check_delay_seconds * 1000 * 2**min(attempts or 0, 12), MAX_DELAY_MS)
            if attempts is None:
                db.execute(insert(checks).values(payment_id=str(uid), attempts=1, next_ms=now()+delay))
            else:
                db.execute(update(checks).where(match).values(attempts=attempts+1, next_ms=now()+delay))

    def due(self, limit):
        """Return unpaid dynamic payments whose waiting time is over, oldest schedule first."""
        moment = now()
        query = (select(c.id).outerjoin(checks, checks.c.payment_id == c.id)
                 .where(c.environment == self.settings.bakong_environment, c.dynamic_md5.is_not(None),
                        or_(c.state == Status.PENDING.value,
                            (c.state == Status.VERIFYING.value) & (c.lease <= moment)),
                        or_(checks.c.next_ms.is_(None),
                            (checks.c.next_ms <= moment) & (checks.c.attempts < MAX_BATCH_ATTEMPTS)))
                 .order_by(checks.c.next_ms.is_not(None), checks.c.next_ms).limit(limit))
        with self.engine.connect() as db:
            ids = db.scalars(query).all()
        found = []
        for uid in ids:
            try:
                found.append(self.read(uid))
            except Problem:
                continue  # Created for a previous receiver account.
        return found

    def reserve_request(self):
        """Count one NBC request, or refuse it when today's limit is used up."""
        day, limit = today(), self.settings.bakong_daily_limit
        count = update(usage).where(usage.c.day == day, usage.c.used < limit).values(used=usage.c.used+1)
        for _ in range(2):
            with self.engine.begin() as db:
                if db.execute(count).rowcount:
                    return
            try:
                with self.engine.begin() as db:
                    db.execute(insert(usage).values(day=day, used=1))
                return
            except IntegrityError:
                continue  # The row exists: either another worker added it or the limit is reached.
        raise Problem(429, "Daily Bakong request limit reached")

    def requests_used(self):
        with self.engine.connect() as db:
            return db.scalar(select(usage.c.used).where(usage.c.day == today())) or 0

    def transition(self, payment, version, state, tx=None):
        # Fence stale verifiers even when a crashed worker's lease is reclaimed.
        stmt = update(payments).where(c.id == str(payment.payment_id), c.version == version)
        try:
            with self.engine.begin() as db:
                result = db.execute(stmt.values(state=state.value, version=version+1, tx=tx,
                    lease=now()+120000 if state == Status.VERIFYING else 0))
                if result.rowcount != 1:
                    raise Problem(409, "Concurrent payment update")
        except IntegrityError:
            raise Problem(409, "Transaction already processed") from None
        return self.read(payment.payment_id)[0]
