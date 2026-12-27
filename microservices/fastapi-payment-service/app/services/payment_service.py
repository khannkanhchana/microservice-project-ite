from fastapi.concurrency import run_in_threadpool as run
from app.clients.bakong_client import LIST_LIMIT
from app.core.exceptions import Problem
from app.schemas.payment import BatchResult, ByMD5, Status
from app.services.transaction_service import validate_transaction


async def verify(store, tokens, request):
    payment, version = await run(store.read, request.payment_id)
    if not payment.amount:
        raise Problem(409, "Static QR cannot settle an order")
    claim = getattr(request, "hash", "").lower()
    if isinstance(request, ByMD5) and request.md5.lower() != payment.md5:
        raise Problem(409, "Wrong QR")
    if payment.status == Status.PAID and not payment.transaction_hash.startswith(claim):
        raise Problem(409, "Different transaction")
    # The local deadline can pass before a completed payment is checked, so still ask NBC.
    if payment.status not in (Status.PENDING, Status.EXPIRED):
        return payment
    # Checked recently: save the daily quota and return the stored state.
    if await run(store.waiting, payment):
        return payment
    await run(store.transition, payment, version, Status.VERIFYING)
    version += 1
    client = tokens.client
    try:
        try:
            tx = await tokens.lookup(client.md5, payment.md5)
        except Problem as error:
            if error.code not in (1, 3):
                raise
            state = Status.FAILED if error.code == 3 else Status.PENDING
            await run(store.postpone, payment.payment_id)
            return await run(store.transition, payment, version, state)
        digest = await validate_transaction(tokens, payment, request, tx, claim)
        return await run(store.transition, payment, version, Status.PAID, digest)
    except Problem:
        await run(store.postpone, payment.payment_id)
        await run(store.transition, payment, version, Status.PENDING)
        raise


async def verify_pending(store, tokens):
    """Check up to 50 due payments with one NBC request."""
    claimed = {}
    for payment, version in await run(store.due, LIST_LIMIT):
        try:
            await run(store.transition, payment, version, Status.VERIFYING)
            claimed[payment.md5] = payment, version + 1
        except Problem:
            continue  # Another verifier has it.
    result = BatchResult(checked=len(claimed), paid=[], mismatched=[])
    if not claimed:
        return result

    async def release(payment, version):
        await run(store.postpone, payment.payment_id)
        try:
            await run(store.transition, payment, version, Status.PENDING)
        except Problem:
            pass  # The lease ran out and another verifier took over.

    try:
        rows = await tokens.lookup(tokens.client.md5_list, list(claimed))
    except Problem as error:
        for entry in claimed.values():
            await release(*entry)
        if error.code == 1:  # None of them is paid.
            return result
        raise
    found = {row.md5.lower(): row for row in rows if row.md5 and row.status.upper() == "SUCCESS"}
    for md5, (payment, version) in claimed.items():
        if md5 not in found:
            await release(payment, version)
            continue
        try:
            # The status alone never settles an order. Compare the transaction itself.
            tx = found[md5].transaction() or await tokens.lookup(tokens.client.md5, md5)
            digest = await validate_transaction(tokens, payment, None, tx, "")
            await run(store.transition, payment, version, Status.PAID, digest)
            result.paid.append(payment.payment_id)
        except Problem as error:
            await release(payment, version)
            if error.status == 409:
                result.mismatched.append(payment.payment_id)
    return result
