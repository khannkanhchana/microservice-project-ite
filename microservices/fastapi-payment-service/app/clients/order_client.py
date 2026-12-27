import json
from decimal import Decimal
from uuid import UUID
import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError
from app.core.exceptions import Problem


class OrderItem(BaseModel):
    name: str
    quantity: int
    price: Decimal
    subTotal: Decimal


class ShopOrder(BaseModel):
    orderId: UUID
    trackingId: UUID
    customerId: UUID
    status: str
    totalAmount: Decimal
    items: list[OrderItem]


class CreatedOrder(BaseModel):
    orderId: UUID


class OrderClient:
    """Client for the platform's Java order-service."""

    def __init__(self, http: httpx.AsyncClient, key):
        self.http, self.key = http, key

    async def _send(self, method, path, schema, **kwargs):
        if not self.key:
            raise Problem(503, "ORDER_INTERNAL_KEY is not configured")
        try:
            response = await self.http.request(method, path,
                headers={"X-Internal-Key": self.key.get_secret_value()}, **kwargs)
        except httpx.TimeoutException:
            raise Problem(504, "Order service timeout") from None
        except httpx.RequestError:
            raise Problem(503, "Order service unavailable") from None
        if response.status_code == 400:
            # order-service answers 400 for unknown orders, products and illegal state changes.
            raise Problem(409 if path.endswith("/paid") else 404, "Order service rejected the request")
        if not response.is_success:
            raise Problem(502, "Order service error")
        try:
            return TypeAdapter(schema).validate_python(json.loads(response.content, parse_float=Decimal))
        except (ValueError, ValidationError):
            raise Problem(502, "Invalid order service response") from None

    async def get(self, order_id):
        return await self._send("GET", f"/internal/orders/{order_id}", ShopOrder)

    async def for_customer(self, customer_id):
        return await self._send("GET", "/internal/orders", list[ShopOrder], params={"customerId": str(customer_id)})

    async def mark_paid(self, order_id):
        return await self._send("POST", f"/internal/orders/{order_id}/paid", ShopOrder)

    async def create(self, body):
        return await self._send("POST", "/internal/orders", CreatedOrder, json=body)
