import json
from decimal import Decimal
from typing import Literal
import httpx
from pydantic import BaseModel, Field, HttpUrl, SecretStr, StrictInt, TypeAdapter, ValidationError
from app.core.exceptions import Problem


class Envelope(BaseModel):
    responseCode: StrictInt = Field(ge=0, le=1)
    responseMessage: str
    errorCode: StrictInt | None = None
    data: dict | list | None


class Token(BaseModel):
    token: SecretStr = Field(min_length=1)


class Link(BaseModel):
    shortLink: HttpUrl


class Transaction(BaseModel):
    hash: str = Field(pattern="^[a-fA-F0-9]{64}$")
    fromAccountId: str = Field(min_length=1)
    toAccountId: str = Field(min_length=1)
    currency: Literal["USD", "KHR"]
    amount: Decimal = Field(gt=0, allow_inf_nan=False)
    description: str | None = None


class ListRow(BaseModel):
    """One result of a list lookup. data stays raw so one bad row cannot fail the batch."""
    status: str
    md5: str | None = None
    hash: str | None = None
    message: str | None = None
    data: dict | None = None

    def transaction(self):
        try:
            return Transaction.model_validate(self.data) if self.data else None
        except ValidationError:
            raise Problem(502, "Invalid NBC response") from None


LIST_LIMIT = 50


class Client:
    def __init__(self, http: httpx.AsyncClient, reserve=None):
        # reserve is awaited before every request so the daily quota is never exceeded.
        self.http, self.reserve = http, reserve

    async def post(self, operation, body, schema=None, token=None):
        headers = {}
        if token:
            headers["Authorization"] = "Bearer " + token.get_secret_value()
        if self.reserve:
            await self.reserve()
        try:
            response = await self.http.post("/v1/" + operation, json=body, headers=headers)
            response.raise_for_status()
            result = Envelope.model_validate(json.loads(response.content, parse_float=Decimal))
            if result.responseCode:
                raise Problem(502, "NBC rejected request", result.errorCode)
            if result.errorCode not in (None, 0):
                raise ValueError()
            if schema:
                return TypeAdapter(schema).validate_python(result.data)
            if result.data is not None:
                raise ValueError()
        except httpx.TimeoutException:
            raise Problem(504, "NBC timeout") from None
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            raise Problem(503 if status == 429 else 502, "NBC HTTP error",
                          6 if status == 401 else None) from None
        except httpx.RequestError:
            raise Problem(503, "NBC connection failed") from None
        except (ValueError, ValidationError, RecursionError):
            raise Problem(502, "Invalid NBC response") from None

    async def request_token(self, email, organization, project):
        await self.post("request_token", dict(email=email, organization=organization, project=project))

    async def verify(self, code):
        return (await self.post("verify", {"code": code}, Token)).token

    async def renew(self, email):
        return (await self.post("renew_token", {"email": email}, Token)).token

    async def deeplink(self, qr, source):
        body = {"qr": qr}
        if source:
            body["sourceInfo"] = source.model_dump(mode="json")
        return await self.post("generate_deeplink_by_qr", body, Link)

    async def account(self, token, account):
        await self.post("check_bakong_account", {"accountId": account}, token=token)

    async def md5(self, token, digest):
        return await self.post("check_transaction_by_md5", {"md5": digest}, Transaction, token)

    async def full(self, token, digest):
        return await self.post("check_transaction_by_hash", {"hash": digest}, Transaction, token)

    async def _many(self, operation, token, digests):
        # The list operations take a bare JSON array.
        digests = list(digests)
        if not 1 <= len(digests) <= LIST_LIMIT:
            raise ValueError(f"Supply 1 to {LIST_LIMIT} hashes")
        return await self.post(operation, digests, list[ListRow], token)

    async def md5_list(self, token, digests):
        return await self._many("check_transaction_by_md5_list", token, digests)

    async def full_list(self, token, digests):
        return await self._many("check_transaction_by_hash_list", token, digests)

    async def instruction_ref(self, token, reference):
        return await self.post("check_transaction_by_instruction_ref",
                               {"instructionRef": reference}, Transaction, token)

    async def external_ref(self, token, reference):
        return await self.post("check_transaction_by_external_ref",
                               {"externalRef": reference}, Transaction, token)

    async def short(self, token, digest, amount, currency):
        # The protocol requires a JSON number. Only encode bounded catalog prices.
        number = int(amount) if currency == "KHR" else float(amount)
        if Decimal(str(number)) != amount:
            raise Problem(500, "Price cannot be represented")
        return await self.post("check_transaction_by_short_hash",
                               dict(hash=digest, amount=number, currency=currency), Transaction, token)
