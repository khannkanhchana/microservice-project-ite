from typing import Literal
from uuid import UUID
from pydantic import Field, HttpUrl, model_validator
from app.core.config import Label
from app.schemas.auth import Input


class Order(Input):
    currency: Literal["USD", "KHR"]
    product: Literal["book", "pen", "test"] | None = None
    # Set only by the checkout service, together with the amount from the order service.
    shop_order: UUID | None = None
    mode: Literal["static", "dynamic"] = "dynamic"
    bill: Label | None = None
    store: Label | None = None
    terminal: Label | None = None
    phone: str | None = Field(None, pattern=r"^\+?[0-9]{6,14}$", max_length=15)
    ttl_seconds: int | None = Field(None, ge=60, le=3600, strict=True)

    @model_validator(mode="after")
    def mode_fields(self):
        if self.mode == "dynamic" and not (self.product or self.shop_order):
            raise ValueError("Dynamic QR requires a product")
        if self.mode == "static" and (self.product or self.ttl_seconds):
            raise ValueError("Static QR has no fixed product or expiry")
        return self


class Reference(Input):
    payment_id: UUID


class Source(Input):
    appIconUrl: HttpUrl
    appName: str = Field(min_length=1, max_length=100)
    appDeepLinkCallback: str = Field(pattern=r"^[a-zA-Z][a-zA-Z0-9+.\-]*://\S+$")


class DeepLink(Reference):
    sourceInfo: Source | None = None
