from uuid import UUID
import jwt
from fastapi import Depends, Request, Security
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from app.core.exceptions import Problem

bearer = HTTPBearer(auto_error=False, scheme_name="Customer")


class TokenVerifier:
    """Verify access tokens signed by iam-service. The subject is the customer's UUID."""

    def __init__(self, settings, keys=None):
        self.settings = settings
        self.keys = keys or jwt.PyJWKClient(settings.jwt_jwks_url, timeout=5)

    def customer(self, token):
        try:
            key = self.keys.get_signing_key_from_jwt(token).key
            claims = jwt.decode(token, key, algorithms=["RS256"], audience=self.settings.jwt_audience,
                                issuer=self.settings.jwt_issuer, leeway=10,
                                options={"require": ["exp", "iss", "aud", "sub"]})
            return UUID(claims["sub"])
        except jwt.PyJWKClientConnectionError:
            raise Problem(503, "Login service unavailable") from None
        except (jwt.PyJWTError, ValueError):
            raise Problem(401, "Invalid or expired login") from None


async def current_customer(request: Request,
                           credentials: HTTPAuthorizationCredentials | None = Security(bearer)) -> UUID:
    if not credentials:
        raise Problem(401, "Login required")
    return await run_in_threadpool(request.app.state.verifier.customer, credentials.credentials)


def access_token(credentials: HTTPAuthorizationCredentials | None = Security(bearer)) -> str:
    if not credentials:
        raise Problem(401, "Login required")
    return credentials.credentials


Customer = Depends(current_customer)
Token = Depends(access_token)
