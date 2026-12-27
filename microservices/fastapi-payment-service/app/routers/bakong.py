from fastapi import APIRouter
from app.core.security import protect
from app.core.exceptions import Problem, errors
from app.schemas.auth import AccountRequest, AccountResult, Code, Health, Registration, Result, Usage


def build_router(app):
    api = APIRouter(prefix="/api/v1", dependencies=[protect()], tags=["bakong"])
    admin = APIRouter(prefix="/api/v1/bakong/auth", dependencies=[protect(True)],
                      tags=["NBC enrollment"])


    @admin.post("/request-token", summary="Request an NBC token", responses=errors(401, 422, 429, 502, 503, 504))
    async def register(body: Registration) -> Result:
        """Register the configured email with NBC, which then emails a verification code."""
        tokens = app.state.tokens
        await tokens.client.request_token(tokens.email, body.organization, body.project)
        return Result(message="Check registered email")

    @admin.post("/verify", summary="Exchange the emailed code for a token", responses=errors(401, 422, 429, 502, 503, 504))
    async def verify_email_code(body: Code) -> Result:
        """Load the issued token into process memory. The token is never returned."""
        await app.state.tokens.issue(None, body.code.get_secret_value())
        return Result(message="Token loaded into this worker")

    @admin.post("/renew", summary="Renew the NBC token", responses=errors(401, 429, 502, 503, 504))
    async def renew_token() -> Result:
        """Renew using the configured registered email. Attempts have a 30-second cooldown."""
        tokens = app.state.tokens
        await tokens.issue(tokens.current)
        return Result(message="Token renewed in this worker")

    async def exists(account):
        tokens = app.state.tokens
        try:
            await tokens.lookup(tokens.client.account, account)
            return True
        except Problem as exc:
            if exc.code == 11:
                return False
            raise

    @api.get("/bakong/health", summary="Check integration availability", responses=errors(401, 429, 502, 503, 504))
    async def check_configured_merchant_with_nbc() -> Health:
        """Check the configured receiver with NBC. Without a token, NBC is not contacted."""
        cfg = app.state.config
        loaded = bool(app.state.tokens.current)
        return Health(environment=cfg.bakong_environment, token_loaded=loaded,
                      merchant_verified=loaded and await exists(cfg.bakong_account_id))

    @api.get("/bakong/usage", summary="Show today's NBC request count", responses=errors(401, 503))
    def get_usage() -> Usage:
        """Read the local counter without contacting NBC."""
        limit, used = app.state.config.bakong_daily_limit, app.state.store.requests_used()
        return Usage(limit=limit, used=used, remaining=max(0, limit-used))

    @api.post("/bakong/accounts/verify", summary="Verify a Bakong account", responses=errors(401, 422, 429, 502, 503, 504))
    async def check_account(body: AccountRequest) -> AccountResult:
        """Report whether an account exists in the configured NBC environment."""
        return AccountResult(account_id=body.account_id, exists=await exists(body.account_id))

    return api, admin
