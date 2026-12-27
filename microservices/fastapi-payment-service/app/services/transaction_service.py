from app.core.exceptions import Problem
from app.schemas.payment import ByShortHash


async def validate_transaction(tokens, payment, request, tx, claim):
    client = tokens.client
    digest = tx.hash.lower()
    if (not digest.startswith(claim) or tx.amount != payment.amount
            or tx.currency != payment.order.currency or tx.toAccountId != payment.receiver):
        raise Problem(409, "Transaction does not match this order")
    if claim:
        if isinstance(request, ByShortHash):
            other = await tokens.lookup(client.short, claim, payment.amount, payment.order.currency)
        else:
            other = await tokens.lookup(client.full, claim)
        if (other.hash.lower() != digest or other.amount != tx.amount or other.currency != tx.currency
                or other.toAccountId != tx.toAccountId or other.fromAccountId != tx.fromAccountId):
            raise Problem(409, "Inconsistent transaction lookups")
    return digest
