from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field
from app.schemas.auth import Input
from app.schemas.payment import Status

UiMode = Literal["hosted_page", "embedded_page", "form", "elements"]


class Profile(BaseModel):
    username: str
    given_name: str | None
    family_name: str | None
    email: str
    # Missing until the customer completes the profile at checkout.
    phone_number: str | None


class CompleteProfile(Input):
    phone_number: str = Field(pattern=r"^\+?[0-9]{8,15}$")


class CartItem(Input):
    product_id: UUID
    name: str = Field(min_length=1, max_length=255)
    quantity: int = Field(ge=1, le=100)


class PlaceOrder(Input):
    street: str = Field(min_length=1, max_length=255)
    postal_code: str = Field(min_length=1, max_length=30)
    city: str = Field(min_length=1, max_length=100)
    items: list[CartItem] = Field(min_length=1, max_length=50)


class Item(BaseModel):
    name: str
    quantity: int
    price: Decimal
    subtotal: Decimal


class OrderView(BaseModel):
    order_id: UUID
    tracking_id: UUID
    status: str
    total: Decimal
    currency: str = "USD"
    items: list[Item]
    paid_with: Literal["bakong", "stripe"] | None = None
    transaction_reference: str | None = None


class StartStripe(Input):
    ui_mode: UiMode = "elements"


class CheckoutConfig(BaseModel):
    stripe_publishable_key: str | None
    stripe_enabled: bool
    bakong_merchant_name: str | None = None
    ui_modes: list[UiMode] = ["elements", "form", "embedded_page", "hosted_page"]


class CheckoutPayment(BaseModel):
    payment_id: UUID
    order_id: UUID
    method: Literal["bakong", "stripe"]
    ui_mode: UiMode | None = None
    amount: Decimal
    currency: str
    status: Status
    transaction_reference: str | None = None
    # Bakong. Durations avoid depending on the customer's clock.
    qr: str | None = None
    image_base64: str | None = None
    expires_in_ms: int | None = None
    next_check_in_ms: int | None = None
    # Stripe. Returned only when the payment starts.
    client_secret: str | None = None
    url: str | None = None


class WebhookResult(BaseModel):
    received: bool = True
