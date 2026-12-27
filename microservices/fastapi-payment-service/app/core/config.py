from typing import Annotated, Literal
from uuid import UUID
from pydantic import Field, SecretStr, StringConstraints, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

Account = Annotated[str, StringConstraints(max_length=32, pattern=r"^[A-Za-z0-9_.-]+@[A-Za-z0-9_.-]+$")]
Label = Annotated[str, StringConstraints(max_length=25, pattern=r"^[!-~][ -~]*$")]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_ignore_empty=True, extra="ignore", hide_input_in_errors=True)
    bakong_environment: Literal["sit", "production"] = "sit"
    bakong_base_url: str = ""
    bakong_email: str = Field(max_length=30, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    bakong_token: SecretStr | None = None
    bakong_account_id: Account
    merchant_name: Label
    merchant_city: str = Field(max_length=15, pattern=r"^[!-~][ -~]*$")
    merchant_id: Label | None = None
    acquiring_bank: Label | None = None
    # Checks unpaid QR codes even when the customer closed the page. 0 disables it.
    background_seconds: int = Field(0, ge=0, le=3600)

    stripe_secret_key: SecretStr | None = None
    stripe_publishable_key: str | None = None
    stripe_webhook_secret: SecretStr | None = None
    stripe_allow_live_mode: bool = False

    frontend_url: str = "http://localhost:3000"
    order_service_url: str = "http://localhost:9094"
    customer_service_url: str = "http://localhost:9091"
    iam_service_url: str = "http://localhost:9000"
    # Shared with order-service and customer-service.
    order_internal_key: SecretStr | None = None
    shop_business_id: UUID = UUID("41439ac8-c490-440c-90df-b050360d1893")
    # Access tokens are issued by iam-service. The key URL differs from the issuer inside Docker.
    jwt_issuer: str = "http://localhost:9000"
    jwt_audience: str = "shop-web"
    jwt_jwks_url: str = "http://localhost:9000/oauth2/jwks"

    api_key: SecretStr = Field(min_length=32)
    admin_key: SecretStr = Field(min_length=32)
    bakong_daily_limit: int = Field(100, ge=1)
    # Delay after the first unsuccessful check. It doubles after each further check.
    check_delay_seconds: int = Field(10, ge=0, le=3600)
    database_url: SecretStr = SecretStr("sqlite:///payments.db")

    @model_validator(mode="after")
    def check(self):
        production = self.bakong_environment == "production"
        host = "api-bakong.nbc.gov.kh" if production else "sit-api-bakong.nbc.gov.kh"
        self.bakong_base_url = self.bakong_base_url or "https://" + host
        if self.bakong_base_url != "https://" + host:
            raise ValueError("Unexpected NBC host for environment")
        if bool(self.merchant_id) != bool(self.acquiring_bank):
            raise ValueError("Supply both corporate fields")
        if self.api_key == self.admin_key:
            raise ValueError("Use distinct API and admin keys")
        for secret in (self.api_key, self.admin_key, self.bakong_token):
            if secret is not None and not all(33 <= ord(ch) <= 126 for ch in secret.get_secret_value()):
                raise ValueError("Use visible ASCII credentials without whitespace")
        stripe_key = self.stripe_secret_key.get_secret_value() if self.stripe_secret_key else ""
        if stripe_key and not stripe_key.startswith(("sk_test_", "rk_test_", "sk_live_", "rk_live_")):
            raise ValueError("STRIPE_SECRET_KEY is not a Stripe secret key")
        if stripe_key[3:].startswith("live_") and not self.stripe_allow_live_mode:
            raise ValueError("Use a Stripe test key, or set STRIPE_ALLOW_LIVE_MODE deliberately")
        if self.stripe_publishable_key and not self.stripe_publishable_key.startswith("pk_"):
            raise ValueError("STRIPE_PUBLISHABLE_KEY must start with pk_")
        if production and not self.database_url.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("Configure PostgreSQL in production")
        return self
