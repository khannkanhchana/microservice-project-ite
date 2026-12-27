import asyncio
import httpx
from app.services.token_service import Tokens
from app.clients.bakong_client import Client
from .helpers import ROOT, TX, ADMIN, settings, reply, order, check


def test_auth(api):
    api.answers.extend([reply(), reply({"token":"verified"}), reply({"token":"new"}), reply(code=11)])
    for path, body in [("request-token",dict(organization="u",project="p")),
                       ("verify",dict(code="a"*20)), ("renew",{})]:
        assert api.post(ROOT+"/bakong/auth/"+path, json=body, headers={"X-Admin-Key": ADMIN}).is_success
    assert all(call[2] is None for call in api.calls)
    assert api.calls[-1][1] == {"email":"test@example.com"}
    assert not api.post(ROOT+"/bakong/accounts/verify",json=dict(account_id="x@y")).json()["exists"]
    assert api.calls[-1][2] == "Bearer new"


def test_concurrent_renewal():
    async def scenario():
        renewals = []
        async def handler(req):
            await asyncio.sleep(0.01)
            if req.url.path.endswith("/renew_token"):
                renewals.append(req)
                return reply({"token":"new"})
            return reply() if req.headers["authorization"] == "Bearer new" else httpx.Response(401)
        async with httpx.AsyncClient(base_url="https://test",transport=httpx.MockTransport(handler)) as http:
            tokens = Tokens(Client(http), settings())
            await asyncio.gather(*(tokens.lookup(tokens.client.account,"user@bank") for _ in range(10)))
        assert len(renewals) == 1
    asyncio.run(scenario())


def test_renewal_failure(api):
    api.answers.extend([reply(code=6), reply(code=10)])
    res = check(api, order(api))
    assert res.status_code == 502 and res.json()["nbc_code"] == 10
    assert len(api.calls) == 2


def test_retry_once(api):
    api.answers.extend([reply(code=6), reply({"token":"new"}), reply(code=6)])
    assert check(api, order(api)).status_code == 502
    assert len(api.calls) == 3


def test_expired_token_hint(api):
    from pydantic import SecretStr
    api.app.state.tokens.current = SecretStr("a.eyJleHAiOjF9.b")
    api.answers.extend([reply({"token":"new"}), reply(TX)])
    assert check(api, order(api)).json()["status"] == "PAID"
    assert api.calls[0] == ("/v1/renew_token", {"email":"test@example.com"}, None)
