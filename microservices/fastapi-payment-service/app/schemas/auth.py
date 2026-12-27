from pydantic import BaseModel, ConfigDict, Field, SecretStr
from app.core.config import Account


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Registration(Input):
    organization: str = Field(min_length=1, max_length=100)
    project: str = Field(min_length=1, max_length=100)


class Code(Input):
    code: SecretStr = Field(min_length=20, max_length=20)


class Result(BaseModel):
    message: str


class Health(BaseModel):
    environment: str
    token_loaded: bool
    merchant_verified: bool


class Usage(BaseModel):
    limit: int
    used: int
    remaining: int


class AccountRequest(Input):
    account_id: Account


class AccountResult(AccountRequest):
    exists: bool
