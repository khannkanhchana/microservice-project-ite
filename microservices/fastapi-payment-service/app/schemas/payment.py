from decimal import Decimal
from enum import StrEnum
from uuid import UUID
from pydantic import BaseModel, Field
from app.schemas.khqr import Order, Reference


class Status(StrEnum):
    PENDING = "PENDING"
    VERIFYING = "VERIFYING"
    PAID = "PAID"
    FAILED = "FAILED"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


class Payment(BaseModel):
    payment_id: UUID
    order: Order
    amount: Decimal | None
    receiver: str
    bill: str | None
    created_ms: int
    expires_ms: int | None
    qr: str
    md5: str
    status: Status = Status.PENDING
    transaction_hash: str | None = None
    next_check_ms: int | None = None
    image_base64: str | None = None


class BatchResult(BaseModel):
    checked: int
    paid: list[UUID]
    mismatched: list[UUID]


class ByMD5(Reference):
    md5: str = Field(pattern="^[a-fA-F0-9]{32}$")


class ByHash(Reference):
    hash: str = Field(pattern="^[a-fA-F0-9]{64}$")


class ByShortHash(Reference):
    hash: str = Field(pattern="^[a-fA-F0-9]{8}$")


class State(Reference):
    status: Status
    expires_ms: int | None
