import asyncio
import logging
from contextlib import asynccontextmanager
import httpx
from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.clients.bakong_client import Client
from app.clients.customer_client import CustomerClient, IamClient
from app.clients.order_client import OrderClient
from app.clients.stripe_client import StripeGateway
from app.core.config import Settings
from app.core.customer import TokenVerifier
from app.core.exceptions import Problem
from app.repositories.payment_repository import Store
from app.routers import bakong, checkout, khqr, payments
from app.services.checkout_service import Checkout
from app.services.profile_service import Profiles
from app.services.token_service import Tokens

log = logging.getLogger(__name__)


async def repeat(job, seconds):
    while True:
        await asyncio.sleep(seconds)
        try:
            await job()
        except Exception:
            log.exception("Background job failed")


def create_app(settings=None, transport=None, platform_transport=None, stripe=None, verifier=None):
    def platform(url):
        return httpx.AsyncClient(base_url=url, transport=platform_transport,
                                 timeout=httpx.Timeout(10, connect=4), trust_env=False)

    @asynccontextmanager
    async def lifespan(app):
        config = settings or Settings()
        app.state.config = config
        store = Store(config)
        app.state.store = store

        async def reserve():
            await run_in_threadpool(store.reserve_request)

        try:
            async with httpx.AsyncClient(base_url=config.bakong_base_url, transport=transport,
                    timeout=httpx.Timeout(10, connect=4), trust_env=False) as http, \
                    platform(config.order_service_url) as order_http, \
                    platform(config.customer_service_url) as customer_http, \
                    platform(config.iam_service_url) as iam_http:
                app.state.tokens = Tokens(Client(http, reserve), config)
                app.state.stripe = stripe or StripeGateway(config)
                app.state.verifier = verifier or TokenVerifier(config)
                app.state.checkout = Checkout(config, store, app.state.tokens, app.state.stripe,
                                              OrderClient(order_http, config.order_internal_key))
                app.state.profiles = Profiles(IamClient(iam_http, config.jwt_issuer),
                                              CustomerClient(customer_http, config.order_internal_key))
                job = (asyncio.create_task(repeat(app.state.checkout.background, config.background_seconds))
                       if config.background_seconds else None)
                try:
                    yield
                finally:
                    if job:
                        job.cancel()
        finally:
            store.engine.dispose()

    app = FastAPI(title="ISTAD Payment Service", version="2.0", lifespan=lifespan)

    @app.get("/health", tags=["health"], summary="Liveness check")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.exception_handler(Problem)
    async def problem(request, exc):
        return JSONResponse({"detail": exc.message, "nbc_code": exc.code}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Invalid request. Check required fields and formats."}, 422)

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        return JSONResponse({"detail": "Storage unavailable"}, 503)

    @app.middleware("http")
    async def no_cache(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    for router in (*bakong.build_router(app), khqr.build_router(app), payments.build_router(app),
                   checkout.build_router(app)):
        app.include_router(router)
    return app


app = create_app()
