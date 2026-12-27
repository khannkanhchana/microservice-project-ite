from uuid import UUID
import httpx
from pydantic import BaseModel, ValidationError
from app.core.exceptions import Problem


class Identity(BaseModel):
    """The logged-in user, as iam-service knows them."""
    sub: UUID
    preferred_username: str
    given_name: str | None = None
    family_name: str | None = None
    email: str


class CustomerProfile(BaseModel):
    customerId: UUID
    username: str
    familyName: str
    givenName: str
    email: str
    phoneNumber: str


async def send(service, request, schema, missing=False):
    """Send one request. With missing=True a 404 becomes None."""
    try:
        response = await request
    except httpx.TimeoutException:
        raise Problem(504, f"{service} service timeout") from None
    except httpx.RequestError:
        raise Problem(503, f"{service} service unavailable") from None
    if missing and response.status_code == 404:
        return None
    if not response.is_success:
        raise Problem(502, f"{service} service error")
    try:
        return schema.model_validate_json(response.content)
    except ValidationError:
        raise Problem(502, f"Invalid {service.lower()} service response") from None


class IamClient:
    def __init__(self, http: httpx.AsyncClient, issuer):
        # iam-service builds its issuer from the Host header, and refuses tokens from another issuer.
        self.http, self.host = http, httpx.URL(issuer).netloc.decode()

    async def user(self, token):
        return await send("Login", self.http.get("/userinfo", headers={
            "Authorization": "Bearer " + token, "Host": self.host}), Identity)


class CustomerClient:
    """Client for the platform's Java customer-service."""

    def __init__(self, http: httpx.AsyncClient, key):
        self.http, self.key = http, key

    def _headers(self):
        if not self.key:
            raise Problem(503, "ORDER_INTERNAL_KEY is not configured")
        return {"X-Internal-Key": self.key.get_secret_value()}

    async def get(self, customer):
        return await send("Customer", self.http.get(f"/internal/customers/{customer}", headers=self._headers()),
                          CustomerProfile, missing=True)

    async def register(self, customer, body):
        return await send("Customer", self.http.post(f"/internal/customers/{customer}", headers=self._headers(),
                                                     json=body), CustomerProfile)
