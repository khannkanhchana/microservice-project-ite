import secrets
from fastapi import Depends, Request, Security
from fastapi.security import APIKeyHeader
from app.core.exceptions import Problem


def protect(admin=False):
    header = APIKeyHeader(name="X-Admin-Key" if admin else "X-API-Key",
                          scheme_name="Admin" if admin else "Merchant", auto_error=False)

    def check(request: Request, key: str | None = Security(header)):
        config = request.app.state.config
        expected = config.admin_key if admin else config.api_key
        if not key or not secrets.compare_digest(key.encode(), expected.get_secret_value().encode()):
            raise Problem(401, "Invalid credentials")
    return Depends(check)
