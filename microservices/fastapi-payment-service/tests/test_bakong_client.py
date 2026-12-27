import asyncio
import httpx
import pytest
from app.clients.bakong_client import Client
from app.core.exceptions import Problem
from .helpers import order, check


@pytest.mark.parametrize("response,status", [(httpx.Response(429),503),(httpx.Response(500),502),
                                              (httpx.Response(200,text="invalid"),502)])
def test_upstream_errors(api,response,status):
    api.answers.append(response)
    assert check(api,order(api)).status_code == status


@pytest.mark.parametrize("exception,status", [(httpx.ReadTimeout,504), (httpx.ConnectError,503)])
def test_transport_exception(exception, status):
    async def scenario():
        def handler(request):
            raise exception("upstream")
        async with httpx.AsyncClient(base_url="https://test",transport=httpx.MockTransport(handler)) as http:
            with pytest.raises(Problem) as error:
                await Client(http).renew("test@example.org")
            assert error.value.status == status
    asyncio.run(scenario())
